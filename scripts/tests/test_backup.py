# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""backup_db.sh and backup_task.py against a fake `docker` (no container, no database).

    python -m pytest scripts/tests
"""

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
GIT_BASH = Path(r"C:\Program Files\Git\bin\bash.exe")
BASH = str(GIT_BASH) if GIT_BASH.exists() else shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")

# Container paths /tmp/... live in $FAKE. FAIL_ON: a call matching it fails while the
# counter file holds a positive number (number of failures left).
FAKE_DOCKER = r'''#!/usr/bin/env bash
args="$*"
echo "$args" >> "$FAKE/calls"
if [ -n "${FAIL_ON:-}" ] && [[ "$args" == *"$FAIL_ON"* ]]; then
  left=$(cat "$FAKE/left")
  if [ "$left" -gt 0 ]; then
    echo $((left - 1)) > "$FAKE/left"
    [ -n "${KILL:-}" ] && kill -KILL "$PPID"
    echo "simulated failure" >&2; exit 1
  fi
fi
map() { echo "${1//\/tmp\/govllm-backup/$FAKE/c-backup}"; }
case "$1" in
  cp) src="${2#*:}"; cp "$(map "$src")" "$3"
      [ -n "${TRUNCATE:-}" ] && [[ "$src" == *"$TRUNCATE" ]] && echo cut > "$3"; exit 0 ;;
  exec) shift 2 ;;
  *) exit 0 ;;
esac
case "$1" in
  psql) if [[ "$args" == *pg_stat_user_tables* ]]; then
          echo "govllm.eval_results 3"; echo "govllm.groundtruth_results 5"
        else echo "public.traces 7"; fi ;;
  mkdir) mkdir -p "$(map "$3")" ;;
  rm) rm -rf "$(map "$3")" ;;
  pg_dump) echo "dump of ${args}" > "$(map "${@: -1}")" ;;
  pg_restore) [ -s "$(map "$3")" ] ;;
  sh) bash -c "$(map "$3")" ;;
esac
'''
FAKE_TOOLS = {"docker": FAKE_DOCKER, "pg_dumpall": "#!/usr/bin/env bash\necho roles\n"}


@pytest.fixture
def box(tmp_path):
    (tmp_path / "bin").mkdir()
    for name, text in FAKE_TOOLS.items():
        p = tmp_path / "bin" / name
        p.write_text(text, encoding="utf-8", newline="\n")
        p.chmod(0o755)
    (tmp_path / "fake").mkdir()
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPTS / "backup_db.sh", tmp_path / "scripts")
    # restore test replaced: its result is what matters here
    (tmp_path / "scripts" / "backup_restore_test.sh").write_text(
        "exit ${RESTORE_STATUS:-0}\n", encoding="utf-8", newline="\n")
    return tmp_path


def run(box, failures=0, **env):
    (box / "fake" / "left").write_text(str(failures))
    e = {**os.environ, "BACKUP_DIR": (box / "out").as_posix(), "RETRY_DELAY": "0", "FORCE_WEEKLY": "0",
         "BOX": box.as_posix(), **env}
    # two attempts within one minute would share a stamp: `date` gets one minute more per attempt
    setup = ('B=$(cygpath -u "$BOX" 2>/dev/null || echo "$BOX"); export PATH="$B/bin:$PATH" FAKE="$B/fake"; '
             'date() { if [ "$1" = +%Y%m%d_%H%M ]; then echo "20260101_000${BACKUP_ATTEMPT:-0}"; '
             'elif [ "$1" = +%u ]; then echo 3; else command date "$@"; fi; }; export -f date; '
             'bash "$B/scripts/backup_db.sh"')
    return subprocess.run([BASH, "-c", setup], env=e, capture_output=True, text=True, encoding="utf-8", timeout=60)


def copies(box, kind="daily"):
    return sorted(p.name for p in (box / "out" / kind).iterdir())


def logged(box):
    return (box / "out" / "backup.log").read_text(encoding="utf-8")


def test_complete_backup(box):
    r = run(box)
    assert r.returncode == 0, r.stdout + r.stderr + logged(box)
    assert copies(box) == ["20260101_0001"]
    d = box / "out" / "daily" / "20260101_0001"
    assert {p.name for p in d.iterdir()} == {
        "counts.txt", "globals.sql", "govllm.dump", "langfuse_public.dump", "MANIFEST.sha256"}
    assert len((d / "MANIFEST.sha256").read_text().splitlines()) == 4
    assert copies(box, "partial") == []
    # line format read by other tools
    assert re.search(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d backup \S+ done \(checked\)$", logged(box), re.M)


@pytest.mark.parametrize("step", ["pg_stat_user_tables", "unnest", "-n govllm", "-n public",
                                  "--globals-only", "pg_restore --list", "sha256sum", "cp langfuse-db"])
def test_fails_twice(box, step):
    r = run(box, failures=2, FAIL_ON=step)
    assert r.returncode == 1
    assert copies(box) == [] and copies(box, "partial") == []
    log = logged(box)
    assert log.count("simulated failure") == 2 and "error during step:" in log
    assert "attempt 2 of 2" in log and " done" not in log


def test_retried_once_then_ok(box):
    r = run(box, failures=1, FAIL_ON="unnest")
    assert r.returncode == 0
    assert copies(box) == ["20260101_0002"]


def test_killed_attempt_leaves_no_copy(box):
    r = run(box, failures=2, FAIL_ON="unnest", KILL="1")
    assert r.returncode == 1
    assert copies(box) == []
    assert "attempt 2 of 2" in logged(box)


def test_file_damaged_by_the_copy(box):
    r = run(box, TRUNCATE="langfuse_public.dump")
    assert r.returncode == 1 and copies(box) == []
    assert "langfuse_public.dump" in logged(box)


def test_failed_restore_test_is_an_error(box):
    r = run(box, FORCE_WEEKLY="1", RESTORE_STATUS="1")
    assert r.returncode != 0
    assert "RESTORE TEST FAILED" in logged(box) and copies(box, "weekly") == []


def test_weekly_copy(box):
    r = run(box, FORCE_WEEKLY="1")
    assert r.returncode == 0 and copies(box, "weekly") == ["20260101_0001"]


def test_rotation_ignores_failures(box):
    daily = box / "out" / "daily"
    for i in range(1, 8):
        (daily / f"20251201_000{i}").mkdir(parents=True)
        (daily / f"20251201_000{i}" / "MANIFEST.sha256").write_text("x")
    for i in range(1, 4):  # as left by the old script on failure
        (daily / f"20251202_000{i}").mkdir()
        (daily / f"20251202_000{i}" / "counts.txt").write_text("x")
    assert run(box).returncode == 0
    complete = sorted(p.parent.name for p in daily.glob("*/MANIFEST.sha256"))
    assert complete == [f"20251201_000{i}" for i in range(2, 8)] + ["20260101_0001"]


def launch(tmp_path, body, name="backup_db.sh", **env):
    shutil.copy(SCRIPTS / "backup_task.py", tmp_path)
    (tmp_path / name).write_text(body, encoding="utf-8", newline="\n")
    e = dict(os.environ, GOVLLM_BASH=BASH, GOVLLM_ALERT_DIR=str(tmp_path), GOVLLM_NO_MESSAGE_BOX="1",
             BACKUP_DIR=str(tmp_path), **env)
    r = subprocess.run([sys.executable, str(tmp_path / "backup_task.py")], env=e, timeout=60)
    return r.returncode, tmp_path / "GOVLLM BACKUP FAILED.txt"


def test_launcher_alerts_then_clears(tmp_path):
    (tmp_path / "backup.log").write_text("the reason\n")
    code, alert = launch(tmp_path, "exit 1\n")
    assert code == 1 and "the reason" in alert.read_text(encoding="utf-8")
    code, alert = launch(tmp_path, "exit 0\n")
    assert code == 0 and not alert.exists()


def test_launcher_path_with_spaces(tmp_path):
    d = tmp_path / "a folder & more"
    d.mkdir()
    code, alert = launch(d, "exit 0\n")
    assert code == 0 and not alert.exists()


def test_alert_without_a_copy(tmp_path):
    (tmp_path / "daily" / "20260101_2200").mkdir(parents=True)  # an earlier copy
    (tmp_path / "daily" / "20260101_2200" / "MANIFEST.sha256").touch()
    _, alert = launch(tmp_path, "exit 1\n")
    assert "There is no new copy" in alert.read_text(encoding="utf-8")


def test_alert_when_only_a_later_step_failed(tmp_path):
    body = 'cd "$(dirname "$0")" && mkdir -p daily/20260102_2200 && touch daily/20260102_2200/MANIFEST.sha256; exit 1\n'
    _, alert = launch(tmp_path, body)
    text = alert.read_text(encoding="utf-8")
    assert "daily/20260102_2200" in text and "later step" in text and "no new copy" not in text


@pytest.mark.parametrize("orphan", [False, True], ids=["child", "orphan"])
def test_blocked_child_does_not_block_the_alert(tmp_path, orphan):
    """The child inherits stderr and never ends; as an orphan, its parent is gone too."""
    child = 'while :; do echo x >> beat; sleep 0.2; done'
    body = 'cd "$(dirname "$0")"\n' + (f"( ( {child} ) & )\n" if orphan else f"( {child} ) &\n") + "sleep 300\n"
    start = time.monotonic()
    code, alert = launch(tmp_path, body, GOVLLM_BACKUP_TIMEOUT_S="8")
    assert time.monotonic() - start < 40
    assert code == 124 and "stopped after" in alert.read_text(encoding="utf-8")
    beat = tmp_path / "beat"
    size = beat.stat().st_size
    assert size > 0  # the child did start
    time.sleep(2)
    assert beat.stat().st_size == size, "the child survived"
