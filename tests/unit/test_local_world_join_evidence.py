from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from tests.local_world_join_evidence import ClientRead, ServerJoin, assess_local_join


def receipts() -> tuple[ServerJoin, ClientRead]:
    return (
        ServerJoin("process-2", "FixtureReader", 3),
        ClientRead("process-2", "FixtureReader", 3, 776, True, True, 17, "world-A-saved"),
    )


def check(server: ServerJoin | None, client: ClientRead | None) -> dict[str, object]:
    return assess_local_join(
        expected_marker="world-A-saved",
        current_run_id="process-2",
        expected_player="FixtureReader",
        expected_transaction=17,
        accepted_ns=1000,
        observation_received_ns=2_001_000,
        server=server,
        client=client,
    )


def test_matching_current_session_and_world_can_record_fixture_join_time() -> None:
    result = check(*receipts())
    assert result["joined_session_correlated"] is True
    assert result["ready"] is True
    assert result["target_world_join_elapsed_ms"] == 2.0
    assert result["production_authentication_qualified"] is False


def test_actual_other_marker_is_a_join_but_never_target_readiness_or_target_time() -> None:
    server, client = receipts()
    result = check(server, replace(client, world_marker="world-B-precreated"))
    assert result["joined_session_correlated"] is True
    assert result["observed_world_marker"] == "world-B-precreated"
    assert result["ready"] is False
    assert result["target_world_join_elapsed_ms"] is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("run_id", "previous-process"),
        ("player_name", "OtherPlayer"),
        ("entity_id", 99),
        ("protocol", 775),
        ("game_login_received", False),
        ("position_acknowledged", False),
        ("block_query_transaction", 18),
        ("world_marker", None),
        ("world_marker", ""),
    ],
)
def test_partial_stale_or_other_session_does_not_complete(field: str, value: Any) -> None:
    server, client = receipts()
    result = check(server, replace(client, **{field: value}))
    assert result["ready"] is False
    assert result["target_world_join_elapsed_ms"] is None


def test_missing_server_or_client_record_is_not_a_success() -> None:
    server, client = receipts()
    for result in (check(None, client), check(server, None), check(None, None)):
        assert result["ready"] is False
        assert result["target_world_join_elapsed_ms"] is None
