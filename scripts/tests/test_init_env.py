# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""init-env.sh and init-env.ps1, on a copy of infra/ with a fake `docker`.

No container, and the repository's own infra/.env is never read or written.
"""

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

INFRA = Path(__file__).resolve().parents[2] / "infra"
GIT_BASH = Path(r"C:\Program Files\Git\bin\bash.exe")
BASH = str(GIT_BASH) if GIT_BASH.exists() else shutil.which("bash")
POWERSHELLS = [p for p in (shutil.which("powershell"), shutil.which("pwsh")) if p]
COMMANDS = ([[BASH, "init-env.sh"]] if BASH else []) + [
    [p, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "init-env.ps1"] for p in POWERSHELLS]
GENERATED = {
    "LITELLM_API_KEY": r"sk-[0-9a-f]{32}",
    "LANGFUSE_DB_PASSWORD": r"[0-9a-f]{32}",
    "LANGFUSE_PUBLIC_KEY": r"pk-lf-[0-9a-f]{32}",
    "LANGFUSE_SECRET_KEY": r"sk-lf-[0-9a-f]{32}",
    "LANGFUSE_NEXTAUTH_SECRET": r"[0-9a-f]{32}",
    "LANGFUSE_SALT": r"[0-9a-f]{32}",
    "LANGFUSE_INIT_USER_PASSWORD": r"[0-9a-f]{32}",
    "GRAFANA_ADMIN_PASSWORD": r"[0-9a-f]{32}",
}

script = pytest.mark.parametrize("command", COMMANDS, ids=lambda c: Path(c[0]).stem)


@pytest.fixture
def infra(tmp_path):
    folder = tmp_path / "my folder" / "infra"  # a path with a space
    folder.mkdir(parents=True)
    for name in ("init-env.sh", "init-env.ps1", ".env.example"):
        shutil.copy(INFRA / name, folder / name)
    return folder


def run(command, infra, volumes=(), **env):
    fake = infra.parent / "bin"
    fake.mkdir(exist_ok=True)
    names = infra.parent / "volumes.txt"
    names.write_text("".join(f"{v}\n" for v in volumes), encoding="utf-8")
    docker = fake / "docker"
    docker.write_text('#!/bin/sh\n[ "$FAKE_DOCKER" = hang ] && exec sleep 20\n'
                      '[ "$FAKE_DOCKER" = closed ] && { echo "cannot connect" >&2; exit 1; }\n'
                      'cat "$FAKE_VOLUMES"\n', encoding="utf-8", newline="\n")
    docker.chmod(0o755)
    (fake / "docker.cmd").write_text(
        '@if "%FAKE_DOCKER%"=="hang" ping -n 20 127.0.0.1 >nul\r\n'
        '@if "%FAKE_DOCKER%"=="closed" (echo cannot connect 1>&2 & exit /b 1)\r\n'
        '@type "%FAKE_VOLUMES%"\r\n', encoding="utf-8", newline="")
    base = {k: v for k, v in os.environ.items() if k != "COMPOSE_PROJECT_NAME"}
    return subprocess.run(
        command, cwd=infra, capture_output=True, text=True, timeout=60,
        env={**base, "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}",
             "FAKE_VOLUMES": str(names), **env})


def values(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and line[0] != "#")


def test_both_scripts_are_tested():
    assert BASH, "bash is needed"
    if os.name == "nt":
        assert POWERSHELLS


@script
def test_creates_random_settings(command, infra):
    done = run(command, infra, volumes=["other_langfuse_db_data"])
    assert done.returncode == 0, done.stderr
    data = (infra / ".env").read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data
    new, example = values(infra / ".env"), values(infra / ".env.example")
    assert list(new) == list(example)
    for name, pattern in GENERATED.items():
        assert re.fullmatch(pattern, new[name]), name
    parts = [new[name].rsplit("-", 1)[-1] for name in GENERATED]
    assert len(set(parts)) == len(parts), "every secret is different"
    assert new["ARENA_DB_URL"] == (
        f"postgresql://langfuse:{new['LANGFUSE_DB_PASSWORD']}@langfuse-db:5432/langfuse")
    same = set(example) - set(GENERATED) - {"ARENA_DB_URL"}
    assert {k: new[k] for k in same} == {k: example[k] for k in same}
    assert not any(p in done.stdout + done.stderr for p in parts), "a secret was printed"
    assert not list(infra.glob("*.tmp"))


@script
def test_two_installations_differ(command, infra):
    run(command, infra)
    first = values(infra / ".env")
    (infra / ".env").unlink()
    run(command, infra)
    second = values(infra / ".env")
    assert all(first[name] != second[name] for name in GENERATED)


@script
def test_never_changes_an_existing_file(command, infra):
    (infra / ".env").write_bytes(b"MINE=1\r\n")
    done = run(command, infra, volumes=["infra_langfuse_db_data"])
    assert done.returncode == 0 and "Nothing was changed" in done.stdout
    assert (infra / ".env").read_bytes() == b"MINE=1\r\n"


@script
def test_stops_when_data_exists_without_settings(command, infra):
    done = run(command, infra, volumes=["infra_redis_data", "infra_langfuse_db_data"])
    assert done.returncode == 1 and "Put your old infra/.env back" in done.stderr
    assert not (infra / ".env").exists()
    done = run(command, infra, volumes=["infra_langfuse_db_data"], COMPOSE_PROJECT_NAME="other")
    assert done.returncode == 0, done.stderr


@script
@pytest.mark.parametrize("state", ["closed", "hang"])
def test_stops_when_docker_does_not_answer(command, infra, state):
    """Existing data cannot be seen then: new passwords could lock it."""
    started = time.monotonic()
    done = run(command, infra, volumes=["infra_langfuse_db_data"], FAKE_DOCKER=state,
               GOVLLM_DOCKER_TIMEOUT="2")
    assert done.returncode == 1 and "Start Docker Desktop" in done.stderr
    assert "Nothing was created" in done.stderr and "cannot connect" not in done.stderr
    assert {"closed": "error code 1", "hang": "no answer after 2 seconds"}[state] in done.stderr
    assert not (infra / ".env").exists() and not list(infra.glob("*.tmp"))
    assert time.monotonic() - started < 15
    # the settings already there are enough: no need for Docker
    (infra / ".env").write_bytes(b"MINE=1\n")
    assert run(command, infra, FAKE_DOCKER=state).returncode == 0


@script
def test_stops_when_docker_is_not_installed(command, infra, tmp_path):
    if os.name == "nt":
        kept = [d for d in os.environ["PATH"].split(os.pathsep)
                if d and not any((Path(d) / f"docker{x}").exists() for x in ("", ".exe", ".cmd"))]
        path = os.pathsep.join(kept)
    else:
        tools = tmp_path / "tools"  # docker shares /usr/bin with everything else
        tools.mkdir()
        for name in ("dirname", "mktemp", "rm", "cat", "tr", "grep", "od", "sleep"):
            (tools / name).symlink_to(shutil.which(name))
        path = str(tools)
    done = subprocess.run(command, cwd=infra, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "PATH": path})
    assert done.returncode == 1 and "Docker is not installed" in done.stderr
    assert not (infra / ".env").exists()


@script
def test_incomplete_model_file(command, infra):
    example = infra / ".env.example"
    example.write_text(example.read_text(encoding="utf-8").replace("LANGFUSE_SALT=", "X="),
                       encoding="utf-8", newline="\n")
    done = run(command, infra)
    assert done.returncode == 1 and "not complete" in done.stderr
    assert not (infra / ".env").exists() and not list(infra.glob("*.tmp"))


def test_powershell_script_is_ascii():
    (INFRA / "init-env.ps1").read_bytes().decode("ascii")


def test_compose_reads_only_variables_of_the_model_file():
    """A variable without a default that .env.example lacks reaches the service empty: the
    evaluation service then refused to start (EVAL_INTERVAL_SECONDS)."""
    known = set(values(INFRA / ".env.example"))
    for path in INFRA.glob("docker-compose*.yml"):
        needed = set(re.findall(r"\$\{([A-Z_]+)\}", path.read_text(encoding="utf-8")))
        assert needed <= known, path.name
