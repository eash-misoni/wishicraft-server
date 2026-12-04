from __future__ import annotations

import socket
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import boto3  # type: ignore[import-untyped]
import pytest

from infrastructure.dedicated.ec2_start import Ec2StartAdapter
from infrastructure.dedicated.game import HostState
from infrastructure.dedicated.stopped_start import (
    Dispatch,
    MinecraftObservation,
    StartProgress,
    StoppedHostWorker,
)
from tests.unit.test_dedicated_stopped_start import LEGACY, SANDBOX, Store, record


@dataclass
class Wire:
    mode: str = "ok"
    account: str = SANDBOX.account_id
    owner: str = SANDBOX.account_id
    instance: str = "i-one"
    state: str = "stopped"
    acknowledgement: str = "i-one"
    calls: list[dict[str, list[str]]] = field(default_factory=list)
    release: threading.Event = field(default_factory=threading.Event)

    @property
    def writes(self) -> list[dict[str, list[str]]]:
        return [call for call in self.calls if call["Action"] == ["StartInstances"]]


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[tuple[Wire, Any]]:
    # No ambient profile, credential files, metadata, proxy, or non-loopback connection.
    for name in ("AWS_CONFIG_FILE", "AWS_SHARED_CREDENTIALS_FILE"):
        monkeypatch.setenv(name, str(tmp_path / "absent"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("AWS_MAX_ATTEMPTS", "8")
    monkeypatch.setenv("AWS_RETRY_MODE", "adaptive")
    connect = socket.socket.connect

    def loopback_only(sock: socket.socket, address: tuple[str, int]) -> None:
        assert address[0] == "127.0.0.1", "non-loopback connection is forbidden"
        connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", loopback_only)
    state = Wire()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_POST(self) -> None:
            call = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            state.calls.append(call)
            action = call["Action"][0]
            status = 200
            if action == "GetCallerIdentity":
                body = (
                    '<GetCallerIdentityResponse xmlns="https://sts.amazonaws.com/doc/2011-06-15/">'
                    f"<GetCallerIdentityResult><Account>{state.account}</Account>"
                    "<Arn>arn:aws:iam::111111111111:user/test</Arn><UserId>test</UserId>"
                    "</GetCallerIdentityResult></GetCallerIdentityResponse>"
                )
            elif action == "DescribeInstances":
                body = (
                    '<DescribeInstancesResponse xmlns="http://ec2.amazonaws.com/doc/2016-11-15/">'
                    f"<reservationSet><item><ownerId>{state.owner}</ownerId>"
                    f"<instancesSet><item><instanceId>{state.instance}</instanceId>"
                    f"<instanceState><name>{state.state}</name></instanceState>"
                    "</item></instancesSet></item></reservationSet></DescribeInstancesResponse>"
                )
            else:
                assert action == "StartInstances"
                if state.mode == "timeout":
                    state.release.wait(5)
                    return
                if state.mode == "500":
                    status = 500
                    body = (
                        "<Response><Errors><Error><Code>InternalError</Code>"
                        "<Message>synthetic</Message></Error></Errors>"
                        "<RequestID>test</RequestID></Response>"
                    )
                elif state.mode == "malformed":
                    body = "not XML"
                else:
                    body = (
                        '<StartInstancesResponse xmlns="http://ec2.amazonaws.com/doc/2016-11-15/">'
                        f"<instancesSet><item><instanceId>{state.acknowledgement}</instanceId>"
                        "<previousState><code>80</code><name>stopped</name></previousState>"
                        "<currentState><code>0</code><name>pending</name></currentState>"
                        "</item></instancesSet></StartInstancesResponse>"
                    )
            payload = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/xml")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    session = boto3.Session(
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        aws_session_token="testing",
        region_name=SANDBOX.region,
    )
    create_client = session.client

    def client(service: str, **kwargs: Any) -> Any:
        # Only redirect the transport endpoint; retain the adapter's actual SDK config.
        kwargs["endpoint_url"] = f"http://127.0.0.1:{server.server_port}"
        return create_client(service, **kwargs)

    monkeypatch.setattr(session, "client", client)
    try:
        yield state, session
    finally:
        state.release.set()
        server.shutdown()
        server.server_close()
        thread.join()


def worker_for(session: Any) -> tuple[Store, Ec2StartAdapter, StoppedHostWorker]:
    row = record()
    store = Store({"one": row})
    adapter = Ec2StartAdapter(
        session=session,
        registered=row.host,
        expected=SANDBOX,
        legacy=LEGACY,
        minecraft=lambda host, operation: MinecraftObservation(host, operation, False),
    )
    return store, adapter, StoppedHostWorker(store, adapter, SANDBOX, LEGACY)


@pytest.mark.parametrize("mode", ["500", "timeout", "malformed"])
def test_wire_failure_sends_once_and_worker_never_replays(
    wire: tuple[Wire, Any], mode: str
) -> None:
    state, session = wire
    state.mode = mode
    store, adapter, worker = worker_for(session)
    operation = store.rows["one"].operation
    assert adapter._ec2.meta.config.retries == {"mode": "standard", "total_max_attempts": 1}
    assert worker.advance(operation) == StartProgress.UNCERTAIN
    assert len(state.writes) == 1
    assert store.rows["one"].dispatch == Dispatch.UNCERTAIN
    assert store.rows["one"].game.state == HostState.UNKNOWN
    calls = len(state.calls)
    assert worker.advance(operation) == StartProgress.UNCERTAIN
    assert len(state.calls) == calls
    assert len(state.writes) == 1


def test_success_is_waiting_until_minecraft_proof(wire: tuple[Wire, Any]) -> None:
    state, session = wire
    store, _adapter, worker = worker_for(session)
    operation = store.rows["one"].operation
    assert worker.advance(operation) == StartProgress.WAITING
    assert store.rows["one"].dispatch == Dispatch.ACCEPTED
    assert state.writes == [
        {"Action": ["StartInstances"], "Version": ["2016-11-15"], "InstanceId.1": ["i-one"]}
    ]
    assert worker.advance(operation) == StartProgress.WAITING
    state.state = "running"
    assert worker.advance(operation) == StartProgress.WAITING
    assert store.rows["one"].game.state == HostState.STOPPED
    assert store.rows["one"].game.active == operation
    assert len(state.writes) == 1


@pytest.mark.parametrize("field", ["account", "owner", "instance"])
def test_remote_identity_mismatch_never_writes(wire: tuple[Wire, Any], field: str) -> None:
    state, session = wire
    setattr(state, field, "mismatch")
    store, _adapter, worker = worker_for(session)
    with pytest.raises(ValueError, match="match"):
        worker.advance(store.rows["one"].operation)
    assert state.writes == []
    assert store.rows["one"].dispatch == Dispatch.UNSENT


@pytest.mark.parametrize("field", ["region", "namespace", "instance", "binding"])
def test_trusted_registration_mismatch_never_writes(wire: tuple[Wire, Any], field: str) -> None:
    state, session = wire
    store, _adapter, worker = worker_for(session)
    row = store.rows["one"]
    host = row.host
    if field in {"region", "namespace"}:
        host = replace(host, deployment=replace(host.deployment, **{field: "mismatch"}))
    elif field == "instance":
        host = replace(host, instance_id="i-another")
    else:
        host = replace(host, binding=replace(host.binding, generation=99))
    store.rows["one"] = replace(row, host=host)
    if field == "binding":
        assert worker.advance(row.operation) == StartProgress.STALE
    else:
        with pytest.raises(ValueError, match="match"):
            worker.advance(row.operation)
    assert state.calls == []


@pytest.mark.parametrize("field", ["region", "retry"])
def test_client_configuration_drift_prevents_write(wire: tuple[Wire, Any], field: str) -> None:
    state, session = wire
    store, adapter, worker = worker_for(session)
    if field == "region":
        adapter._ec2.meta._client_config.region_name = "eu-west-1"
    else:
        adapter._ec2.meta.config.retries["total_max_attempts"] = 8
    with pytest.raises(ValueError, match="client region"):
        worker.advance(store.rows["one"].operation)
    assert state.calls == []


def test_bad_acknowledgement_is_uncertain_without_replay(wire: tuple[Wire, Any]) -> None:
    state, session = wire
    state.acknowledgement = "i-wrong"
    store, _adapter, worker = worker_for(session)
    operation = store.rows["one"].operation
    assert worker.advance(operation) == StartProgress.UNCERTAIN
    assert worker.advance(operation) == StartProgress.UNCERTAIN
    assert len(state.writes) == 1


@pytest.mark.parametrize("field", ["account", "owner", "instance", "state"])
def test_post_claim_preflight_rechecks_identity_and_state(
    wire: tuple[Wire, Any], field: str
) -> None:
    state, session = wire
    store, _adapter, worker = worker_for(session)
    compare_and_set = store.compare_and_set

    def claim(before: Any, after: Any) -> bool:
        result = compare_and_set(before, after)
        if after.dispatch == Dispatch.CLAIMED:
            setattr(state, field, "running" if field == "state" else "mismatch")
        return result

    store.compare_and_set = claim  # type: ignore[method-assign]
    operation = store.rows["one"].operation
    with pytest.raises(ValueError):
        worker.advance(operation)
    assert store.rows["one"].dispatch == Dispatch.CLAIMED
    assert worker.advance(operation) == StartProgress.UNCERTAIN
    assert state.writes == []


def test_ready_requires_explicit_injected_minecraft_proof(wire: tuple[Wire, Any]) -> None:
    state, session = wire
    store, adapter, worker = worker_for(session)
    operation = store.rows["one"].operation
    assert worker.advance(operation) == StartProgress.WAITING
    state.state = "running"
    assert worker.advance(operation) == StartProgress.WAITING
    adapter._minecraft = lambda host, op: MinecraftObservation(host, op, True)
    assert worker.advance(operation) == StartProgress.READY
    assert store.rows["one"].game.state == HostState.RUNNING
    assert len(state.writes) == 1


def test_direct_wrong_operation_is_rejected_before_io(wire: tuple[Wire, Any]) -> None:
    state, session = wire
    store, adapter, _worker = worker_for(session)
    row = store.rows["one"]
    operation = replace(row.operation, binding=replace(row.operation.binding, generation=99))
    with pytest.raises(ValueError, match="START operation"):
        adapter.request_start(row.host, operation)
    assert state.calls == []
