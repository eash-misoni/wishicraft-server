"""Fixed real-client build helpers reused from PR #30 (081cb8f), test-only."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tarfile
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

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
