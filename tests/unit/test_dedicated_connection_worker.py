from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from infrastructure.dedicated.connection_evidence import ConnectionTarget, Endpoint
from infrastructure.dedicated.game import HostState
from infrastructure.dedicated.stopped_start import StartProgress, StoppedHostWorker
from tests.dedicated_connection_fixture import SyntheticConnectionPorts
from tests.unit.test_dedicated_connection_evidence import LocalAuthority
from tests.unit.test_dedicated_minecraft_probe import Peer
from tests.unit.test_dedicated_stopped_start import LEGACY, SANDBOX, Store, record

pytest_plugins = ("tests.unit.test_dedicated_minecraft_probe",)


def setup_worlds(
    protocol: Any, witness: Peer
) -> tuple[Store, SyntheticConnectionPorts, StoppedHostWorker]:
    rows = {name: record(name) for name in ("A", "B")}
    targets = {
        key: ConnectionTarget(
            "world-" + key, row.host, row.operation, Endpoint(protocol.address, protocol.port)
        )
        for key, row in rows.items()
    }
    ports = SyntheticConnectionPorts(
        targets=targets,
        authorities={key: LocalAuthority(target) for key, target in targets.items()},
        protocols={key: protocol for key in targets},
        connection_records={key: lambda: witness.pings[-1] for key in targets},
    )
    store = Store(rows)
    return store, ports, StoppedHostWorker(store, ports, SANDBOX, LEGACY)


def test_two_worlds_follow_submit_ec2_proof_then_running(peer: tuple[Peer, Any]) -> None:
    _state, protocol = peer
    store, ports, worker = setup_worlds(protocol, _state)
    operations = {key: row.operation for key, row in store.rows.items()}
    for operation in operations.values():
        assert worker.advance(operation) == StartProgress.WAITING
    assert len(ports.requests) == 2
    assert ports.trace == []
    ports.state = HostState.RUNNING
    assert worker.advance(operations["B"]) == StartProgress.READY
    assert store.rows["A"].game.state == HostState.STOPPED
    assert store.rows["A"].game.active == operations["A"]
    assert worker.advance(operations["A"]) == StartProgress.READY
    assert all(row.game.state == HostState.RUNNING for row in store.rows.values())
    assert ports.trace == [
        "B:connection-check",
        "B:java-status",
        "B:synthetic-login-verified",
        "A:connection-check",
        "A:java-status",
        "A:synthetic-login-verified",
    ]
    assert len(ports.requests) == 2


@pytest.mark.parametrize("fault", ["timeout", "old-proof", "partial", "status-only", "old-start"])
def test_partial_timeout_or_old_evidence_never_finishes(peer: tuple[Peer, Any], fault: str) -> None:
    _state, protocol = peer
    store, ports, worker = setup_worlds(protocol, _state)
    operation = store.rows["A"].operation
    assert worker.advance(operation) == StartProgress.WAITING
    ports.state = HostState.RUNNING
    ports.fault = fault
    if fault == "timeout":
        ports.fault = ""
        _state.mode = "timeout"
    if fault == "status-only":
        ports.assurance = "java-status"
    if fault == "old-start":
        target = ports.targets["A"]
        previous = replace(target, operation=replace(target.operation, request_id="old-start"))
        ports.authorities["A"] = LocalAuthority(previous)
    assert worker.advance(operation) == StartProgress.WAITING
    assert store.rows["A"].game.state == HostState.STOPPED
    assert store.rows["A"].game.active == operation
    assert len(ports.requests) == 1


def test_swapped_world_issuers_cannot_complete_other_world(peer: tuple[Peer, Any]) -> None:
    _state, protocol = peer
    store, ports, worker = setup_worlds(protocol, _state)
    operation = store.rows["A"].operation
    assert worker.advance(operation) == StartProgress.WAITING
    ports.state = HostState.RUNNING
    ports.authorities["A"] = ports.authorities["B"]
    assert worker.advance(operation) == StartProgress.WAITING
    assert store.rows["A"].game.state == HostState.STOPPED


def test_third_world_is_not_a_fixed_capacity_limit(peer: tuple[Peer, Any]) -> None:
    _state, protocol = peer
    store, ports, worker = setup_worlds(protocol, _state)
    row = record("C")
    store.rows["C"] = row
    target = ConnectionTarget(
        "world-C", row.host, row.operation, Endpoint(protocol.address, protocol.port)
    )
    ports.targets["C"] = target
    ports.authorities["C"] = LocalAuthority(target)
    ports.protocols["C"] = protocol
    ports.connection_records["C"] = lambda: _state.pings[-1]
    for current in store.rows.values():
        assert worker.advance(current.operation) == StartProgress.WAITING
    assert len(ports.requests) == 3


def test_parallel_distinct_endpoints_are_isolated() -> None:
    from tests.integration.dedicated_connection_local import run

    result = run()
    assert result["worlds"] == {"A": "running", "B": "running"}
    assert result["real_minecraft_login_verified"] is False
    assert result["real_player_join_observed"] is False


def test_local_wire_witness_is_fresh_and_is_not_a_static_connection_label() -> None:
    from tests.dedicated_connection_fixture import local_java_status

    with local_java_status() as (protocol, records):
        assert protocol.responds()
        previous = records[-1]
        assert protocol.responds()
        assert records[-1] != previous
