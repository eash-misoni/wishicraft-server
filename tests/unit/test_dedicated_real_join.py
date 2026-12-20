from dataclasses import replace

from infrastructure.dedicated.connection_evidence import ConnectionTarget, Endpoint
from infrastructure.dedicated.game import HostState, OperationKind
from infrastructure.dedicated.stopped_start import Dispatch, StartProgress, StoppedHostWorker
from tests.dedicated_real_join import (
    ExpectedWorld,
    FixedNameResolver,
    LocalJoin,
    LocalRealJoinPorts,
    LockedStore,
    assess,
)
from tests.local_world_join_evidence import ClientRead, ServerJoin
from tests.unit.test_dedicated_stopped_start import LEGACY, SANDBOX, record


def fixture(game: str = "A") -> tuple[ExpectedWorld, LocalJoin]:
    row = record(game)
    target = ConnectionTarget(
        "world-" + game, row.host, row.operation, Endpoint("127.0.0.1", 25565)
    )
    expected = ExpectedWorld(target, "run-" + game, "game-" + game, "world-" + game, "run-" + game)
    observed = LocalJoin(
        target,
        "a" * 64,
        "process-start",
        expected.game_marker,
        expected.run_marker,
        ClientRead(expected.run_id, "LocalPlayer", 42, 776, True, True, 102, expected.world_marker),
        ServerJoin(expected.run_id, "LocalPlayer", 42),
        20,
        30,
        12345,
        12345,
        25565,
    )
    return expected, observed


def test_actual_observation_requires_all_three_markers_and_this_session() -> None:
    expected, actual = fixture()
    assert assess(expected, actual, 10)["test_ready"] is True
    wrong = [
        replace(actual, game_marker="wrong"),
        replace(actual, server_source_port=9),
        replace(actual, run_marker="previous-run"),
        replace(actual, client=replace(actual.client, world_marker="other-world")),
        replace(actual, server=replace(actual.server, entity_id=9)),
        replace(actual, client=replace(actual.client, position_acknowledged=False)),
        replace(actual, client=replace(actual.client, game_login_received=False)),
    ]
    for observation in wrong:
        result = assess(expected, observation, 10)
        assert result["test_ready"] is False
        assert result["join_confirmed_ns"] is None
        assert result["elapsed_upper_bound_ms"] is None


def test_real_other_world_record_does_not_confirm_target_a() -> None:
    expected, _ = fixture("A")
    _, other = fixture("B")
    assert assess(expected, other, 10) == {
        "test_ready": False,
        "join_confirmed_ns": None,
        "elapsed_upper_bound_ms": None,
    }


def test_fixed_name_is_not_a_fixed_address_and_old_run_cannot_complete_successor() -> None:
    expected, old = fixture()
    name = "a.world.local.test"
    resolver = FixedNameResolver({name: expected.target})
    row = record("A")
    game = row.game.finish(row.operation)
    game, stop = game.begin(
        writer=row.game.binding.writer, kind=OperationKind.STOP, request_id="model-stop"
    )
    game, new_operation = game.finish(stop, confirmed_saved=True).begin(
        writer=row.game.binding.writer, kind=OperationKind.START, request_id="new-request"
    )
    successor = replace(
        expected.target,
        endpoint=Endpoint("127.0.0.2", 25566),
        operation=new_operation,
    )
    resolver.replace(name, successor)
    assert resolver.resolve(name) == successor
    assert resolver.resolve(name).endpoint != old.target.endpoint
    current = replace(
        expected, target=resolver.resolve(name), run_id="run-new", run_marker="run-new"
    )
    assert assess(current, old, 10)["test_ready"] is False
    assert assess(current, old, 10)["join_confirmed_ns"] is None

    current_row = replace(row, game=game, operation=new_operation, dispatch=Dispatch.ACCEPTED)
    store = LockedStore({"A": current_row})
    ports = LocalRealJoinPorts(
        {"A": current},
        lambda key: None,
        lambda key: True,
        lambda key: old,
        {"A": 10},
        "no-held-game",
        status_only=False,
    )
    ports.states["A"] = HostState.RUNNING
    worker = StoppedHostWorker(store, ports, SANDBOX, LEGACY)
    assert worker.advance(new_operation) == StartProgress.WAITING
    assert store.read("A") == current_row
    assert not ports.approved and not ports.requests
