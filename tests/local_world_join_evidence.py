"""Test-only join evidence gate; no production authentication or readiness wiring."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ServerJoin:
    run_id: str
    player_name: str
    entity_id: int


@dataclass(frozen=True)
class ClientRead:
    run_id: str
    player_name: str
    entity_id: int
    protocol: int
    game_login_received: bool
    position_acknowledged: bool
    block_query_transaction: int
    world_marker: str | None


def assess_local_join(
    *,
    expected_marker: str,
    current_run_id: str,
    expected_player: str,
    expected_transaction: int,
    accepted_ns: int,
    observation_received_ns: int,
    server: ServerJoin | None,
    client: ClientRead | None,
) -> dict[str, object]:
    """Inputs must come from the disposable server log and one actual client session.

    Host-controller monotonic timestamps avoid mixing server/client clock domains.
    A marker is a fixture identity aid, not an authentication or production protocol.
    """
    if (
        not expected_marker
        or not current_run_id
        or not expected_player
        or type(expected_transaction) is not int
        or expected_transaction < 0
    ):
        raise ValueError("expected identity must be fixed before startup")
    if (
        type(accepted_ns) is not int
        or type(observation_received_ns) is not int
        or accepted_ns < 0
        or observation_received_ns < accepted_ns
    ):
        raise ValueError("controller timestamps must be ordered")
    joined = (
        server is not None
        and client is not None
        and server.run_id == client.run_id == current_run_id
        and server.player_name == client.player_name == expected_player
        and type(server.entity_id) is int
        and type(client.entity_id) is int
        and server.entity_id == client.entity_id
        and client.protocol == 776
        and client.game_login_received is True
        and client.position_acknowledged is True
        and type(client.block_query_transaction) is int
        and client.block_query_transaction == expected_transaction
        and isinstance(client.world_marker, str)
        and bool(client.world_marker.strip())
    )
    marker_matches = joined and client is not None and client.world_marker == expected_marker
    return {
        "scope": "disposable-local-offline-account-only",
        "joined_session_correlated": joined,
        "observed_world_marker": client.world_marker if joined and client else None,
        "target_world_confirmed": marker_matches,
        "ready": marker_matches,
        "target_world_join_elapsed_ms": (
            (observation_received_ns - accepted_ns) / 1_000_000 if marker_matches else None
        ),
        "production_authentication_qualified": False,
        "production_readiness_changed": False,
    }
