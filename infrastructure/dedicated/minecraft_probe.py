"""Java status transport only. SLP/MOTD cannot authenticate a Game or a run."""

from __future__ import annotations

import json
import secrets
import socket
import struct
import time
from dataclasses import dataclass

from infrastructure.dedicated.game import Operation, OperationKind
from infrastructure.dedicated.stopped_start import MinecraftObservation, RegisteredHost

_MAX_PACKET = 1_048_576


def _varint(value: int) -> bytes:
    if not 0 <= value <= 0x7FFFFFFF:
        raise ValueError("invalid nonnegative VarInt")
    out = bytearray()
    while value > 127:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)
    return bytes(out)


def _frame(payload: bytes) -> bytes:
    return _varint(len(payload)) + payload


def _number(data: bytes, offset: int = 0) -> tuple[int, int]:
    value = 0
    for shift in range(0, 35, 7):
        if offset >= len(data):
            raise ValueError("truncated VarInt")
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if not byte & 128:
            if value > 0x7FFFFFFF:
                raise ValueError("oversized VarInt")
            return value, offset
    raise ValueError("invalid VarInt")


def _read(connection: socket.socket, size: int, deadline: float) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Java status deadline exceeded")
        connection.settimeout(remaining)
        part = connection.recv(size - len(chunks))
        if not part:
            raise ValueError("truncated Java status packet")
        chunks.extend(part)
    return bytes(chunks)


def _packet(connection: socket.socket, deadline: float) -> bytes:
    length = bytearray()
    for _ in range(5):
        length.extend(_read(connection, 1, deadline))
        if not length[-1] & 128:
            size, _ = _number(bytes(length))
            if not 0 < size <= _MAX_PACKET:
                raise ValueError("Java status packet outside size bound")
            return _read(connection, size, deadline)
    raise ValueError("invalid Java packet length")


@dataclass(frozen=True)
class JavaStatusProbe:
    address: str
    port: int
    protocol_version: int
    timeout: float = 2.0

    def responds(self) -> bool:
        """Fresh Java SLP response, not evidence of login readiness or Game identity."""
        if not self.address or not 0 < self.port < 65536 or not 0 < self.timeout <= 10:
            raise ValueError("explicit bounded status endpoint is required")
        address = self.address.encode("utf-8")
        if len(address) > 255:
            raise ValueError("Java status address is too long")
        version = _varint(self.protocol_version)
        deadline = time.monotonic() + self.timeout
        try:
            with socket.create_connection((self.address, self.port), timeout=self.timeout) as peer:
                peer.settimeout(max(0.001, deadline - time.monotonic()))
                peer.sendall(
                    _frame(
                        b"\x00"
                        + version
                        + _varint(len(address))
                        + address
                        + struct.pack(">H", self.port)
                        + b"\x01"
                    )
                    + _frame(b"\x00")
                )
                status = _packet(peer, deadline)
                packet_id, offset = _number(status)
                size, offset = _number(status, offset)
                if packet_id != 0 or size != len(status) - offset:
                    return False
                document = json.loads(status[offset:].decode("utf-8"))
                if (
                    not isinstance(document, dict)
                    or not isinstance(document.get("version"), dict)
                    or type(document["version"].get("protocol")) is not int
                    or not isinstance(document["version"].get("name"), str)
                    or not isinstance(document.get("players"), dict)
                    or any(
                        type(document["players"].get(key)) is not int
                        or document["players"][key] < 0
                        for key in ("max", "online")
                    )
                    or not isinstance(document.get("description"), str | dict)
                ):
                    return False
                nonce = secrets.token_bytes(8)
                peer.sendall(_frame(b"\x01" + nonce))
                return _packet(peer, deadline) == b"\x01" + nonce
        except (OSError, ValueError):
            return False


@dataclass(frozen=True)
class UnattestedMinecraftProbe:
    """Fail closed until a reviewed, independent run-attestation source exists."""

    registered: RegisteredHost
    protocol: JavaStatusProbe

    def __call__(self, host: RegisteredHost, operation: Operation) -> MinecraftObservation:
        if (
            host == self.registered
            and operation.binding == host.binding
            and operation.kind is OperationKind.START
        ):
            self.protocol.responds()
        # A nonce proves only fresh protocol response. Never reflect caller IDs as proof.
        return MinecraftObservation(host, operation, False)
