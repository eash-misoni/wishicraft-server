from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from typing import Any

import pytest
from nacl.signing import SigningKey

from infrastructure.dedicated.connection_evidence import (
    DOMAIN,
    Challenge,
    ConnectionTarget,
    ConnectionVerifier,
    Endpoint,
    Issuer,
    SignedClaim,
    canonical,
    unqualified_readiness,
)
from tests.unit.test_dedicated_stopped_start import record


class LocalAuthority:
    """Fixture ground truth is configured independently, never copied from a request."""

    def __init__(self, target: ConnectionTarget) -> None:
        self.target = target
        self.run_key = SigningKey.generate()
        self.connection_key = SigningKey.generate()

    def verifier(self) -> ConnectionVerifier:
        return ConnectionVerifier(
            domain="local-fixture-only",
            run_issuer=Issuer("fixture-run", bytes(self.run_key.verify_key)),
            observer=Issuer("fixture-observer", bytes(self.connection_key.verify_key)),
        )

    def claims(
        self,
        ticket: Challenge,
        *,
        assurance: str = "synthetic-login",
        transcript: bytes = b"synthetic-connection-record",
        **overrides: Any,
    ) -> tuple[SignedClaim, SignedClaim]:
        digest = hashlib.sha256(transcript).hexdigest()
        claims = []
        for role, issuer, key in (
            ("run", "fixture-run", self.run_key),
            ("connection", "fixture-observer", self.connection_key),
        ):
            data = {
                "schema": 1,
                "issuer": issuer,
                "role": role,
                "domain": "local-fixture-only",
                "target": asdict(self.target),
                "nonce": ticket.nonce,
                "issued_at": ticket.issued_at,
                "expires_at": ticket.expires_at,
                "connection_digest": digest,
                "assurance": assurance,
            }
            data.update(overrides)
            payload = canonical(data)
            claims.append(SignedClaim(payload, key.sign(DOMAIN + payload).signature))
        return claims[0], claims[1]


def target() -> ConnectionTarget:
    row = record()
    return ConnectionTarget(
        "world-fixture-one", row.host, row.operation, Endpoint("127.0.0.1", 25565)
    )


def test_valid_synthetic_pair_is_not_real_join_or_application_readiness() -> None:
    subject = target()
    authority = LocalAuthority(subject)
    verifier = authority.verifier()
    ticket = verifier.challenge(subject, now=1000)
    run, connection = authority.claims(ticket)
    result = verifier.verify(ticket, current=target(), run=run, connection=connection, now=1001)
    assert result is not None
    assert result.assurance == "synthetic-login"
    assert not result.real_player_join
    assert not unqualified_readiness(subject).accepts_connections


@pytest.mark.parametrize(
    "field",
    [
        "world",
        "game",
        "generation",
        "incarnation",
        "writer",
        "instance",
        "operation",
        "endpoint",
    ],
)
def test_signed_wrong_target_or_previous_start_is_rejected(field: str) -> None:
    current = target()
    host = current.host
    binding = replace(
        host.binding,
        game_id="other" if field == "game" else host.binding.game_id,
        generation=99 if field == "generation" else host.binding.generation,
        incarnation=99 if field == "incarnation" else host.binding.incarnation,
        writer=replace(host.binding.writer, revision=99)
        if field == "writer"
        else host.binding.writer,
    )
    wrong = replace(
        current,
        world_id="other-world" if field == "world" else current.world_id,
        host=replace(
            host,
            binding=binding,
            instance_id="i-other" if field == "instance" else host.instance_id,
        ),
        operation=replace(
            current.operation,
            binding=binding,
            request_id="previous" if field == "operation" else current.operation.request_id,
        ),
        endpoint=Endpoint("127.0.0.2", 25565) if field == "endpoint" else current.endpoint,
    )
    authority = LocalAuthority(wrong)
    verifier = authority.verifier()
    ticket = verifier.challenge(current, now=1000)
    run, connection = authority.claims(ticket)
    assert (
        verifier.verify(ticket, current=target(), run=run, connection=connection, now=1001) is None
    )


