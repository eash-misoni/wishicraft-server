from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace

import pytest

from infrastructure.dedicated.deployment import DeploymentIdentity, LegacyBoundaries
from infrastructure.dedicated.game import (
    Backend,
    Binding,
    DedicatedGame,
    HostState,
    Operation,
    OperationKind,
    Writer,
)
from infrastructure.dedicated.stopped_start import (
    Dispatch,
    HostObservation,
    MinecraftObservation,
    RegisteredHost,
    StartOutcomeUnknown,
    StartProgress,
    StartRecord,
    StoppedHostWorker,
)

SANDBOX = DeploymentIdentity("dedicated-sandbox", "111111111111", "ap-northeast-1", "wc2-sandbox")
LEGACY = LegacyBoundaries(
    "222222222222", frozenset({"i-legacy"}), "/legacy/", "example.org", frozenset()
)


def record(game_id: str = "one", state: HostState = HostState.STOPPED) -> StartRecord:
    binding = Binding(game_id, 5, 7, Writer(Backend.DEDICATED, 3))
    game, operation = DedicatedGame(binding, state).begin(
        writer=binding.writer, kind=OperationKind.START, request_id="request-1"
    )
    return StartRecord(game, RegisteredHost(SANDBOX, binding, f"i-{game_id}"), operation)


@dataclass
class Store:
    rows: dict[str, StartRecord]
    fail_for: Dispatch | None = None

    def read(self, game_id: str) -> StartRecord | None:
        return self.rows.get(game_id)

    def compare_and_set(self, before: StartRecord, after: StartRecord) -> bool:
        game_id = before.game.binding.game_id
        if self.rows.get(game_id) != before or after.dispatch == self.fail_for:
            return False
        self.rows[game_id] = after
        return True


@dataclass
class Ports:
    state: HostState = HostState.STOPPED
    ready: bool = False
    observed_host: RegisteredHost | None = None
    probe_host: RegisteredHost | None = None
    probe_operation: Operation | None = None
    error: Exception | None = None
    during_request: Callable[[], None] | None = None
    observations: int = 0
    probes: int = 0
    requests: list[tuple[RegisteredHost, Operation]] = field(default_factory=list)

    def observe_host(self, host: RegisteredHost) -> HostObservation:
        self.observations += 1
        return HostObservation(self.observed_host or host, self.state)

    def request_start(self, host: RegisteredHost, operation: Operation) -> None:
        self.requests.append((host, operation))
        if self.during_request is not None:
            self.during_request()
        if self.error is not None:
            raise self.error

    def probe_minecraft(self, host: RegisteredHost, operation: Operation) -> MinecraftObservation:
        self.probes += 1
        return MinecraftObservation(
            self.probe_host or host, self.probe_operation or operation, self.ready
        )


@pytest.fixture
def setup() -> tuple[StartRecord, Store, Ports, StoppedHostWorker]:
    row = record()
    db, ports = Store({"one": row}), Ports()
    return row, db, ports, StoppedHostWorker(db, ports, SANDBOX, LEGACY)


def test_stopped_to_ready_requires_fresh_minecraft_acceptance(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker],
) -> None:
    row, db, ports, worker = setup
    assert worker.advance(row.operation) == StartProgress.WAITING
    assert db.rows["one"].dispatch == Dispatch.ACCEPTED
    assert db.rows["one"].game.state == HostState.STOPPED
    assert worker.advance(row.operation) == StartProgress.WAITING
    assert ports.probes == 0
    ports.state = HostState.RUNNING
    assert worker.advance(row.operation) == StartProgress.WAITING
    assert db.rows["one"].game.active == row.operation
    ports.ready = True
    assert worker.advance(row.operation) == StartProgress.READY
    game = db.rows["one"].game
    assert game.state == HostState.RUNNING
    assert game.running_operation == row.operation
    assert game.active is None
    assert worker.advance(row.operation) == StartProgress.READY
    assert ports.probes == 2
    assert ports.requests == [(row.host, row.operation)]


@pytest.mark.parametrize("state", [HostState.ABSENT, HostState.RUNNING, HostState.UNKNOWN])
def test_external_nonstopped_host_never_submits(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker], state: HostState
) -> None:
    row, db, ports, worker = setup
    ports.state = state
    assert worker.advance(row.operation) == StartProgress.BLOCKED
    assert db.rows["one"] == row
    assert not ports.requests


def test_valid_domain_start_for_an_absent_host_is_outside_this_worker() -> None:
    row = record(state=HostState.ABSENT)
    db, ports = Store({"one": row}), Ports()
    assert (
        StoppedHostWorker(db, ports, SANDBOX, LEGACY).advance(row.operation)
        == StartProgress.BLOCKED
    )
    assert ports.observations == 0


@pytest.mark.parametrize("field", ["game", "generation", "incarnation", "writer", "operation"])
def test_stale_identity_rejected_without_port_io(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker], field: str
) -> None:
    row, _db, ports, worker = setup
    binding = row.operation.binding
    operation = replace(
        row.operation,
        binding=replace(
            binding,
            game_id="another" if field == "game" else binding.game_id,
            generation=binding.generation + (field == "generation"),
            incarnation=binding.incarnation + (field == "incarnation"),
            writer=replace(binding.writer, revision=binding.writer.revision + (field == "writer")),
        ),
        revision=row.operation.revision + (field == "operation"),
    )
    assert worker.advance(operation) == StartProgress.STALE
    assert ports.observations == 0
    assert not ports.requests


