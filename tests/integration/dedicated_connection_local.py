"""Reproducible synthetic worker qualification; loopback only, no real login or AWS."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from infrastructure.dedicated.connection_evidence import ConnectionTarget, Endpoint
from infrastructure.dedicated.game import HostState
from infrastructure.dedicated.start_measurement import Milestone, SyntheticStartTimeline
from infrastructure.dedicated.stopped_start import StartProgress, StoppedHostWorker
from tests.dedicated_connection_fixture import SyntheticConnectionPorts, local_java_status
from tests.unit.test_dedicated_connection_evidence import LocalAuthority
from tests.unit.test_dedicated_stopped_start import LEGACY, SANDBOX, Store, record


def run() -> dict[str, object]:
    with local_java_status() as first, local_java_status() as second:
        protocols = {"A": first[0], "B": second[0]}
        rows = {name: record(name) for name in protocols}
        targets = {
            key: ConnectionTarget(
                "world-" + key,
                row.host,
                row.operation,
                Endpoint(protocols[key].address, protocols[key].port),
            )
            for key, row in rows.items()
        }
        ports = SyntheticConnectionPorts(
            targets=targets,
            authorities={k: LocalAuthority(v) for k, v in targets.items()},
            protocols=protocols,
            connection_records={"A": lambda: first[1][-1], "B": lambda: second[1][-1]},
        )
        store = Store(rows.copy())
        worker = StoppedHostWorker(store, ports, SANDBOX, LEGACY)
        with ThreadPoolExecutor(max_workers=2) as pool:
            submitted = list(pool.map(lambda row: worker.advance(row.operation), rows.values()))
        assert submitted == [StartProgress.WAITING, StartProgress.WAITING]
        assert not ports.trace
        ports.state = HostState.RUNNING
        with ThreadPoolExecutor(max_workers=2) as pool:
            completed = list(pool.map(lambda row: worker.advance(row.operation), rows.values()))
        assert completed == [StartProgress.READY, StartProgress.READY]
        assert len(ports.requests) == 2
        measurements = {}
        for key, target in targets.items():
            timeline = SyntheticStartTimeline(target, accepted_ms=0)
            timeline.record(target, Milestone.EC2_RUNNING, at_ms=10_000)
            timeline.record(target, Milestone.JAVA_STATUS, at_ms=20_000)
            timeline.record(target, Milestone.CONNECTION, at_ms=21_000)
            timeline.record(target, Milestone.PLAYER_JOIN, at_ms=90_000 if key == "A" else 240_000)
            measurements[key] = timeline.report()
        return {
            "qualification": "local-synthetic-only",
            "real_aws_connected": False,
            "real_minecraft_login_verified": False,
            "real_player_join_observed": False,
            "worlds": {key: store.rows[key].game.state.value for key in sorted(rows)},
            "trace_by_world": {
                key: [event for event in ports.trace if event.startswith(key + ":")]
                for key in sorted(rows)
            },
            "two_worlds_is_capacity_limit": False,
            "measurement_rehearsal": measurements,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "qualification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