@pytest.mark.parametrize(
    "override",
    [
        {"issuer": "attacker"},
        {"domain": "other"},
        {"nonce": "old"},
        {"issued_at": 1002},
        {"expires_at": 1001},
        {"expires_at": 2000},
        {"schema": True},
        {"extra": "ignored?"},
    ],
)
def test_signed_invalid_metadata_is_rejected(override: dict[str, Any]) -> None:
    authority = LocalAuthority(target())
    verifier = authority.verifier()
    ticket = verifier.challenge(target(), now=1000)
    run, connection = authority.claims(ticket, **override)
    assert (
        verifier.verify(ticket, current=target(), run=run, connection=connection, now=1001) is None
    )


def test_forgery_wrong_key_and_tampering_fail() -> None:
    authority = LocalAuthority(target())
    for tamper in (False, True):
        verifier = authority.verifier()
        ticket = verifier.challenge(target(), now=1000)
        run, connection = authority.claims(ticket)
        if tamper:
            run = replace(run, payload=run.payload + b" ")
        else:
            run = replace(run, signature=SigningKey.generate().sign(DOMAIN + run.payload).signature)
        assert (
            verifier.verify(ticket, current=target(), run=run, connection=connection, now=1001)
            is None
        )


def test_concurrent_replay_and_restart_are_rejected() -> None:
    authority = LocalAuthority(target())
    verifier = authority.verifier()
    ticket = verifier.challenge(target(), now=1000)
    run, connection = authority.claims(ticket)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: verifier.verify(
                    ticket, current=target(), run=run, connection=connection, now=1001
                ),
                range(2),
            )
        )
    assert sum(result is not None for result in results) == 1
    assert (
        authority.verifier().verify(
            ticket, current=target(), run=run, connection=connection, now=1001
        )
        is None
    )
    fresh = verifier.challenge(target(), now=1002)
    assert fresh.nonce != ticket.nonce
    assert (
        verifier.verify(fresh, current=target(), run=run, connection=connection, now=1003) is None
    )


def test_expired_pair_and_independent_transcript_mismatch_fail() -> None:
    authority = LocalAuthority(target())
    for now in (1001, 1030):
        verifier = authority.verifier()
        ticket = verifier.challenge(target(), now=1000)
        run, connection = authority.claims(ticket)
        if now == 1001:
            _, connection = authority.claims(ticket, transcript=b"different-connection")
        assert (
            verifier.verify(ticket, current=target(), run=run, connection=connection, now=now)
            is None
        )


def test_status_pair_does_not_claim_login() -> None:
    authority = LocalAuthority(target())
    verifier = authority.verifier()
    ticket = verifier.challenge(target(), now=1000)
    run, connection = authority.claims(ticket, assurance="java-status")
    result = verifier.verify(ticket, current=target(), run=run, connection=connection, now=1001)
    assert result is not None and result.assurance == "java-status"
    assert not result.real_player_join


def test_same_key_cannot_fill_both_independent_roles() -> None:
    key = bytes(SigningKey.generate().verify_key)
    with pytest.raises(ValueError, match="independent"):
        ConnectionVerifier(
            domain="fixture", run_issuer=Issuer("run", key), observer=Issuer("observer", key)
        )


@pytest.mark.parametrize("changed", ["operation", "endpoint"])
def test_current_target_change_invalidates_unexpired_outstanding_challenge(changed: str) -> None:
    subject = target()
    authority = LocalAuthority(subject)
    verifier = authority.verifier()
    ticket = verifier.challenge(subject, now=1000)
    run, connection = authority.claims(ticket)
    current = (
        replace(subject, operation=replace(subject.operation, request_id="new-current-start"))
        if changed == "operation"
        else replace(subject, endpoint=Endpoint("127.0.0.2", 25565))
    )
    assert (
        verifier.verify(ticket, current=current, run=run, connection=connection, now=1001) is None
    )
