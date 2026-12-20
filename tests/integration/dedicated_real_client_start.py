"""Actual isolated Vanilla joins through the proposed worker, test-ready only.

Requires Docker, fixed Vanilla jar and fixed MCProtocolLib client. No published
ports, production attester, DNS, AWS, Discord or legacy runtime mutation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml

from infrastructure.dedicated.connection_evidence import ConnectionTarget, Endpoint
from infrastructure.dedicated.game import HostState
from infrastructure.dedicated.stopped_start import Dispatch, StartProgress, StoppedHostWorker
from tests.dedicated_real_join import ExpectedWorld, LocalJoin, LocalRealJoinPorts, LockedStore
from tests.local_world_join_evidence import ClientRead, ServerJoin
from tests.minecraft_client_fixture import REPO, client_classpath, download
from tests.unit.test_dedicated_stopped_start import LEGACY, SANDBOX, record

sys.path.insert(0, str(REPO / "src"))
from wishicraft.config import load_configuration  # noqa: E402
from wishicraft.host_runtime import render_boot_time_artifacts  # noqa: E402

IMAGE = (
    "ghcr.io/itzg/minecraft-server:2026.11.1-java25@sha256:"
    "d730a1978d4a0e5ae5852784a29e4692864a051a47ba9ef8e43228c9bbafb3e2"
)
JAR_SHA256 = "cdacdfb25898de5e4b4b0e5ddcc2722f77067e46605709c2d886c000ebb63ec5"
JAR_URL = (
    "https://piston-data.mojang.com/v1/objects/823e2250d24b3ddac457a60c92a6a941943fcd6a/server.jar"
)
SEED = r"""
import hashlib,json,os,secrets,shutil,sys,uuid
from pathlib import Path
root=Path('/fixture')
for spec in json.load(sys.stdin):
 base=root/spec['key'];data=base/'data';runtime=base/'runtime'
 base.mkdir(mode=0o755);data.mkdir(mode=0o750);runtime.mkdir(mode=0o700)
 os.chown(data,993,993)
 files={
 'server.properties':'level-name=world\nonline-mode=false\nwhite-list=true\nenforce-whitelist=true\nserver-ip=127.0.0.1\nserver-port='+str(spec['port'])+'\nspawn-protection=0\nview-distance=2\nsimulation-distance=2\nlevel-type=minecraft:flat\ngamemode=creative\ndifficulty=peaceful\n',
 '.vanilla-manifest.json':json.dumps({'@type':'me.itzg.helpers.vanilla.VanillaManifest','timestamp':'2026-12-20T00:00:00Z','files':['minecraft_server.26.2.jar'],'minecraftVersion':'26.2','serverEntry':'minecraft_server.26.2.jar'})}
 binary=bytearray(hashlib.md5(('OfflinePlayer:'+spec['player']).encode()).digest())
 binary[6]=(binary[6]&15)|48;binary[8]=(binary[8]&63)|128
 profile={'name':spec['player'],'uuid':str(uuid.UUID(bytes=bytes(binary)))}
 files['whitelist.json']=json.dumps([profile]);files['ops.json']=json.dumps([{**profile,'level':4,'bypassesPlayerLimit':False}])
 for name,value in files.items():
  path=data/name;path.write_text(value);os.chown(path,993,993);path.chmod(0o640)
 jar=data/'minecraft_server.26.2.jar';shutil.copyfile('/server.jar',jar);os.chown(jar,993,993);jar.chmod(0o640)
 for name,mode in [('rcon-password',0o400),('rcon-cli.env',0o600),('rcon-cli.yaml',0o600)]:
  path=runtime/name;path.write_text(secrets.token_hex(32) if name=='rcon-password' else '')
  os.chown(path,993,993);path.chmod(mode)
"""
COLLECT = r"""
import json,sys
from pathlib import Path
root=Path('/fixture');key=sys.argv[1];text=sys.stdin.read()
native=root/key/'data/logs/latest.log'
text += '\nNATIVE_MINECRAFT_LOG\n'+(native.read_text() if native.exists() else '')
count=0
for path in root.glob('*/runtime/rcon-password'):
 secret=path.read_text().strip();count+=text.count(secret);text=text.replace(secret,'[REDACTED]')
