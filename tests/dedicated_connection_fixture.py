"""Synthetic worker qualification only. No real login client or production attester."""

from __future__ import annotations

import json
import socketserver
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from infrastructure.dedicated.connection_evidence import ConnectionTarget
from infrastructure.dedicated.game import Operation
from infrastructure.dedicated.minecraft_probe import JavaStatusProbe
from infrastructure.dedicated.stopped_start import MinecraftObservation, RegisteredHost
from tests.unit.test_dedicated_connection_evidence import LocalAuthority
from tests.unit.test_dedicated_minecraft_probe import frame, receive
from tests.unit.test_dedicated_stopped_start import Ports


@contextmanager
def local_java_status() -> Iterator[tuple[JavaStatusProbe, list[bytes]]]:
    """A loopback SLP peer, explicitly not a Minecraft login implementation."""

    records: list[bytes] = []

    class Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            self.request.settimeout(1)
            handshake = receive(self.request)
            if receive(self.request) != b"\x00":
                return
            document = json.dumps(
                {
                    "version": {"name": "synthetic", "protocol": 0},
                    "players": {"online": 0, "max": 1},
                    "description": "fixture-only",
                }
            ).encode()
            self.request.sendall(frame(b"\x00" + frame(document)))
            ping = receive(self.request)
            records.append(handshake + document + ping)
            self.request.sendall(frame(ping))

    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield JavaStatusProbe("127.0.0.1", server.server_address[1], 0, timeout=0.5), records
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@dataclass
class SyntheticConnectionPorts(Ports):
    targets: dict[str, ConnectionTarget] = field(default_factory=dict)
    authorities: dict[str, LocalAuthority] = field(default_factory=dict)
    protocols: dict[str, JavaStatusProbe] = field(default_factory=dict)
    connection_records: dict[str, Callable[[], bytes]] = field(default_factory=dict)
    assurance: str = "synthetic-login"
    fault: str = ""
    now: int = 1000
    trace: list[str] = field(default_factory=list)

    def probe_minecraft(self, host: RegisteredHost, operation: Operation) -> MinecraftObservation:
        key = host.binding.game_id
        target = self.targets[key]
        self.trace.append(key + ":connection-check")
        if host != target.host or operation != target.operation:
            return MinecraftObservation(host, operation, False)
        if self.fault == "timeout":
            return MinecraftObservation(host, operation, False)
        authority = self.authorities[key]
        verifier = authority.verifier()
        ticket = verifier.challenge(target, now=self.now)
        # The loopback Java peer is independent of the signed run fixture.
        if not self.protocols[key].responds():
            return MinecraftObservation(host, operation, False)
        if key not in self.connection_records:
            return MinecraftObservation(host, operation, False)
        self.trace.append(key + ":java-status")
        overrides = {"nonce": "old-challenge"} if self.fault == "old-proof" else {}
        run, connection = authority.claims(
            ticket,
            assurance=self.assurance,
            transcript=self.connection_records[key](),
            **overrides,
        )
        if self.fault == "partial":
            connection = run
        verdict = verifier.verify(
            ticket, current=target, run=run, connection=connection, now=self.now + 1
        )
        # This promotion is deliberately confined to tests, with a synthetic level.
        ready = verdict is not None and verdict.assurance == "synthetic-login"
        if ready:
            self.trace.append(key + ":synthetic-login-verified")
        return MinecraftObservation(host, operation, ready)
