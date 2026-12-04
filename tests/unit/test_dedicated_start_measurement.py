from __future__ import annotations

from dataclasses import replace

import pytest

from infrastructure.dedicated.start_measurement import Milestone, SyntheticStartTimeline
from tests.unit.test_dedicated_connection_evidence import target


@pytest.mark.parametrize(
    "duration,expected",
    [
        (120_000, "within-2-minute-target"),
        (120_001, "within-5-minute-ceiling"),
        (300_000, "within-5-minute-ceiling"),
        (300_001, "over-5-minute-ceiling"),
    ],
)
def test_end_is_join_after_acceptance_with_explicit_synthetic_labels(
    duration: int, expected: str
) -> None:
    subject = target()
    timeline = SyntheticStartTimeline(subject, 1000)
    timeline.record(subject, Milestone.EC2_RUNNING, at_ms=2000)
    timeline.record(subject, Milestone.JAVA_STATUS, at_ms=3000)
    timeline.record(subject, Milestone.CONNECTION, at_ms=4000)
    timeline.record(subject, Milestone.PLAYER_JOIN, at_ms=1000 + duration)
    report = timeline.report()
    assert report["synthetic_start_to_join_ms"] == duration
    assert report["synthetic_outcome"] == expected
    assert report["actual_start_to_player_join_ms"] is None
    assert report["actual_player_join_observed"] is False


def test_status_and_connection_are_not_join_measurements() -> None:
    subject = target()
    timeline = SyntheticStartTimeline(subject, 0)
    for milestone, time in [
        (Milestone.EC2_RUNNING, 1000),
        (Milestone.JAVA_STATUS, 2000),
        (Milestone.CONNECTION, 3000),
    ]:
        timeline.record(subject, milestone, at_ms=time)
        assert timeline.report()["synthetic_start_to_join_ms"] is None


def test_wrong_world_or_old_start_cannot_mix_timing_records() -> None:
    subject = target()
    timeline = SyntheticStartTimeline(subject, 100)
    for other in [
        replace(subject, world_id="different"),
        replace(subject, operation=replace(subject.operation, request_id="old")),
    ]:
        with pytest.raises(ValueError, match="current world/run"):
            timeline.record(other, Milestone.EC2_RUNNING, at_ms=200)
    with pytest.raises(ValueError):
        timeline.record(subject, Milestone.EC2_RUNNING, at_ms=99)
    with pytest.raises(ValueError):
        timeline.record(subject, Milestone.PLAYER_JOIN, at_ms=200)
