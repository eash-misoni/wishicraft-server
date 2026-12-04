"""Offline signed-evidence verifier. No issuer, keys, login client or runtime wiring."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import secrets
import threading
from dataclasses import asdict, dataclass
from typing import Any

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey

from infrastructure.dedicated.game import Backend, Operation, OperationKind
from infrastructure.dedicated.stopped_start import MinecraftObservation, RegisteredHost

DOMAIN = b"wishicraft/dedicated/connection-evidence/v1\x00"
ASSURANCES = frozenset({"java-status", "synthetic-login", "login-accepted", "player-joined"})


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


@dataclass(frozen=True)
class Endpoint:
    address: str
    port: int

    def __post_init__(self) -> None:
        if str(ipaddress.ip_address(self.address)) != self.address or not 0 < self.port < 65536:
            raise ValueError("canonical literal IP and port required")


@dataclass(frozen=True)
class ConnectionTarget:
    world_id: str
    host: RegisteredHost
    operation: Operation
    endpoint: Endpoint

    def __post_init__(self) -> None:
        if (
            not self.world_id.strip()
            or self.operation.binding != self.host.binding
            or self.operation.kind is not OperationKind.START
            or self.host.binding.writer.backend is not Backend.DEDICATED
        ):
            raise ValueError("exact dedicated START/world target is required")


@dataclass(frozen=True)
class Challenge:
    target: ConnectionTarget
    nonce: str
    issued_at: int
    expires_at: int


@dataclass(frozen=True)
class Issuer:
    name: str
    public_key: bytes


@dataclass(frozen=True)
class SignedClaim:
    payload: bytes
    signature: bytes


@dataclass(frozen=True)
class VerifiedConnection:
    assurance: str
    connection_digest: str
    evidence_digest: str

    @property
    def real_player_join(self) -> bool:
        return self.assurance == "player-joined"


class ConnectionVerifier:
    def __init__(self, *, domain: str, run_issuer: Issuer, observer: Issuer) -> None:
        if (
            not domain
            or not run_issuer.name
            or not observer.name
            or run_issuer.name == observer.name
            or run_issuer.public_key == observer.public_key
        ):
            raise ValueError("two independent pinned issuers and explicit trust domain required")
        self._issuers = {"run": run_issuer, "connection": observer}
        self._keys = {role: VerifyKey(issuer.public_key) for role, issuer in self._issuers.items()}
        self._domain = domain
        self._pending: dict[str, Challenge] = {}
        self._lock = threading.Lock()

    def challenge(self, target: ConnectionTarget, *, now: int) -> Challenge:
        if type(now) is not int:
            raise ValueError("integer UTC timestamp required")
        ticket = Challenge(target, secrets.token_hex(32), now, now + 30)
        with self._lock:
            self._pending = {k: v for k, v in self._pending.items() if v.expires_at > now}
            if len(self._pending) >= 1024:
                raise ValueError("pending challenge bound reached")
            self._pending[ticket.nonce] = ticket
        return ticket

    def _claim(self, role: str, claim: SignedClaim, ticket: Challenge, now: int) -> dict[str, Any]:
        if len(claim.payload) > 8192 or len(claim.signature) != 64:
            raise ValueError("invalid signed evidence size")
        self._keys[role].verify(DOMAIN + claim.payload, claim.signature)
        data = json.loads(claim.payload)
        expected_fields = {
            "schema",
            "issuer",
            "role",
            "domain",
            "target",
            "nonce",
            "issued_at",
            "expires_at",
            "connection_digest",
            "assurance",
        }
        if (
            not isinstance(data, dict)
            or set(data) != expected_fields
            or canonical(data) != claim.payload
        ):
            raise ValueError("noncanonical evidence schema")
        if (
            type(data["schema"]) is not int
            or data["schema"] != 1
            or data["issuer"] != self._issuers[role].name
            or data["role"] != role
            or data["domain"] != self._domain
            or canonical(data["target"]) != canonical(asdict(ticket.target))
            or data["nonce"] != ticket.nonce
            or type(data["issued_at"]) is not int
            or type(data["expires_at"]) is not int
            or not ticket.issued_at <= data["issued_at"] <= now < data["expires_at"]
            or not data["expires_at"] <= ticket.expires_at
            or not isinstance(data["connection_digest"], str)
            or len(data["connection_digest"]) != 64
            or any(c not in "0123456789abcdef" for c in data["connection_digest"])
            or data["assurance"] not in ASSURANCES
        ):
            raise ValueError("evidence does not match current target/challenge")
        return data

    def verify(
        self,
        ticket: Challenge,
        *,
        current: ConnectionTarget,
        run: SignedClaim,
        connection: SignedClaim,
        now: int,
    ) -> VerifiedConnection | None:
        with self._lock:
            pending = self._pending.pop(ticket.nonce, None)
        if (
            pending != ticket
            or canonical(asdict(ticket.target)) != canonical(asdict(current))
            or type(now) is not int
            or not ticket.issued_at <= now < ticket.expires_at
        ):
            return None
        try:
            first = self._claim("run", run, ticket, now)
            second = self._claim("connection", connection, ticket, now)
            if (
                first["connection_digest"] != second["connection_digest"]
                or first["assurance"] != second["assurance"]
            ):
                return None
            digest = hashlib.sha256(
                run.payload + run.signature + connection.payload + connection.signature
            ).hexdigest()
            return VerifiedConnection(first["assurance"], first["connection_digest"], digest)
        except (BadSignatureError, ValueError, TypeError, KeyError, RecursionError):
            return None


def unqualified_readiness(target: ConnectionTarget) -> MinecraftObservation:
    """No real login/join issuer has been qualified. A signed status is still not login."""
    return MinecraftObservation(target.host, target.operation, False)
