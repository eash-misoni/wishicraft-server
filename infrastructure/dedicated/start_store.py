"""Candidate dedicated DynamoDB schema. No table provisioning or runtime wiring."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]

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
    Writer,
)
from infrastructure.dedicated.stopped_start import Dispatch, RegisteredHost, StartRecord


class StartStoreOutcomeUnknown(RuntimeError):
    """A conditional write may have committed. Read; never issue a replacement claim."""


def _binding(data: Any) -> Binding:
    values = (data["generation"], data["incarnation"], data["writer"]["revision"])
    if not all(type(value) is int and value >= 0 for value in values):
        raise ValueError("invalid binding revisions")
    if not isinstance(data["game_id"], str) or not data["game_id"].strip():
        raise ValueError("invalid Game identity")
    return Binding(
        data["game_id"], values[0], values[1], Writer(Backend(data["writer"]["backend"]), values[2])
    )


def _operation(data: Any) -> Operation | None:
    if data is None:
        return None
    if (
        type(data["revision"]) is not int
        or data["revision"] < 1
        or not isinstance(data["request_id"], str)
        or not data["request_id"].strip()
    ):
        raise ValueError("invalid operation identity")
    return Operation(
        _binding(data["binding"]), OperationKind(data["kind"]), data["request_id"], data["revision"]
    )


def _encode(row: StartRecord) -> str:
    payload = json.dumps({"schema": 1, "row": asdict(row)}, sort_keys=True, separators=(",", ":"))
    if len(payload.encode()) > 350_000:
        raise ValueError("dedicated START record exceeds bounded payload")
    return payload


def _decode(payload: str) -> StartRecord:
    try:
        raw = json.loads(payload)
        if type(raw["schema"]) is not int or raw["schema"] != 1:
            raise ValueError("unsupported schema")
        data = raw["row"]
        game = data["game"]
        operation = _operation(data["operation"])
        receipts = tuple(_operation(item) for item in game["receipts"])
        if operation is None or any(item is None for item in receipts):
            raise ValueError("operation required")
        if (
            type(game["held"]) is not bool
            or type(game["heartbeat_sequence"]) is not int
            or (game["save_revision"] is not None and type(game["save_revision"]) is not int)
        ):
            raise ValueError("invalid Game fields")
        row = StartRecord(
            DedicatedGame(
                _binding(game["binding"]),
                HostState(game["state"]),
                game["save_revision"],
                game["held"],
                _operation(game["active"]),
                tuple(item for item in receipts if item is not None),
                _operation(game["running_operation"]),
                game["heartbeat_sequence"],
            ),
            RegisteredHost(
                DeploymentIdentity(**data["host"]["deployment"]),
                _binding(data["host"]["binding"]),
                data["host"]["instance_id"],
            ),
            operation,
            Dispatch(data["dispatch"]),
        )
        if _encode(row) != json.dumps(raw, sort_keys=True, separators=(",", ":")):
            raise ValueError("unexpected record fields")
        return row
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("invalid dedicated START record") from error


class DynamoStartStore:
    def __init__(
        self,
        *,
        client: Any,
        table_name: str,
        expected: DeploymentIdentity,
        legacy: LegacyBoundaries,
    ) -> None:
        validate_sandbox(
            requested=expected,
            expected=expected,
            references=SandboxReferences((), (), ()),
            legacy=legacy,
        )
        if not table_name.startswith(expected.namespace + "-") or ":" in table_name:
            raise ValueError("explicit dedicated table name is required")
        if (
            client.meta.region_name != expected.region
            or client.meta.config.retries.get("total_max_attempts") != 1
        ):
            raise ValueError("store client must use expected region and a single attempt")
        self._client = client
        self._table = table_name
        self._expected = expected
        self._legacy = legacy

    def _validate(self, row: StartRecord) -> None:
        validate_sandbox(
            requested=row.host.deployment,
            expected=self._expected,
            references=SandboxReferences((row.host.instance_id,), (), ()),
            legacy=self._legacy,
        )
        if (
            row.game.binding != row.host.binding
            or row.operation.binding != row.host.binding
            or row.operation.kind is not OperationKind.START
            or row.host.binding.writer.backend is not Backend.DEDICATED
            or row.operation not in row.game.receipts
            or row.game.state
            is not {
                Dispatch.UNSENT: HostState.STOPPED,
                Dispatch.CLAIMED: HostState.STOPPED,
                Dispatch.ACCEPTED: HostState.STOPPED,
                Dispatch.UNCERTAIN: HostState.UNKNOWN,
                Dispatch.COMPLETE: HostState.RUNNING,
            }[row.dispatch]
            or (row.dispatch is not Dispatch.COMPLETE and row.game.active != row.operation)
            or (
                row.dispatch is Dispatch.COMPLETE
                and (row.game.active is not None or row.game.running_operation != row.operation)
            )
        ):
            raise ValueError("inconsistent dedicated START binding")
        _decode(_encode(row))

    def read(self, game_id: str) -> StartRecord | None:
        response = self._client.get_item(
            TableName=self._table, Key={"game_id": {"S": game_id}}, ConsistentRead=True
        )
        if "Item" not in response:
            return None
        item = response["Item"]
        row = _decode(item["record"]["S"])
        self._validate(row)
        if row.game.binding.game_id != game_id or item["game_id"] != {"S": game_id}:
            raise ValueError("stored Game key does not match")
        return row

    def _put(self, row: StartRecord, **condition: Any) -> bool:
        self._validate(row)
        try:
            self._client.put_item(
                TableName=self._table,
                Item={"game_id": {"S": row.game.binding.game_id}, "record": {"S": _encode(row)}},
                **condition,
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise StartStoreOutcomeUnknown("dedicated START write outcome is unknown") from None
        except BotoCoreError:
            raise StartStoreOutcomeUnknown("dedicated START write outcome is unknown") from None
        return True

    def put_if_absent(self, row: StartRecord) -> bool:
        if row.dispatch is not Dispatch.UNSENT or row.game.state is not HostState.STOPPED:
            raise ValueError("initial record must be an admitted stopped START")
        return self._put(
            row,
            ConditionExpression="attribute_not_exists(#key)",
            ExpressionAttributeNames={"#key": "game_id"},
        )

    def compare_and_set(self, before: StartRecord, after: StartRecord) -> bool:
        self._validate(before)
        allowed = []
        match before.dispatch:
            case Dispatch.UNSENT:
                allowed = [replace(before, dispatch=Dispatch.CLAIMED)]
            case Dispatch.CLAIMED:
                allowed = [
                    replace(before, dispatch=Dispatch.ACCEPTED),
                    replace(
                        before,
                        dispatch=Dispatch.UNCERTAIN,
                        game=before.game.record_uncertain(before.operation),
                    ),
                ]
            case Dispatch.ACCEPTED:
                allowed = [
                    replace(
                        before,
                        dispatch=Dispatch.COMPLETE,
                        game=before.game.finish(before.operation),
                    )
                ]
        if after not in allowed:
            raise ValueError("invalid dedicated START transition")
        return self._put(
            after,
            ConditionExpression="#record = :before",
            ExpressionAttributeNames={"#record": "record"},
            ExpressionAttributeValues={":before": {"S": _encode(before)}},
        )
