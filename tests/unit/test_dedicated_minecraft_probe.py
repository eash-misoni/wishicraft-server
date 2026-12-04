from __future__ import annotations

import json
import socket
import socketserver
import struct
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field, replace

import pytest

from infrastructure.dedicated.game import HostState
from infrastructure.dedicated.minecraft_probe import JavaStatusProbe, UnattestedMinecraftProbe
from infrastructure.dedicated.stopped_start import StartProgress, StoppedHostWorker
from tests.unit.test_dedicated_stopped_start import LEGACY, SANDBOX, Ports, Store, record


def receive(peer: socket.socket) -> bytes:
    length = 0
    for shift in range(0, 35, 7):
        value = peer.recv(1)
        if not value:
            raise EOFError
        length |= (value[0] & 127) << shift
        if value[0] < 128:
            break
    body = bytearray()
    while len(body) < length:
        part = peer.recv(length - len(body))
        if not part:
            raise EOFError
        body.extend(part)
    return bytes(body)


def frame(payload: bytes) -> bytes:
    size = len(payload)
    prefix = bytearray()
    while size > 127:
        prefix.append((size & 127) | 128)
        size >>= 7
    return bytes(prefix) + bytes([size]) + payload


@dataclass
class Peer:
    mode: str = "ok"
    motd: str = "fixture"
    previous_pong: bytes | None = None
    handshakes: list[bytes] = field(default_factory=list)
    pings: list[bytes] = field(default_factory=list)
    release: threading.Event = field(default_factory=threading.Event)


@pytest.fixture
def peer(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Peer, JavaStatusProbe]]:
    connect = socket.socket.connect

    def local(sock: socket.socket, address: tuple[str, int]) -> None:
        assert address[0] == "127.0.0.1"
        connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local)
    state = Peer()

    class Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            connection = self.request
            connection.settimeout(1)
            try:
                state.handshakes.append(receive(connection))
                assert receive(connection) == b"\x00"
                if state.mode == "timeout":
                    state.release.wait(1)
                    return
                if state.mode == "tcp-only":
                    connection.sendall(b"HELLO")
                    return
                if state.mode == "oversized":
                    connection.sendall(b"\xff\xff\xff\xff\x7f")
                    return
                document = json.dumps(
                    {
                        "version": {"name": "synthetic", "protocol": 0},
                        "players": {"max": 1, "online": 0},
                        "description": state.motd,
                    }
                ).encode()
                # String prefix has the same VarInt encoding as a frame's length.
                connection.sendall(frame(b"\x00" + frame(document)))
                ping = receive(connection)
                assert len(ping) == 9 and ping[0] == 1
                state.pings.append(ping)
                response = state.previous_pong if state.mode == "replay" else ping
                state.previous_pong = ping
                connection.sendall(frame(response or b"\x01" + bytes(8)))
            except (OSError, EOFError):
                return

    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    probe = JavaStatusProbe("127.0.0.1", server.server_address[1], 0, timeout=0.2)
    try:
        yield state, probe
    finally:
        state.release.set()
        server.shutdown()
        server.server_close()
        thread.join()


def test_status_handshake_and_fresh_ping(peer: tuple[Peer, JavaStatusProbe]) -> None:
    state, protocol = peer
    assert protocol.responds()
    assert state.handshakes == [
        b"\x00\x00\x09127.0.0.1" + struct.pack(">H", protocol.port) + b"\x01"
    ]
    assert len(state.pings) == 1
    assert protocol.responds()
    assert state.pings[0] != state.pings[1]


@pytest.mark.parametrize("mode", ["timeout", "tcp-only", "oversized"])
def test_tcp_or_bad_protocol_never_succeeds(peer: tuple[Peer, JavaStatusProbe], mode: str) -> None:
    state, protocol = peer
    state.mode = mode
    assert not protocol.responds()


def test_replayed_pong_does_not_prove_liveness(peer: tuple[Peer, JavaStatusProbe]) -> None:
    state, protocol = peer
    assert protocol.responds()
    state.mode = "replay"
    assert not protocol.responds()


@pytest.mark.parametrize(
    "identity", ["correct-echo", "other-game", "other-generation", "old-operation"]
)
def test_motd_identity_even_when_echoed_is_never_attestation(
    peer: tuple[Peer, JavaStatusProbe], identity: str
) -> None:
    state, protocol = peer
    row = record()
    state.motd = json.dumps(
        {
            "game": "other" if identity == "other-game" else row.host.binding.game_id,
            "generation": 99 if identity == "other-generation" else row.host.binding.generation,
            "operation": "old" if identity == "old-operation" else row.operation.request_id,
        }
    )
    result = UnattestedMinecraftProbe(row.host, protocol)(row.host, row.operation)
    assert not result.accepts_connections
    assert len(state.pings) == 1


def test_mismatching_target_is_not_contacted(peer: tuple[Peer, JavaStatusProbe]) -> None:
    state, protocol = peer
    row = record()
    verifier = UnattestedMinecraftProbe(row.host, protocol)
    wrong_host = replace(row.host, instance_id="i-other")
    assert not verifier(wrong_host, row.operation).accepts_connections
    old_operation = replace(row.operation, binding=replace(row.operation.binding, generation=99))
    assert not verifier(row.host, old_operation).accepts_connections
    assert not state.handshakes


def test_worker_remains_waiting_with_java_status_but_no_run_attestation(
    peer: tuple[Peer, JavaStatusProbe],
) -> None:
    state, protocol = peer
    row = record()
    ports = Ports()
    verifier = UnattestedMinecraftProbe(row.host, protocol)
    ports.probe_minecraft = verifier  # type: ignore[method-assign]
    store = Store({"one": row})
    worker = StoppedHostWorker(store, ports, SANDBOX, LEGACY)
    assert worker.advance(row.operation) == StartProgress.WAITING
    ports.state = HostState.RUNNING
    assert worker.advance(row.operation) == StartProgress.WAITING
    assert store.rows["one"].game.active == row.operation
    assert store.rows["one"].game.state == HostState.STOPPED
    assert len(state.pings) == 1
