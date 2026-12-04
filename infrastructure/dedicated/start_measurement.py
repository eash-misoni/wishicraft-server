"""Measurement schema rehearsal only; synthetic milestones never become real timings."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from infrastructure.dedicated.connection_evidence import ConnectionTarget


class Milestone(StrEnum):
    ACCEPTED = "start-request-accepted"
    EC2_RUNNING = "ec2-running"
    JAVA_STATUS = "minecraft-java-status"
    CONNECTION = "connection-confirmed"
    PLAYER_JOIN = "player-joined-world"


@dataclass
class SyntheticStartTimeline:
    target: ConnectionTarget
    accepted_ms: int
    _events: list[tuple[Milestone, int]] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        if type(self.accepted_ms) is not int or self.accepted_ms < 0:
            raise ValueError("nonnegative fixture reception timestamp required")
        self._events.append((Milestone.ACCEPTED, self.accepted_ms))

    def record(self, target: ConnectionTarget, milestone: Milestone, *, at_ms: int) -> None:
        order = list(Milestone)
        if (
            target != self.target
            or type(at_ms) is not int
            or at_ms < self._events[-1][1]
            or len(self._events) >= len(order)
            or milestone is not order[len(self._events)]
        ):
            raise ValueError("milestone must match current world/run and advance in order")
        self._events.append((milestone, at_ms))

    def report(self) -> dict[str, object]:
        end = next((at for kind, at in self._events if kind is Milestone.PLAYER_JOIN), None)
        duration = end - self.accepted_ms if end is not None else None
        outcome = "incomplete"
        if duration is not None:
            outcome = (
                "within-2-minute-target"
                if duration <= 120_000
                else "within-5-minute-ceiling"
                if duration <= 300_000
                else "over-5-minute-ceiling"
            )
        return {
            "measurement_kind": "synthetic-rehearsal",
            "game_id": self.target.host.binding.game_id,
            "world_id": self.target.world_id,
            "world_generation": self.target.host.binding.generation,
            "start_request_id": self.target.operation.request_id,
            "start_operation_revision": self.target.operation.revision,
            "start_event": Milestone.ACCEPTED.value,
            "end_event": Milestone.PLAYER_JOIN.value,
            "events": [
                {"event": kind.value, "elapsed_ms": at - self.accepted_ms}
                for kind, at in self._events
            ],
            "synthetic_start_to_join_ms": duration,
            "actual_start_to_player_join_ms": None,
            "actual_player_join_observed": False,
            "normal_target_ms": 120_000,
            "normal_ceiling_ms": 300_000,
            "synthetic_outcome": outcome,
            "two_worlds_is_capacity_limit": False,
        }
