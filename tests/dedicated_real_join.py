"""Test-only bridge: actual local client reads, existing fixture signing, model worker.

It is not a production connection observer or readiness adapter. Existing signing
configuration and verifier code are reused unchanged, with synthetic-login assurance.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from infrastructure.dedicated.connection_evidence import ConnectionTarget, ConnectionVerifier
from infrastructure.dedicated.game import HostState, Operation
from infrastructure.dedicated.stopped_start import (
    HostObservation,
    MinecraftObservation,
    RegisteredHost,
    StartRecord,
)
from tests.local_world_join_evidence import ClientRead, ServerJoin, assess_local_join
from tests.unit.test_dedicated_connection_evidence import LocalAuthority


@dataclass(frozen=True)
class ExpectedWorld:
    target: ConnectionTarget
    run_id: str
    game_marker: str
    world_marker: str
    run_marker: str


@dataclass(frozen=True)
class LocalJoin:
    target: ConnectionTarget
    container_id: str
    started_at: str
    game_marker: str
    run_marker: str
    client: ClientRead
    server: ServerJoin
    invoked_ns: int
    received_ns: int
    client_source_port: int
    server_source_port: int
    destination_port: int

    def transcript(self) -> bytes:
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":")).encode()


def assess(expected: ExpectedWorld, actual: LocalJoin, accepted_ns: int) -> dict[str, object]:
    identity = (
        actual.target == expected.target
        and actual.game_marker == expected.game_marker
        and actual.run_marker == expected.run_marker
        and actual.client.run_id == actual.server.run_id == expected.run_id
        and 0 < actual.client_source_port == actual.server_source_port < 65536
        and actual.destination_port == expected.target.endpoint.port
        and len(actual.container_id) == 64
        and bool(actual.started_at)
        and accepted_ns <= actual.invoked_ns <= actual.received_ns
    )
    if not identity:
        return {"test_ready": False, "join_confirmed_ns": None, "elapsed_upper_bound_ms": None}
    result = assess_local_join(
        expected_marker=expected.world_marker,
        current_run_id=expected.run_id,
        expected_player=actual.client.player_name,
        expected_transaction=102,
        accepted_ns=accepted_ns,
        observation_received_ns=actual.received_ns,
        server=actual.server,
        client=actual.client,
    )
    ready = result["ready"] is True
    return {
        "test_ready": ready,
        "join_confirmed_ns": actual.received_ns if ready else None,
        "elapsed_upper_bound_ms": result["target_world_join_elapsed_ms"],
    }


@dataclass
class LockedStore:
    rows: dict[str, StartRecord]
    lock: threading.Lock = field(default_factory=threading.Lock)

    def read(self, game_id: str) -> StartRecord | None:
        with self.lock:
            return self.rows.get(game_id)

    def compare_and_set(self, before: StartRecord, after: StartRecord) -> bool:
        with self.lock:
            key = before.game.binding.game_id
            if self.rows.get(key) != before:
                return False
            self.rows[key] = after
            return True


@dataclass
class LocalRealJoinPorts:
    expected: dict[str, ExpectedWorld]
    start: Callable[[str], None]
    status: Callable[[str], bool]
    join: Callable[[str], LocalJoin]
    accepted_ns: dict[str, int]
    held_game: str
    entered: threading.Event = field(default_factory=threading.Event)
    release: threading.Event = field(default_factory=threading.Event)
    states: dict[str, HostState] = field(default_factory=dict)
    requests: list[str] = field(default_factory=list)
    observed: dict[str, LocalJoin] = field(default_factory=dict)
    approved: dict[str, dict[str, object]] = field(default_factory=dict)
    injected: dict[str, LocalJoin] = field(default_factory=dict)
    status_only: bool = True
    lock: threading.Lock = field(default_factory=threading.Lock)
    authorities: dict[str, LocalAuthority] = field(init=False, repr=False)
    verifiers: dict[str, ConnectionVerifier] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.authorities = {
            key: LocalAuthority(value.target) for key, value in self.expected.items()
        }
        self.verifiers = {key: authority.verifier() for key, authority in self.authorities.items()}

    def observe_host(self, host: RegisteredHost) -> HostObservation:
        return HostObservation(host, self.states.get(host.binding.game_id, HostState.STOPPED))

    def request_start(self, host: RegisteredHost, operation: Operation) -> None:
        key = host.binding.game_id
        assert (host, operation) == (
            self.expected[key].target.host,
            self.expected[key].target.operation,
        )
        with self.lock:
            self.requests.append(key)
        self.start(key)
        with self.lock:
            self.states[key] = HostState.RUNNING

    def probe_minecraft(self, host: RegisteredHost, operation: Operation) -> MinecraftObservation:
        key = host.binding.game_id
        expected = self.expected[key]
        if (host, operation) != (expected.target.host, expected.target.operation):
            return MinecraftObservation(host, operation, False)
        if not self.status(key) or self.status_only:
            return MinecraftObservation(host, operation, False)
        if key in self.injected:
            observation = self.injected[key]
        else:
            if key == self.held_game:
                self.entered.set()
                if not self.release.wait(timeout=180):
                    raise TimeoutError("bounded local observation approval gate")
            observation = self.join(key)
            self.observed[key] = observation
        verdict = assess(expected, observation, self.accepted_ns[key])
        if verdict["test_ready"] is not True:
            return MinecraftObservation(host, operation, False)
        # Existing test issuer and cryptographic verifier are unchanged. Raw real
        # join observation does not qualify this fixture as a production attester.
        authority = self.authorities[key]
        verifier = self.verifiers[key]
        now = int(time.monotonic())
        ticket = verifier.challenge(expected.target, now=now)
        run, connection = authority.claims(
            ticket, assurance="synthetic-login", transcript=observation.transcript()
        )
        proof = verifier.verify(
            ticket, current=expected.target, run=run, connection=connection, now=now
        )
        ready = proof is not None and proof.assurance == "synthetic-login"
        if ready:
            with self.lock:
                self.approved[key] = {**verdict, "model_approved_ns": time.monotonic_ns()}
        return MinecraftObservation(host, operation, ready)


@dataclass
class FixedNameResolver:
    """Replaceable local registry only; no DNS client, cache or propagation claim."""

    targets: dict[str, ConnectionTarget]

    def resolve(self, name: str) -> ConnectionTarget:
        return self.targets[name]

    def replace(self, name: str, target: ConnectionTarget) -> None:
        assert name in self.targets
        self.targets[name] = target