print(json.dumps({'text':text,'redactions':count}))
"""


def command(
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    timeout: int = 240,
    input_text: str | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        args, env=env, input=input_text, text=True, capture_output=True, timeout=timeout
    )
    if check and result.returncode:
        raise RuntimeError(f"fixture command failed ({result.returncode}): {args[:5]}")
    return result


class Runtime:
    def __init__(self, suite: Suite, key: str, expected: ExpectedWorld, player: str) -> None:
        self.suite, self.key, self.expected, self.player = suite, key, expected, player
        self.cid: str | None = None
        self.status_count = 0
        cfg = load_configuration(REPO, "dev")
        rendered = render_boot_time_artifacts(
            cfg.project,
            cfg.stage,
            observed_uid=993,
            observed_gid=993,
            targeted=True,
            games=(cfg.project.initial_game_id, *suite.expected),
            publish_minecraft_port=False,
            enable_rcon=True,
            rcon_parameter_name=cfg.secrets.rcon_password_parameter_name("dev"),
        )
        self.artifacts = suite.root / (key + "-artifacts")
        rendered.write_new(self.artifacts)
        value = yaml.safe_load(rendered.compose_yaml)
        value["name"] = "wc-real-join-" + suite.token + "-" + key
        service = value["services"]["minecraft"]
        service["image"] = IMAGE
        service["network_mode"] = "none"
        service["environment"] = {
            "ONLINE_MODE": "false",
            "SERVER_IP": "127.0.0.1",
            "SERVER_PORT": str(expected.target.endpoint.port),
        }
        for mount in service["volumes"]:
            if mount["target"] == "/data":
                mount["source"] = str(suite.root / key / "data")
            elif mount["source"].startswith("/run/wishicraft/"):
                mount["source"] = str(suite.root / key / "runtime" / Path(mount["source"]).name)
        service["volumes"] += [
            {
                "type": "bind",
                "source": str(suite.root),
                "target": str(suite.root),
                "read_only": True,
            },
            *[
                {"type": "bind", "source": str(path), "target": str(path), "read_only": True}
                for path in suite.dependency_mounts
            ],
        ]
        text = yaml.safe_dump(value, sort_keys=True)
        (self.artifacts / "compose.yaml").write_text(text)
        suite.save(key + ".compose.yaml", text)

    def compose(self, *args: str) -> str:
        env = {
            **os.environ,
            "WISHICRAFT_RUN_ID": self.expected.run_id,
            "WISHICRAFT_GAME_ID": self.key,
            "GAME_DIRECTORY": str(self.suite.root / self.key / "data"),
        }
        return command(
            self.suite.docker + ["compose", "-f", str(self.artifacts / "compose.yaml"), *args],
            env=env,
        ).stdout

    def inspect(self) -> dict[str, Any]:
        assert self.cid is not None
        documents: list[dict[str, Any]] = json.loads(
            command(self.suite.docker + ["inspect", self.cid]).stdout
        )
        return documents[0]

    def rcon(self, *args: str) -> str:
        assert self.cid is not None
        return command(self.suite.docker + ["exec", self.cid, "rcon-cli", *args], timeout=30).stdout

    def logs(self, phase: str) -> str:
        assert self.cid is not None
        raw = command(self.suite.docker + ["logs", self.cid], check=False)
        safe = command(
            self.suite.docker
            + ["exec", "-i", self.suite.helper, "python3", "-c", COLLECT, self.key],
            input_text=raw.stdout + raw.stderr,
        )
        result = json.loads(safe.stdout)
        assert result["redactions"] == 0, "synthetic secret unexpectedly present in native logs"
        self.suite.save(self.key + "." + phase + ".server.log", result["text"])
        return str(result["text"])

    def start(self, phase: str = "worker") -> None:
        assert self.cid is None
        self.compose("up", "--detach", "--no-build", "--pull", "never")
        self.cid = self.compose("ps", "--all", "--quiet", "minecraft").strip()
        assert self.cid
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            state = self.inspect()["State"]
            if not state["Running"]:
                self.logs(phase)
                raise RuntimeError("standard entrypoint exited")
            reply = command(
                self.suite.docker + ["exec", self.cid, "rcon-cli", "list"], timeout=10, check=False
            )
            if reply.returncode == 0:
                break
            time.sleep(0.25)
        else:
            raise TimeoutError("bounded RCON startup")
        actual = self.inspect()
        assert actual["Config"]["Entrypoint"] == ["/image/scripts/start"]
        assert actual["Config"].get("Cmd") in (None, [])
        assert (
            actual["HostConfig"]["NetworkMode"] == "none"
            and not actual["HostConfig"]["PortBindings"]
        )
        assert actual["Config"]["Labels"]["com.wishicraft.run-id"] == self.expected.run_id
        if phase == "worker":
            runtime = command(
                self.suite.docker
                + [
                    "exec",
                    "--user",
                    "993:993",
                    self.cid,
                    "sh",
                    "-c",
                    r"""for p in /proc/[0-9]*; do
 e=$(readlink "$p/exe" 2>/dev/null || true)
 [ "$e" = /opt/java/openjdk/bin/java ] || continue
 echo PID=${p##*/}
 tr '\000' ' ' < "$p/cmdline"; echo
 sha256sum "$p/exe"
 "$p/exe" -version 2>&1
done""",
                ]
            ).stdout
            assert (
                'openjdk version "25.0.5.1"' in runtime
                and "/data/minecraft_server.26.2.jar" in runtime
            )
            self.suite.save(self.key + ".runtime.txt", runtime)
            self.suite.save(
                self.key + ".container.json",
                json.dumps(
                    {
                        "id": self.cid,
                        "image": actual["Image"],
                        "state": actual["State"],
                        "mounts": actual["Mounts"],
                        "labels": actual["Config"]["Labels"],
                        "network": actual["HostConfig"]["NetworkMode"],
                        "ports": actual["HostConfig"]["PortBindings"],
                    },
                    indent=2,
                ),
            )

    def prepare(self) -> None:
        self.start("prepare")
        try:
            self.rcon("forceload", "add", "0", "0")
            for x, marker in (
                (0, self.expected.game_marker),
                (2, self.expected.world_marker),
                (4, self.expected.run_marker),
            ):
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    self.rcon(
                        "setblock",
                        str(x),
                        "64",
                        "0",
                        f"minecraft:chest{{CustomName:'{marker}'}}",
                        "replace",
                    )
                    read = self.rcon("data", "get", "block", str(x), "64", "0")
                    if json.loads(marker) in read:
                        break
                    time.sleep(0.25)
                else:
                    raise TimeoutError("marker setup not confirmed")
            self.suite.save(
                self.key + ".precreated.json", json.dumps(asdict(self.expected), indent=2)
            )
        finally:
            self.stop("prepare")

    def status(self) -> bool:
        assert self.cid is not None
        self.status_count += 1
        reply = command(
            self.suite.docker
            + [
                "exec",
                self.cid,
                "mc-monitor",
                "status",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.expected.target.endpoint.port),
            ],
            timeout=10,
            check=False,
        )
        self.suite.save(self.key + f".status-{self.status_count}.txt", reply.stdout + reply.stderr)
        return reply.returncode == 0

    def join(self, accepted_ns: int) -> LocalJoin:
        actual = self.inspect()
        invoked = time.monotonic_ns()
        result = command(
            self.suite.docker
            + [
                "exec",
                self.cid or "",
                "java",
                "-cp",
                self.suite.cp,
                "QualificationClient",
                self.player,
                "false",
                str(self.expected.target.endpoint.port),
                "identity",
            ],
            timeout=90,
            check=False,
        )
        self.suite.save(self.key + ".client.log", result.stdout + "\nSTDERR\n" + result.stderr)
        assert result.returncode == 0
        events = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
        assert any(e["event"] == "complete" for e in events)
        entity = next(e["value"] for e in events if e["event"] == "game_login")
        connection = next(e["value"] for e in events if e["event"] == "connection")
        reads = {
            e["event"]: e["value"]["CustomName"] for e in events if e["event"].startswith("nbt_")
        }
        native = self.logs("joined")
        pattern = (
            re.escape(self.player) + r"\[/127\.0\.0\.1:(\d+)\] logged in with entity id (\d+)\b"
        )
        match = re.search(pattern, native)
        assert match is not None
        assert self.player + " joined the game" in native
        run_id = actual["Config"]["Labels"]["com.wishicraft.run-id"]
        observation = LocalJoin(
            self.expected.target,
            actual["Id"],
            actual["State"]["StartedAt"],
            reads["nbt_101"],
            reads["nbt_103"],
            ClientRead(
                run_id,
                self.player,
                entity,
                776,
                True,
                any(e["event"] == "position_ack" for e in events),
                102,
                reads["nbt_102"],
            ),
            ServerJoin(run_id, self.player, int(match.group(2))),
            invoked,
            time.monotonic_ns(),
            connection["local_port"],
            int(match.group(1)),
            connection["remote_port"],
        )
        assert accepted_ns <= invoked
        self.suite.save(self.key + ".observation.json", json.dumps(asdict(observation), indent=2))
        return observation

    def stop(self, phase: str) -> None:
        if self.cid is None:
            return
        actual = self.inspect()
        if actual["State"]["Running"]:
            reply = self.rcon("save-all", "flush")
            assert "Saved the game" in reply
            self.compose("stop", "--timeout", "150")
        actual = self.inspect()
        native = self.logs(phase + ".stopped")
        state = actual["State"]
        assert state["ExitCode"] == 0 and not state["OOMKilled"] and not state["Running"]
        assert "All dimensions are saved" in native.rpartition("Stopping server")[2]
        self.suite.save(self.key + "." + phase + ".stopped.json", json.dumps(state, indent=2))
        self.compose("rm", "--force")
        self.cid = None


class Suite:
    def __init__(
        self, root: Path, cp: str, jar: Path, expected: dict[str, ExpectedWorld], mounts: list[Path]
    ) -> None:
        self.root, self.cp, self.expected, self.dependency_mounts = root, cp, expected, mounts
        self.token = uuid.uuid4().hex[:12]
        self.helper = "wc-real-join-tools-" + self.token
        self.docker = ["docker", "--host=unix:///var/run/docker.sock"]
        self.runtimes = {
            key: Runtime(self, key, value, "Worker" + str(index))
            for index, (key, value) in enumerate(expected.items())
        }
        self.jar = jar
        self.helper_started = False

    def save(self, name: str, value: str) -> None:
        (self.root / "evidence" / name).write_text(value)

    def setup(self) -> None:
        command(
            self.docker
            + [
                "run",
                "--detach",
                "--name",
                self.helper,
                "--network",
                "none",
                "--user",
                "0",
                "--mount",
                f"type=bind,src={self.root},dst=/fixture",
                "--mount",
                f"type=bind,src={self.jar},dst=/server.jar,readonly",
                "--entrypoint",
                "sh",
                IMAGE,
                "-c",
                "exec sleep 3600",
            ]
        )
        self.helper_started = True
        tool_path = command(
            self.docker
            + [
                "exec",
                self.helper,
                "sh",
                "-c",
                "command -v mc-monitor",
            ]
        ).stdout
        tool_help = command(
            self.docker
            + [
                "exec",
                self.helper,
                "mc-monitor",
                "status",
                "--help",
            ],
            check=False,
        )
        self.save("status-tool-help.txt", tool_path + tool_help.stdout + tool_help.stderr)
        preflight = command(
            self.docker
            + [
                "exec",
                self.helper,
                "mc-monitor",
                "status",
                "--host",
                "127.0.0.1",
                "--port",
                "25565",
            ],
            timeout=10,
            check=False,
        )
        self.save("status-tool-preflight.txt", preflight.stdout + preflight.stderr)
        assert preflight.returncode == 1, (
            "empty namespace must report unavailable, not parse failure"
        )
        specs = [
            {"key": key, "player": runtime.player, "port": runtime.expected.target.endpoint.port}
            for key, runtime in self.runtimes.items()
        ]
        command(
            self.docker + ["exec", "-i", self.helper, "python3", "-c", SEED],
            input_text=json.dumps(specs),
        )
        for runtime in self.runtimes.values():
            runtime.prepare()

    def close(self) -> None:
        errors = []
        try:
            for runtime in self.runtimes.values():
                try:
                    runtime.stop("cleanup")
                except (AssertionError, RuntimeError, TimeoutError) as error:
                    errors.append(type(error).__name__)
                    if runtime.cid is not None:
                        # Disposal after a failed fixture is distinct from a qualified stop.
                        runtime.compose("stop", "--timeout", "150")
                        if not runtime.inspect()["State"]["Running"]:
                            runtime.logs("failed-cleanup")
                            runtime.compose("rm", "--force")
                            runtime.cid = None
        finally:
            if self.helper_started:
                command(
                    self.docker
                    + [
                        "exec",
                        self.helper,
                        "python3",
                        "-c",
                        "from pathlib import Path; "
                        "[p.unlink() for p in Path('/fixture').glob('*/runtime/*')]",
                    ]
                )
                command(self.docker + ["stop", "--timeout", "10", self.helper])
                command(self.docker + ["rm", self.helper])
        for runtime in self.runtimes.values():
            assert not runtime.compose("ps", "--all", "--quiet")
        self.save(
            "cleanup.json",
            json.dumps(
                {
                    "test_containers_remaining": False,
                    "published_ports": False,
                    "qualified_stop_errors": errors,
                }
            ),
        )
        assert not errors, "fixture cleanup encountered an unqualified stop"


def run(
    root: Path, dependency_cp: Path | None, dependency_root: Path | None, jar: Path | None
) -> dict[str, Any]:
    root.mkdir(mode=0o755, exist_ok=False)
    (root / "evidence").mkdir(mode=0o755)
    if dependency_cp is None:
        cp = client_classpath(root, root / "evidence")
        mounts = []
    else:
        assert dependency_root is not None
        source = dependency_root / "MCProtocolLib"
        assert (
            command(["git", "-C", str(source), "rev-parse", "HEAD"]).stdout.strip()
            == "029f4376f432a5977597fda7d71bc6a9589a130b"
        )
        classes = root / "client-classes"
        classes.mkdir()
        dependencies = dependency_cp.read_text().strip()
        compiler = dependency_root / "jdk-21.0.13.1+2/bin/javac"
        command(
            [
                str(compiler),
                "-cp",
                dependencies,
                "-d",
                str(classes),
                str(REPO / "tests/integration/fixtures/QualificationClient.java"),
            ]
        )
        cp = str(classes) + os.pathsep + dependencies
        mounts = [dependency_root]
    if jar is None:
        jar = root / "server.jar"
        download(JAR_URL, jar, JAR_SHA256)
    assert (
        hashlib.sha256(jar.read_bytes()).hexdigest() == JAR_SHA256
        and jar.stat().st_size == 60894273
    )
    docker = ["docker", "--host=unix:///var/run/docker.sock"]
    if command(docker + ["image", "inspect", IMAGE], check=False).returncode:
        command(docker + ["pull", "--platform", "linux/amd64", IMAGE])
    records = {key: record(key) for key in ("game-local-a", "game-local-b")}
    expected = {}
    for index, (key, row) in enumerate(records.items()):
        world = "world-" + uuid.uuid4().hex
        run_id = "run-" + uuid.uuid4().hex
        target = ConnectionTarget(
            world, row.host, row.operation, Endpoint("127.0.0.1", 25565 + index)
        )
        expected[key] = ExpectedWorld(
            target,
            run_id,
            json.dumps(key + "|generation5|host7|writer3"),
            json.dumps(world),
            json.dumps(run_id + "|request-1|revision1"),
        )
    suite = Suite(root, cp, jar, expected, mounts)
    accepted: dict[str, int] = {}
    store = LockedStore({})
    ports = LocalRealJoinPorts(
        expected,
        lambda key: suite.runtimes[key].start(),
        lambda key: suite.runtimes[key].status(),
        lambda key: suite.runtimes[key].join(accepted[key]),
        accepted,
        "game-local-a",
    )
    worker = StoppedHostWorker(store, ports, SANDBOX, LEGACY)
    a, b = records
    report: dict[str, Any] = {}
    try:
        suite.setup()
        with ThreadPoolExecutor(max_workers=2) as pool:
            try:

                def submit(key: str) -> StartProgress:
                    with store.lock:
                        accepted[key] = time.monotonic_ns()
                        store.rows[key] = records[key]
                    return worker.advance(records[key].operation)

                futures = {key: pool.submit(submit, key) for key in records}
                assert all(f.result(timeout=300) == StartProgress.WAITING for f in futures.values())
                assert set(ports.requests) == set(records) and len(ports.requests) == 2
                for key in records:
                    assert worker.advance(records[key].operation) == StartProgress.WAITING
                    assert store.read(key).dispatch == Dispatch.ACCEPTED  # type: ignore[union-attr]
                status_only_pending = not ports.approved
                assert status_only_pending
                ports.status_only = False
                held = pool.submit(worker.advance, records[a].operation)
                assert ports.entered.wait(timeout=30)
                later = pool.submit(worker.advance, records[b].operation)
                assert later.result(timeout=90) == StartProgress.READY
                pending = store.read(a)
                assert pending is not None
                assert (
                    not held.done()
                    and pending.dispatch == Dispatch.ACCEPTED
                    and pending.game.active == records[a].operation
                )
                assert a not in ports.approved
                assert pending.game.state is HostState.STOPPED
                assert pending.game.running_operation is None
                checkpoint = {
                    "a_pending": True,
                    "a_join_confirmed_ns": None,
                    "a_test_ready": False,
                    "b_test_ready": True,
                    "at_ns": time.monotonic_ns(),
                }
                suite.save("b-complete-a-held.json", json.dumps(checkpoint, indent=2))
                ports.injected[a] = ports.observed[b]
                try:
                    assert worker.advance(records[a].operation) == StartProgress.WAITING
                    assert a not in ports.approved and store.read(a) == pending
                    negative = {
                        "test_ready": False,
                        "a_join_confirmed_ns": None,
                        "source_game": b,
                        "target_game": a,
                    }
                    suite.save("wrong-b-observation-for-a.json", json.dumps(negative, indent=2))
                finally:
                    ports.injected.pop(a, None)
                ports.release.set()
                assert held.result(timeout=90) == StartProgress.READY
                assert all(
                    worker.advance(row.operation) == StartProgress.READY for row in records.values()
                )
                assert all(ports.requests.count(key) == 1 for key in records)
                report = {
                    "scope": "test-only-worker-model-with-real-local-joins",
                    "raw_real_minecraft_join_observed": True,
                    "fixture_claim_assurance": "synthetic-login",
                    "production_application_readiness": False,
                    "production_attester_qualified": False,
                    "verified_claim_real_player_join": False,
                    "real_aws_connected": False,
                    "status_only_pending": status_only_pending,
                    "b_complete_a_held": checkpoint,
                    "wrong_observation_rejected": negative,
                    "execution_requests": {key: ports.requests.count(key) for key in records},
                    "measurement": {
                        key: {
                            "local_start_accepted_ns": accepted[key],
                            **ports.approved[key],
                            "client_invoked_ns": ports.observed[key].invoked_ns,
                            "local_observation_received_ns": ports.observed[key].received_ns,
                        }
                        for key in records
                    },
                    "clock": (
                        "controller monotonic_ns; join lies within invocation/receipt interval; "
                        "not AWS timing"
                    ),
                    "two_worlds_is_capacity_limit": False,
                }
                suite.save("qualification.json", json.dumps(report, indent=2))
            finally:
                ports.release.set()
    finally:
        suite.close()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dependency-classpath", type=Path)
    parser.add_argument("--dependency-root", type=Path)
    parser.add_argument("--server-jar", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            run(args.output, args.dependency_classpath, args.dependency_root, args.server_jar),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
