"""Candidate-only Vanilla qualification on a fresh root Linux CI host.

No production pins are changed. AWS, IMDS, systemd and the AL2023/XFS preflight
are stand-ins; the renderer, secret helper, host START/STOP predicates, Compose,
image entrypoint, authenticated RCON and TCP game client are real.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
from wishicraft.artifacts import game_package  # noqa: E402
from wishicraft.artifacts import targeted_runtime as host  # noqa: E402
from wishicraft.config import load_configuration  # noqa: E402
from wishicraft.host_runtime import render_boot_time_artifacts  # noqa: E402

IMAGE = (
    "ghcr.io/itzg/minecraft-server:2026.11.1-java25@sha256:"
    "d730a1978d4a0e5ae5852784a29e4692864a051a47ba9ef8e43228c9bbafb3e2"
)
CLIENT_COMMIT = "029f4376f432a5977597fda7d71bc6a9589a130b"
JDK_SHA256 = "bb8a93f9ae6e7a693b2b721e85dbeff26ae1a77447985a8d7afcdd9c7cf6222e"
JDK_URL = (
    "https://github.com/adoptium/temurin21-binaries/releases/download/"
    "jdk-21.0.13.1%2B2/OpenJDK21U-jdk_x64_linux_hotspot_21.0.13.1_2.tar.gz"
)


def run(args: list[str], *, env: dict[str, str] | None = None, timeout: int = 300) -> str:
    result = subprocess.run(args, env=env, text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        # No credential values are ever command arguments in this fixture.
        raise RuntimeError(f"command failed ({result.returncode}): {args[:4]}")
    return result.stdout


def download(url: str, output: Path, expected: str) -> None:
    with urllib.request.urlopen(url, timeout=90) as response, output.open("xb") as stream:
        shutil.copyfileobj(response, stream)
    assert hashlib.sha256(output.read_bytes()).hexdigest() == expected


def client_classpath(root: Path, evidence: Path) -> str:
    archive = root / "jdk.tar.gz"
    download(JDK_URL, archive, JDK_SHA256)
    with tarfile.open(archive) as tar:
        tar.extractall(root / "jdk", filter="data")
    java_home = next((root / "jdk").iterdir())
    source = root / "client-source"
    run(["git", "init", "--quiet", str(source)])
    run(
        [
            "git",
            "-C",
            str(source),
            "remote",
            "add",
            "origin",
            "https://github.com/GeyserMC/MCProtocolLib.git",
        ]
    )
    run(["git", "-C", str(source), "fetch", "--depth", "1", "origin", CLIENT_COMMIT])
    run(["git", "-C", str(source), "checkout", "--detach", "FETCH_HEAD"])
    assert run(["git", "-C", str(source), "rev-parse", "HEAD"]).strip() == CLIENT_COMMIT
    classpath_file = root / "client-classpath.txt"
    init = root / "classpath.gradle"
    init.write_text(
        "gradle.projectsEvaluated {\n"
        " def p = gradle.rootProject.findProject(':protocol')\n"
        " if (p != null) p.tasks.register('qualificationClasspath') { doLast {\n"
        f" new File('{classpath_file}').text = p.sourceSets.main.runtimeClasspath.asPath\n"
        " } }\n}\n"
    )
    env = {**os.environ, "JAVA_HOME": str(java_home), "GRADLE_USER_HOME": str(root / "gradle")}
    build = subprocess.run(
        [
            str(source / "gradlew"),
            "-I",
            str(init),
            ":protocol:classes",
            ":text-serializer-nbt:jar",
            ":protocol:qualificationClasspath",
            "--no-daemon",
        ],
        cwd=source,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    (evidence / "client-build.log").write_text(build.stdout + build.stderr)
    assert build.returncode == 0, "fixed client library build failed"
    classes = root / "client-classes"
    classes.mkdir()
    java = REPO / "tests/integration/fixtures/QualificationClient.java"
    cp = classpath_file.read_text().strip()
    assert all(Path(part).exists() for part in cp.split(os.pathsep))
    run([str(java_home / "bin/javac"), "-cp", cp, "-d", str(classes), str(java)])
    return str(classes) + os.pathsep + cp


def main() -> None:
    if os.environ.get("CI") != "true" or sys.platform != "linux" or os.geteuid() != 0:
        raise RuntimeError("fresh disposable root Linux CI only")
    output = Path(os.environ["WISHICRAFT_QUALIFICATION_OUTPUT"])
    output.mkdir(mode=0o755)
    root = Path(tempfile.mkdtemp(prefix="wishicraft-candidate-vanilla-"))
    secrets: list[str] = []
    events: list[dict[str, Any]] = []

    def save(name: str, text: str) -> None:
        for secret in secrets:
            assert secret not in text, "unexpected synthetic credential in evidence"
        (output / name).write_text(text)

    def event(name: str, **fields: Any) -> None:
        events.append({"event": name, **fields})
        save("events.json", json.dumps(events, indent=2) + "\n")
        print(name, flush=True)

    cfg = load_configuration(REPO, "dev")
    games = tuple(json.loads((REPO / "config/two-game-dev.json").read_text()))
    game_id = games[0]
    package = next(p for p in game_package.load() if p["package_id"] == "vanilla")
    for path in (
        host.ROOT,
        host.CONFIG.parent,
        host.ARTIFACTS,
        host.RUN_ENV.parent,
        game_package.GAMES,
    ):
        assert not path.exists(), f"refuse preexisting fixed-path fixture: {path}"
    assert not run(["docker", "ps", "--all", "--quiet"]), "fresh Docker runner required"
    docker_config = root / "docker-config"
    plugins = docker_config / "cli-plugins"
    plugins.mkdir(parents=True, mode=0o700)
    compose_binary = plugins / "docker-compose"
    download(
        str(cfg.stage.host_runtime_value("compose.url")),
        compose_binary,
        str(cfg.stage.host_runtime_value("compose.sha256")),
    )
    compose_binary.chmod(0o755)
    os.environ["DOCKER_CONFIG"] = str(docker_config)
    compose_version = run(["docker", "compose", "version"])
    assert str(cfg.stage.host_runtime_value("compose.version")) in compose_version
    save("compose-version.txt", compose_version)
    cp = client_classpath(root, output)
    event("FIXED_CLIENT_BUILT", source_commit=CLIENT_COMMIT, protocol=776)
    run(["docker", "pull", "--platform", "linux/amd64", IMAGE])
    rendered = render_boot_time_artifacts(
        cfg.project,
        cfg.stage,
        observed_uid=993,
        observed_gid=993,
        targeted=True,
        games=games,
        packages=[package],
        publish_minecraft_port=False,
        enable_rcon=True,
        rcon_parameter_name=cfg.secrets.rcon_password_parameter_name("dev"),
    )
    host.CONFIG.parent.mkdir(mode=0o700)
    rendered.write_new(host.ARTIFACTS)
    compose = yaml.safe_load(rendered.compose_yaml)
    service = compose["services"]["minecraft"]
    service["image"] = IMAGE
    service["network_mode"] = "none"
    service["environment"].update(ONLINE_MODE="false", SERVER_IP="127.0.0.1")
    service["volumes"].append(
        {"type": "bind", "source": str(root), "target": str(root), "read_only": True}
    )
    text = yaml.safe_dump(compose, sort_keys=True)
    (host.ARTIFACTS / "compose.yaml").write_text(text)
    manifest = json.loads(rendered.manifest_json)
    manifest.update(image=IMAGE, compose_sha256=hashlib.sha256(text.encode()).hexdigest())
    raw = game_package.canonical(manifest)
    (host.ARTIFACTS / "manifest.json").write_text(raw)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    save("compose.yaml", text)
    save("runtime.env", rendered.runtime_env)
    save("manifest.json", raw)
    host.ROOT.mkdir(parents=True, mode=0o700)
    game_package.GAMES.mkdir(parents=True, mode=0o755)
    base = game_package.GAMES / game_id
    base.mkdir(mode=0o755)
    data = base / "server"
    data.mkdir(mode=0o750)
    os.chown(data, 993, 993)
    marker = "wishicraft-host-A-" + str(uuid.uuid4())
    names = ("HostFirst", "HostRestart")
    profiles = []
    for name in names:
        binary = bytearray(hashlib.md5(("OfflinePlayer:" + name).encode()).digest())
        binary[6] = (binary[6] & 15) | 48
        binary[8] = (binary[8] & 63) | 128
        profiles.append(
            {
                "uuid": str(uuid.UUID(bytes=bytes(binary))),
                "name": name,
                "level": 4,
                "bypassesPlayerLimit": False,
            }
        )
    for name, value in {
        "server.properties": (
            "level-name=world\nonline-mode=false\nwhite-list=true\n"
            "enforce-whitelist=true\nserver-ip=127.0.0.1\nview-distance=2\n"
            "simulation-distance=2\nspawn-protection=0\nlevel-type=minecraft:flat\n"
            "gamemode=creative\ndifficulty=peaceful\n"
        ),
        "ops.json": json.dumps(profiles),
        "whitelist.json": json.dumps([{"uuid": p["uuid"], "name": p["name"]} for p in profiles]),
    }.items():
        path = data / name
        path.write_text(value)
        os.chown(path, 993, 993)
        path.chmod(0o640)
    jar = data / "minecraft_server.26.2.jar"
    distribution = cfg.stage.values["minecraft_distribution"]
    assert isinstance(distribution, dict)
    download(str(distribution["server_jar_url"]), jar, str(distribution["server_jar_sha256"]))
    assert jar.stat().st_size == distribution["server_jar_size"]
    os.chown(jar, 993, 993)
    jar.chmod(0o640)
    installed = data / ".vanilla-manifest.json"
    installed.write_text(
        json.dumps(
            {
                "@type": "me.itzg.helpers.vanilla.VanillaManifest",
                "timestamp": "2026-12-20T00:00:00Z",
                "files": [jar.name],
                "minecraftVersion": "26.2",
                "serverEntry": jar.name,
            }
        )
    )
    os.chown(installed, 993, 993)
    installed.chmod(0o640)
    host.atomic(
        base / ".wishicraft-initialization.json",
        json.dumps({"game_id": game_id, "phase": "prepared"}),
    )
    config: dict[str, Any] = {
        "instance_id": "i-0123456789abcdef0",
        "game_id": game_id,
        "data_source": str(data),
        "config_digest": digest,
        "system_id": "ci-only",
        "lock_name": "ci-only",
        "games": games,
        "game_creation": True,
        "games_table": "fixture-games",
        "operations_table": "fixture-operations",
        "locks_table": "fixture-locks",
        "region": "ap-northeast-1",
        "reset_policies": {},
        # Offline synthetic clients cannot qualify production online-mode policy projection.
        "whitelist_management": False,
    }
    host.CONFIG.write_text(json.dumps(config))
    host.CONFIG.chmod(0o600)
    (host.CONFIG.parent / "host-runtime.env").write_text("GAME_DIRECTORY=" + str(data) + "\n")
    (host.CONFIG.parent / "rcon.env").write_text(
        "RCON_PARAMETER_NAME=" + cfg.secrets.rcon_password_parameter_name("dev") + "\n"
    )
    (host.CONFIG.parent / "host-runtime.env").chmod(0o600)
    (host.CONFIG.parent / "rcon.env").chmod(0o600)
    helper = Path("/usr/local/libexec/wishicraft/rcon-secret-v2")
    helper.parent.mkdir(parents=True, mode=0o755)
    assert not helper.exists()
    shutil.copyfile(REPO / "infrastructure/host_runtime/rcon-secret-v2.sh", helper)
    helper.chmod(0o700)
    stub = root / "stub-bin"
    stub.mkdir(mode=0o700)
    aws = stub / "aws"
    aws.write_text(
        "#!/usr/bin/env python3\nimport secrets,sys\n"
        "assert sys.argv[1:3] == ['ssm','get-parameter']\n"
        "print(secrets.token_hex(32))\n"
    )
    aws.chmod(0o700)
    os.environ["PATH"] = str(stub) + os.pathsep + os.environ["PATH"]
    operation: dict[str, Any] = {}
    lease = {
        "owner_operation_id": "",
        "lease_id": "fixture-only",
        "resource_id": "ci-only",
        "lease_expires_at": 4070908800,
    }
    game: dict[str, Any] = {
        "game_id": game_id,
        "lifecycle_state": "ACTIVE",
        "runtime": {"class": "default"},
        "package": {
            "package_id": package["package_id"],
            "package_version": package["package_version"],
        },
    }
    host.actual_instance = lambda: config["instance_id"]

    def fixture_item(config: dict[str, Any], table: str, key: str, identity: str) -> dict[str, Any]:
        if table == "operations_table":
            return operation
        if table == "locks_table":
            return lease
        return game

    host.item = fixture_item
    real_execute = host.execute
    unit_state = "inactive"

    def compose_command(args: list[str]) -> str:
        env = {
            **os.environ,
            **dict(line.split("=", 1) for line in host.RUN_ENV.read_text().splitlines()),
        }
        return run(
            ["docker", "compose", "-f", str(host.ARTIFACTS / "compose.yaml"), *args], env=env
        )

    def logs(container: dict[str, Any], prefix: str) -> None:
        console = run(["docker", "logs", container["Id"]])
        native = (data / "logs/latest.log").read_text()
        if not container["State"]["Running"]:
            assert "Stopping server" in native
            assert "All dimensions are saved" in native.rpartition("Stopping server")[2]
        save(prefix + ".console.log", console)
        save(prefix + ".server.log", native)

    def execute(args: list[str], *, timeout: int = 30) -> str:
        nonlocal unit_state
        if args[0] == "env" and "bash" in args:
            args = args[args.index("bash") :]
        if args[0] == "bash":
            assert "filesystem_preflight.sh" in args[2] or "MOUNT_GUARD" in args[2]
            event("PLATFORM_PREFLIGHT_SUBSTITUTED")
            return ""
        if args[:2] == ["systemctl", "show"]:
            return "success" if "--property=Result" in args else unit_state
        if args[:2] == ["systemctl", "start"]:
            compose_command(["up", "--detach", "--no-build", "--pull", "never"])
            unit_state = "active"
            deadline = time.monotonic() + 240
            while time.monotonic() < deadline:
                containers = host.inspect()
                if containers:
                    assert containers[0]["State"]["Running"], "entrypoint exited"
                    try:
                        return real_execute(
                            ["docker", "exec", containers[0]["Id"], "rcon-cli", "list"]
                        )
                    except RuntimeError:
                        pass
                time.sleep(2)
            raise TimeoutError("RCON readiness")
        if args[:2] == ["systemctl", "stop"]:
            before = host.inspect()[0]
            compose_command(["stop", "--timeout", "150"])
            stopped = host.inspect()[0]
            assert stopped["State"]["ExitCode"] == 0 and not stopped["State"]["OOMKilled"]
            assert not stopped["State"]["Running"] and not stopped["State"]["Error"]
            logs(stopped, operation["operation_id"])
            save(
                operation["operation_id"] + ".stopped.json", json.dumps(stopped["State"], indent=2)
            )
            assert before["Id"] == stopped["Id"]
            unit_state = "inactive"
            event("COMPOSE_GRACEFUL_EXIT_ZERO", container_id=stopped["Id"])
            return ""
        result = real_execute(args, timeout=timeout)
        if args == [str(helper), "prepare"]:
            secret_path = Path("/run/wishicraft/rcon-password")
            secrets.append(secret_path.read_text().strip())
            for name, mode in (
                ("rcon-password", 0o400),
                ("rcon-cli.env", 0o600),
                ("rcon-cli.yaml", 0o600),
            ):
                info = (secret_path.parent / name).stat()
                assert (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) == (993, 993, mode)
            event("STOCK_SECRET_HELPER_PREPARED_NORMAL_PERMISSIONS")
        if args[:2] == ["docker", "exec"] and args[-3:] == ["rcon-cli", "save-all", "flush"]:
            assert "Saved the game" in result
            event("HOST_AUTHENTICATED_RCON_SAVE_CONFIRMED")
        return result

    host.execute = execute
    sessions: list[dict[str, Any]] = []
    try:
        for index, player in enumerate(names):
            op = "op-candidate-first" if index == 0 else "op-candidate-restart"
            target = {
                "instance_id": config["instance_id"],
                "game_id": game_id,
                "data_source": str(data),
                "config_digest": digest,
                "run_id": op,
            }
            operation.update(
                operation_id=op,
                lease_id="fixture-only",
                operation_type="START",
                status="RUNNING",
                timeout_at="2099-01-01T00:00:00Z",
                target_game_id=game_id,
                runtime_target=target,
            )
            lease["owner_operation_id"] = op
            request = {
                "schema_version": 2,
                "operation_id": op,
                "lease_id": "fixture-only",
                "action": "START",
            }
            host.apply(request)
            container = host.inspect()[0]
            host.validate_container(container, target)
            host.configured_container(container, manifest)
            assert container["Config"]["Entrypoint"] == ["/image/scripts/start"]
            assert container["Config"].get("Cmd") in (None, [])
            assert (
                container["HostConfig"]["NetworkMode"] == "none"
                and not container["HostConfig"]["PortBindings"]
            )
            event("STOCK_HOST_START_CONFIRMED", run_id=op, container_id=container["Id"])
            cid = container["Id"]
            assert container["HostConfig"]["Memory"] == 6442450944
            assert not any(v.startswith("RCON_PASSWORD=") for v in container["Config"]["Env"])
            permissions = real_execute(
                [
                    "docker",
                    "exec",
                    cid,
                    "stat",
                    "-c",
                    "%n %u:%g:%a",
                    "/data",
                    "/data/server.properties",
                    "/run/secrets/rcon-password",
                    "/data/.rcon-cli.env",
                    "/data/.rcon-cli.yaml",
                ]
            )
            for container_path, mode in (
                ("/data", "750"),
                ("/data/server.properties", "640"),
                ("/run/secrets/rcon-password", "400"),
                ("/data/.rcon-cli.env", "600"),
                ("/data/.rcon-cli.yaml", "600"),
            ):
                assert container_path + " 993:993:" + mode in permissions
            save(op + ".permissions.txt", permissions)
            runtime = real_execute(
                [
                    "docker",
                    "exec",
                    "--user",
                    "993:993",
                    cid,
                    "sh",
                    "-c",
                    (
                        "for p in /proc/[0-9]*; "
                        'do e=$(readlink "$p/exe" 2>/dev/null || true); '
                        '[ "$e" = /opt/java/openjdk/bin/java ] || continue; '
                        "echo PID=${p##*/}; "
                        r"""tr '\000' ' ' < "$p/cmdline"; """
                        "echo; "
                        'sha256sum "$p/exe"; '
                        '"$p/exe" -version 2>&1; '
                        "done"
                    ),
                ]
            )
            assert (
                'openjdk version "25.0.5.1"' in runtime
                and "/data/minecraft_server.26.2.jar" in runtime
            )
            save(op + ".runtime.txt", runtime)
            if index == 0:
                real_execute(["docker", "exec", cid, "rcon-cli", "forceload", "add", "0", "0"])
                time.sleep(2)
                for x, name in ((0, marker), (2, "progress-before-client")):
                    reply = real_execute(
                        [
                            "docker",
                            "exec",
                            cid,
                            "rcon-cli",
                            "setblock",
                            str(x),
                            "64",
                            "0",
                            f"minecraft:chest{{CustomName:'{json.dumps(name)}'}}",
                            "replace",
                        ]
                    )
                    assert "Changed the block" in reply
            result = subprocess.run(
                [
                    "docker",
                    "exec",
                    cid,
                    "java",
                    "-cp",
                    cp,
                    "QualificationClient",
                    player,
                    str(index == 0).lower(),
                ],
                capture_output=True,
                text=True,
                timeout=90,
            )
            save(op + ".client.log", result.stdout + "\nSTDERR\n" + result.stderr)
            assert result.returncode == 0
            observations = [
                json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")
            ]
            assert any(v["event"] == "complete" for v in observations)
            assert any(v["event"] == "position_ack" for v in observations)
            entity = next(v["value"] for v in observations if v["event"] == "game_login")
            reads = {
                v["event"]: v["value"]["CustomName"]
                for v in observations
                if v["event"].startswith("nbt_")
            }
            assert reads["nbt_101"] == json.dumps(marker)
            assert reads["nbt_102"] == json.dumps(
                "progress-before-client" if index == 0 else "progress-after-client"
            )
            if index == 0:
                assert reads["nbt_103"] == json.dumps("progress-after-client")
            native = (data / "logs/latest.log").read_text()
            assert re.search(
                re.escape(player) + r"\[.*logged in with entity id " + str(entity) + r"\b", native
            )
            assert player + " joined the game" in native
            world_inode = (data / "world").stat().st_ino
            operation["operation_type"] = "STOP"
            host.apply({**request, "action": "STOP"})
            assert not host.inspect()
            receipt = json.loads((host.ROOT / "receipt.json").read_text())
            assert (
                receipt["phase"] == "stopped"
                and receipt["stop"]["save_confirmed"]
                and receipt["stop"]["removal_ready"]
            )
            save(op + ".receipt.json", json.dumps(receipt, indent=2))
            assert not any(
                (host.RUN_ENV.parent / n).exists()
                for n in ("rcon-password", "rcon-cli.env", "rcon-cli.yaml")
            )
            current = {
                "run_id": op,
                "container_id": cid,
                "started_at": container["State"]["StartedAt"],
                "player": player,
                "entity": entity,
                "reads": reads,
                "world_inode": world_inode,
                "stopped": json.loads((output / (op + ".stopped.json")).read_text()),
            }
            if sessions:
                assert current["container_id"] != sessions[0]["container_id"]
                assert current["world_inode"] == sessions[0]["world_inode"]
                assert sessions[0]["stopped"]["FinishedAt"] < current["started_at"]
            sessions.append(current)
            event("STOCK_HOST_STOP_AND_REMOVAL_CONFIRMED", run_id=op)
        save(
            "result.json",
            json.dumps(
                {
                    "image": IMAGE,
                    "marker": marker,
                    "sessions": sessions,
                    "qualified": [
                        "rendered Compose",
                        "standard entrypoint",
                        "stock file-secret helper",
                        "stock host apply START/STOP and persistence predicates",
                        "authenticated RCON save",
                        "new-client persistence",
                    ],
                    "substituted": [
                        "IMDS identity",
                        "DynamoDB operation/lease/Game fixtures",
                        "systemd calls delegated to normal Compose",
                        "AL2023/XFS preflight",
                        "offline accounts/static whitelist",
                        "official predownloaded Vanilla installation cache",
                    ],
                    "not_qualified": [
                        "production authentication and whitelist policy projection",
                        "AL2023/systemd/XFS",
                        "AWS/Discord",
                        "Paper/NeoForge",
                    ],
                },
                indent=2,
            ),
        )
        event("CANDIDATE_VANILLA_HOST_QUALIFICATION_PASSED")
    finally:
        for container in host.inspect():
            if container["State"]["Running"]:
                real_execute(
                    ["docker", "exec", container["Id"], "rcon-cli", "save-all", "flush"], timeout=60
                )
                compose_command(["stop", "--timeout", "150"])
            current = host.inspect()[0]
            logs(current, "cleanup")
            assert current["State"]["ExitCode"] == 0
            real_execute(["docker", "rm", current["Id"]])
        if helper.exists():
            real_execute([str(helper), "remove"])
        assert not host.inspect()
        for port in ("25565", "25575"):
            assert not run(["ss", "-H", "-ltn", "sport = :" + port]).strip()
        event("CLEANUP_NO_CONTAINERS_OR_HOST_LISTENERS")


if __name__ == "__main__":
    main()
