"""Repository-only worker for starting a registered, stopped dedicated host."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol

from infrastructure.dedicated.deployment import (
    DeploymentIdentity,
    LegacyBoundaries,
    SandboxReferences,
    validate_sandbox,
)
from infrastructure.dedicated.game import (
    Backend,
    Binding,
    DedicatedGame,
    HostState,
    Operation,
    OperationKind,
)


@dataclass(frozen=True)
class RegisteredHost:
    deployment: DeploymentIdentity
    binding: Binding
    instance_id: str


class Dispatch(StrEnum):
    UNSENT = "unsent"
    CLAIMED = "claimed"
    ACCEPTED = "accepted"
    UNCERTAIN = "uncertain"
    COMPLETE = "complete"


@dataclass(frozen=True)
class StartRecord:
    game: DedicatedGame
    host: RegisteredHost
    operation: Operation
    dispatch: Dispatch = Dispatch.UNSENT


class StartStore(Protocol):
    def read(self, game_id: str) -> StartRecord | None: ...

    def compare_and_set(self, before: StartRecord, after: StartRecord) -> bool:
        """Atomically check the whole current binding and operation, plus dispatch state."""
        ...


@dataclass(frozen=True)
class HostObservation:
    host: RegisteredHost
    state: HostState


@dataclass(frozen=True)
class MinecraftObservation:
    host: RegisteredHost
    operation: Operation
    accepts_connections: bool


class StartOutcomeUnknown(RuntimeError):
    """Transport failure or externally ambiguous acknowledgement, not a retry signal."""


class StartPorts(Protocol):
    def observe_host(self, host: RegisteredHost) -> HostObservation: ...

    def request_start(self, host: RegisteredHost, operation: Operation) -> None:
        """Return only on acknowledgement. Ambiguous outcomes raise StartOutcomeUnknown."""
        ...

    def probe_minecraft(self, host: RegisteredHost, operation: Operation) -> MinecraftObservation:
        """Return fresh Minecraft-protocol readiness and verified Game/host identity."""
        ...


class StartProgress(StrEnum):
    BLOCKED = "blocked"
    WAITING = "waiting"
    READY = "ready"
    UNCERTAIN = "uncertain"
    STALE = "stale"


@dataclass(frozen=True)
class StoppedHostWorker:
    store: StartStore
    ports: StartPorts
    expected: DeploymentIdentity
    legacy: LegacyBoundaries

    def advance(self, operation: Operation) -> StartProgress:
        row = self.store.read(operation.binding.game_id)
        if (
            row is None
            or row.operation != operation
            or operation.kind is not OperationKind.START
            or operation.binding.writer.backend is not Backend.DEDICATED
            or row.game.binding != operation.binding
            or row.host.binding != operation.binding
        ):
            return StartProgress.STALE
        validate_sandbox(
            requested=row.host.deployment,
            expected=self.expected,
            references=SandboxReferences((row.host.instance_id,), (), ()),
            legacy=self.legacy,
        )
        if row.dispatch is Dispatch.COMPLETE:
            return (
                StartProgress.READY
                if row.game.running_operation == operation and row.game.state is HostState.RUNNING
                else StartProgress.STALE
            )
        if row.game.active != operation:
            return StartProgress.STALE
        if row.dispatch in {Dispatch.CLAIMED, Dispatch.UNCERTAIN}:
            # CLAIMED may mean a worker crashed after sending. It is never a resend lease.
            return StartProgress.UNCERTAIN
        if row.game.state is not HostState.STOPPED:
            return StartProgress.BLOCKED
        if row.dispatch is Dispatch.UNSENT:
            return self._submit(row)
        return self._confirm(row)

    def _submit(self, row: StartRecord) -> StartProgress:
        observed = self.ports.observe_host(row.host)
        if observed.host != row.host or observed.state is not HostState.STOPPED:
            return StartProgress.BLOCKED
        claimed = replace(row, dispatch=Dispatch.CLAIMED)
        if not self.store.compare_and_set(row, claimed):
            return StartProgress.STALE
        try:
            self.ports.request_start(row.host, row.operation)
        except StartOutcomeUnknown:
            uncertain = replace(
                claimed,
                dispatch=Dispatch.UNCERTAIN,
                game=claimed.game.record_uncertain(row.operation),
            )
            return (
                StartProgress.UNCERTAIN
                if self.store.compare_and_set(claimed, uncertain)
                else StartProgress.STALE
            )
        accepted = replace(claimed, dispatch=Dispatch.ACCEPTED)
        return (
            StartProgress.WAITING
            if self.store.compare_and_set(claimed, accepted)
            else StartProgress.STALE
        )

    def _confirm(self, row: StartRecord) -> StartProgress:
        observed = self.ports.observe_host(row.host)
        if observed.host != row.host:
            return StartProgress.BLOCKED
        if observed.state is not HostState.RUNNING:
            return StartProgress.WAITING
        proof = self.ports.probe_minecraft(row.host, row.operation)
        if proof.host != row.host or proof.operation != row.operation:
            return StartProgress.BLOCKED
        if not proof.accepts_connections:
            return StartProgress.WAITING
        completed = replace(
            row,
            dispatch=Dispatch.COMPLETE,
            game=row.game.finish(row.operation),
        )
        return (
            StartProgress.READY
            if self.store.compare_and_set(row, completed)
            else StartProgress.STALE
        )
