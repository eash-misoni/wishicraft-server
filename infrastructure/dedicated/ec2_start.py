"""Unwired EC2 START ports; callers supply trusted registration and Minecraft proof."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]
from botocore.parsers import ResponseParserError  # type: ignore[import-untyped]

from infrastructure.dedicated.deployment import (
    DeploymentIdentity,
    LegacyBoundaries,
    SandboxReferences,
    validate_sandbox,
)
from infrastructure.dedicated.game import Backend, HostState, Operation, OperationKind
from infrastructure.dedicated.stopped_start import (
    HostObservation,
    MinecraftObservation,
    RegisteredHost,
    StartOutcomeUnknown,
)


class Ec2StartAdapter:
    def __init__(
        self,
        *,
        session: Any,
        registered: RegisteredHost,
        expected: DeploymentIdentity,
        legacy: LegacyBoundaries,
        minecraft: Callable[[RegisteredHost, Operation], MinecraftObservation],
    ) -> None:
        validate_sandbox(
            requested=registered.deployment,
            expected=expected,
            references=SandboxReferences((registered.instance_id,), (), ()),
            legacy=legacy,
        )
        self._registered = registered
        self._expected = expected
        self._legacy = legacy
        self._minecraft = minecraft
        credentials = session.get_credentials()
        if credentials is None:
            raise ValueError("explicit authenticated session is required")
        # Pin both clients to one credential snapshot, including refreshing sessions.
        frozen = credentials.get_frozen_credentials()
        config = Config(
            region_name=expected.region,
            retries={"mode": "standard", "total_max_attempts": 1},
            connect_timeout=2,
            read_timeout=2,
            ignore_configured_endpoint_urls=True,
        )
        options = {
            "config": config,
            "aws_access_key_id": frozen.access_key,
            "aws_secret_access_key": frozen.secret_key,
            "aws_session_token": frozen.token,
        }
        self._ec2 = session.client("ec2", **options)
        self._sts = session.client("sts", **options)

    def _check(self, host: RegisteredHost) -> None:
        if host != self._registered:
            raise ValueError("host does not match trusted registration")
        validate_sandbox(
            requested=host.deployment,
            expected=self._expected,
            references=SandboxReferences((host.instance_id,), (), ()),
            legacy=self._legacy,
        )
        for client in (self._ec2, self._sts):
            if (
                client.meta.region_name != self._expected.region
                or client.meta.config.retries.get("total_max_attempts") != 1
            ):
                raise ValueError("client region or retry policy does not match")
        if self._sts.get_caller_identity().get("Account") != self._expected.account_id:
            raise ValueError("caller account does not match")

    def observe_host(self, host: RegisteredHost) -> HostObservation:
        self._check(host)
        response = self._ec2.describe_instances(InstanceIds=[host.instance_id])
        reservations = response.get("Reservations", [])
        if (
            len(reservations) != 1
            or reservations[0].get("OwnerId") != self._expected.account_id
            or len(reservations[0].get("Instances", [])) != 1
            or reservations[0]["Instances"][0].get("InstanceId") != host.instance_id
            or response.get("NextToken")
        ):
            raise ValueError("instance ownership or registration does not match")
        name = reservations[0]["Instances"][0].get("State", {}).get("Name")
        state = {"stopped": HostState.STOPPED, "running": HostState.RUNNING}.get(
            name, HostState.UNKNOWN
        )
        return HostObservation(host, state)

    def request_start(self, host: RegisteredHost, operation: Operation) -> None:
        if (
            operation.binding != host.binding
            or operation.kind is not OperationKind.START
            or operation.binding.writer.backend is not Backend.DEDICATED
        ):
            raise ValueError("START operation does not match registered host")
        # Recheck identity and stopped state after the worker's dispatch claim.
        # A failed preflight leaves CLAIMED fenced; it is not a resend lease.
        if self.observe_host(host).state is not HostState.STOPPED:
            raise ValueError("registered host is no longer stopped")
        try:
            response = self._ec2.start_instances(InstanceIds=[host.instance_id])
        except (BotoCoreError, ClientError, ResponseParserError):
            # Even a service error may follow a successful side effect. Never retry here.
            raise StartOutcomeUnknown("EC2 START acknowledgement is uncertain") from None
        changes = response.get("StartingInstances", [])
        if (
            len(changes) != 1
            or changes[0].get("InstanceId") != host.instance_id
            or changes[0].get("PreviousState", {}).get("Name") != "stopped"
            or changes[0].get("CurrentState", {}).get("Name") not in {"pending", "running"}
        ):
            raise StartOutcomeUnknown("EC2 START acknowledgement does not match")

    def probe_minecraft(self, host: RegisteredHost, operation: Operation) -> MinecraftObservation:
        if host != self._registered or operation.binding != host.binding:
            raise ValueError("Minecraft proof target does not match registration")
        return self._minecraft(host, operation)