@pytest.mark.parametrize(
    "scope",
    [
        replace(SANDBOX, account_id=LEGACY.account_id),
        replace(SANDBOX, region="eu-west-1"),
        replace(SANDBOX, namespace="wc2-sandbox-other"),
    ],
)
def test_deployment_mismatch_prevents_port_io(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker], scope: DeploymentIdentity
) -> None:
    row, db, ports, worker = setup
    db.rows["one"] = replace(row, host=replace(row.host, deployment=scope))
    with pytest.raises(ValueError, match="deployment identity"):
        worker.advance(row.operation)
    assert ports.observations == 0


def test_legacy_instance_reference_rejected_before_observation(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker],
) -> None:
    row, db, ports, worker = setup
    db.rows["one"] = replace(row, host=replace(row.host, instance_id="i-legacy"))
    with pytest.raises(ValueError, match="resource reference"):
        worker.advance(row.operation)
    assert ports.observations == 0


def test_host_observation_mismatch_does_not_submit(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker],
) -> None:
    row, _db, ports, worker = setup
    ports.observed_host = replace(row.host, instance_id="i-mismatch")
    assert worker.advance(row.operation) == StartProgress.BLOCKED
    assert not ports.requests


@pytest.mark.parametrize("mismatch", ["host", "operation"])
def test_matching_ec2_does_not_accept_wrong_minecraft_proof(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker], mismatch: str
) -> None:
    row, db, ports, worker = setup
    assert worker.advance(row.operation) == StartProgress.WAITING
    ports.state, ports.ready = HostState.RUNNING, True
    if mismatch == "host":
        ports.probe_host = replace(row.host, instance_id="i-wrong")
    else:
        ports.probe_operation = replace(row.operation, request_id="old")
    assert worker.advance(row.operation) == StartProgress.BLOCKED
    assert db.rows["one"].game.state == HostState.STOPPED


@pytest.mark.parametrize("milestone", [Dispatch.CLAIMED, Dispatch.ACCEPTED, Dispatch.COMPLETE])
def test_store_compare_and_set_failure_never_replays_or_reports_ready(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker], milestone: Dispatch
) -> None:
    row, db, ports, worker = setup
    db.fail_for = milestone
    if milestone == Dispatch.COMPLETE:
        assert worker.advance(row.operation) == StartProgress.WAITING
        ports.state, ports.ready = HostState.RUNNING, True
    assert worker.advance(row.operation) == StartProgress.STALE
    assert db.rows["one"].game.state != HostState.RUNNING
    if milestone == Dispatch.CLAIMED:
        assert not ports.requests
    else:
        assert len(ports.requests) == 1
    if milestone == Dispatch.ACCEPTED:
        assert worker.advance(row.operation) == StartProgress.UNCERTAIN
        assert len(ports.requests) == 1


def test_unknown_acknowledgement_retains_the_active_fence_without_resend(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker],
) -> None:
    row, db, ports, worker = setup
    ports.error = StartOutcomeUnknown("ambiguous transport result")
    assert worker.advance(row.operation) == StartProgress.UNCERTAIN
    uncertain = db.rows["one"]
    assert uncertain.dispatch == Dispatch.UNCERTAIN
    assert uncertain.game.state == HostState.UNKNOWN
    assert uncertain.game.active == row.operation
    ports.state, ports.ready = HostState.RUNNING, True
    assert worker.advance(row.operation) == StartProgress.UNCERTAIN
    assert len(ports.requests) == 1
    assert not ports.probes


def test_second_worker_cannot_send_while_first_worker_owns_claim(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker],
) -> None:
    row, db, ports, worker = setup
    other = StoppedHostWorker(db, ports, SANDBOX, LEGACY)

    def during_request() -> None:
        assert db.rows["one"].dispatch == Dispatch.CLAIMED
        assert other.advance(row.operation) == StartProgress.UNCERTAIN

    ports.during_request = during_request
    assert worker.advance(row.operation) == StartProgress.WAITING
    assert len(ports.requests) == 1


def test_three_games_get_independent_claims() -> None:
    rows = {key: record(key) for key in ("one", "two", "three")}
    db, ports = Store(rows.copy()), Ports()
    worker = StoppedHostWorker(db, ports, SANDBOX, LEGACY)
    for row in rows.values():
        assert worker.advance(row.operation) == StartProgress.WAITING
    assert ports.requests == [(row.host, row.operation) for row in rows.values()]


def test_worker_failure_after_claim_keeps_the_fence(
    setup: tuple[StartRecord, Store, Ports, StoppedHostWorker],
) -> None:
    row, db, ports, worker = setup
    ports.error = RuntimeError("worker interrupted before recording the result")
    with pytest.raises(RuntimeError, match="worker interrupted"):
        worker.advance(row.operation)
    assert db.rows["one"].dispatch == Dispatch.CLAIMED
    assert db.rows["one"].game.active == row.operation
    ports.error = None
    assert worker.advance(row.operation) == StartProgress.UNCERTAIN
    assert len(ports.requests) == 1
