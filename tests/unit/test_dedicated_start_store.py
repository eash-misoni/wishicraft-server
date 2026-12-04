from __future__ import annotations

import copy
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import boto3  # type: ignore[import-untyped]
import pytest
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import ClientError, ReadTimeoutError  # type: ignore[import-untyped]
from botocore.stub import Stubber  # type: ignore[import-untyped]

from infrastructure.dedicated.start_store import (
    DynamoStartStore,
    StartStoreOutcomeUnknown,
    _encode,
)
from infrastructure.dedicated.stopped_start import Dispatch, StartProgress, StoppedHostWorker
from tests.unit.test_dedicated_stopped_start import LEGACY, SANDBOX, Ports, record

TABLE = "wc2-sandbox-start-fixture"


class ConditionalTable:
    """Local conditional-item model; not evidence of a deployed DynamoDB table."""

    def __init__(self) -> None:
        self.items: dict[str, Any] = {}
        self.lock = threading.Lock()
        self.lose_ack = False
        self.meta = SimpleNamespace(
            region_name=SANDBOX.region,
            config=SimpleNamespace(retries={"total_max_attempts": 1}),
        )

    def get_item(self, **request: Any) -> dict[str, Any]:
        assert request["ConsistentRead"] is True
        with self.lock:
            item = self.items.get(request["Key"]["game_id"]["S"])
            return {"Item": copy.deepcopy(item)} if item else {}

    def put_item(self, **request: Any) -> dict[str, Any]:
        with self.lock:
            key = request["Item"]["game_id"]["S"]
            current = self.items.get(key)
            condition = request["ConditionExpression"]
            if condition == "attribute_not_exists(#key)":
                valid = current is None
            else:
                assert condition == "#record = :before"
                valid = (
                    current is not None
                    and current["record"] == request["ExpressionAttributeValues"][":before"]
                )
            if not valid:
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem")
            self.items[key] = copy.deepcopy(request["Item"])
            if self.lose_ack:
                self.lose_ack = False
                raise ReadTimeoutError(endpoint_url="http://local-fixture")
            return {}


def store_for(client: Any) -> DynamoStartStore:
    return DynamoStartStore(client=client, table_name=TABLE, expected=SANDBOX, legacy=LEGACY)


def test_parallel_claim_is_acquired_once() -> None:
    table = ConditionalTable()
    store = store_for(table)
    before = record()
    assert store.put_if_absent(before)
    assert not store.put_if_absent(before)
    after = replace(before, dispatch=Dispatch.CLAIMED)
    barrier = threading.Barrier(2)

    def claim() -> bool:
        barrier.wait()
        return store_for(table).compare_and_set(before, after)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(claim) for _ in range(2)]
        assert sorted(future.result() for future in futures) == [False, True]
    assert store.read("one") == after


@pytest.mark.parametrize(
    "field", ["game", "generation", "incarnation", "writer", "operation", "dispatch"]
)
def test_stale_complete_snapshot_cannot_overwrite(field: str) -> None:
    table = ConditionalTable()
    store = store_for(table)
    row = record()
    assert store.put_if_absent(row)
    binding = row.host.binding
    binding = replace(
        binding,
        game_id="other" if field == "game" else binding.game_id,
        generation=binding.generation + (field == "generation"),
        incarnation=binding.incarnation + (field == "incarnation"),
        writer=replace(binding.writer, revision=binding.writer.revision + (field == "writer")),
    )
    operation = replace(row.operation, binding=binding, revision=1 + (field == "operation"))
    stale = replace(
        row,
        host=replace(row.host, binding=binding),
        operation=operation,
        game=replace(row.game, binding=binding, active=operation, receipts=(operation,)),
        dispatch=Dispatch.CLAIMED if field == "dispatch" else Dispatch.UNSENT,
    )
    after = replace(stale, dispatch=Dispatch.ACCEPTED if field == "dispatch" else Dispatch.CLAIMED)
    assert not store.compare_and_set(stale, after)
    assert store.read("one") == row


def test_lost_claim_response_survives_adapter_restart_without_send() -> None:
    table = ConditionalTable()
    row = record()
    assert store_for(table).put_if_absent(row)
    table.lose_ack = True
    ports = Ports()
    with pytest.raises(StartStoreOutcomeUnknown):
        StoppedHostWorker(store_for(table), ports, SANDBOX, LEGACY).advance(row.operation)
    restarted = StoppedHostWorker(store_for(table), ports, SANDBOX, LEGACY)
    assert restarted.advance(row.operation) == StartProgress.UNCERTAIN
    assert store_for(table).read("one").dispatch == Dispatch.CLAIMED  # type: ignore[union-attr]
    assert ports.requests == []


def test_lost_ec2_result_and_success_round_trip() -> None:
    for uncertain in (False, True):
        table = ConditionalTable()
        row = record()
        store = store_for(table)
        assert store.put_if_absent(row)
        ports = Ports()
        if uncertain:
            from infrastructure.dedicated.stopped_start import StartOutcomeUnknown

            ports.error = StartOutcomeUnknown("synthetic acknowledgement loss")
        worker = StoppedHostWorker(store, ports, SANDBOX, LEGACY)
        assert worker.advance(row.operation) == (
            StartProgress.UNCERTAIN if uncertain else StartProgress.WAITING
        )
        ports.state, ports.ready = row.game.state.RUNNING, True
        restarted = StoppedHostWorker(store_for(table), ports, SANDBOX, LEGACY)
        assert restarted.advance(row.operation) == (
            StartProgress.UNCERTAIN if uncertain else StartProgress.READY
        )
        assert len(ports.requests) == 1


def test_actual_sdk_parameters_include_full_cas_and_consistent_read() -> None:
    client = boto3.client(
        "dynamodb",
        region_name=SANDBOX.region,
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
        config=Config(retries={"total_max_attempts": 1}),
    )
    row = record()
    after = replace(row, dispatch=Dispatch.CLAIMED)
    with Stubber(client) as stub:
        stub.add_response(
            "get_item",
            {},
            {"TableName": TABLE, "Key": {"game_id": {"S": "one"}}, "ConsistentRead": True},
        )
        stub.add_response(
            "put_item",
            {},
            {
                "TableName": TABLE,
                "Item": {"game_id": {"S": "one"}, "record": {"S": _encode(after)}},
                "ConditionExpression": "#record = :before",
                "ExpressionAttributeNames": {"#record": "record"},
                "ExpressionAttributeValues": {":before": {"S": _encode(row)}},
            },
        )
        store = store_for(client)
        assert store.read("one") is None
        assert store.compare_and_set(row, after)
        stub.assert_no_pending_responses()


def test_corrupt_or_unknown_schema_fails_closed() -> None:
    table = ConditionalTable()
    store = store_for(table)
    row = record()
    assert store.put_if_absent(row)
    table.items["one"]["record"]["S"] = '{"schema":99}'
    with pytest.raises(ValueError, match="record"):
        store.read("one")


def test_claim_cannot_be_reset_to_unsent() -> None:
    store = store_for(ConditionalTable())
    row = record()
    with pytest.raises(ValueError, match="transition"):
        store.compare_and_set(replace(row, dispatch=Dispatch.CLAIMED), row)
