#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Full ground-truth run of three candidate judges, one model per night (PROTOCOL.md).

    check                read-only: may a night start now?
    night  --approved    one night: the next unfinished model, then the services back
    status               read-only: progress, errors, durations (never the answers)
    rescue               put everything back: isolated stack removed, 12 services started
                         and checked, hibernation back to 15 minutes

Every command takes --out DIR, outside the repository. Host side: standard library only.
Verdicts are computed by cards.py, once, after the last model.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "candidate_trial"))
sys.path.insert(0, str(HERE))
import candidate_trial as ct  # noqa: E402
import check_services as cs  # noqa: E402

# ── Protocol: frozen before the first night ──────────────────────────────────

SLUGS = ["qwen3.5-9b", "granite4.2-8b", "luciole-8b"]  # one per night, in this order
DIGESTS = {
    "qwen3.5-9b": "56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90",
    "granite4.2-8b": "f586c02fdecdf151b656207c339aa003997345774a41768bac1fd6d2fb85913b",
    "luciole-8b": "58ca55d930d4cfea3db568036e3f337e6a0142d7d2e7cad9e143d92b7a135c62",
}
PLAN = [  # labels, orders and sequence of back/evaluation/scripts/retest.py
    ("orig-r1", "original"), ("rev-r1", "reversed"), ("perm-r1", "permuted"),
    ("orig-r2", "original"), ("rev-r2", "reversed"), ("perm-r2", "permuted"),
    ("orig-r3", "original"), ("orig-r4", "original"), ("orig-r5", "original"),
]
N_CASES = 49
TIMEOUT_S = 600          # per attempt, as the published runs
MAX_RETRIES = 2          # as the published runs: up to 3 attempts, a warm-up before each retry
STOP_AFTER_CALL_ERRORS = 5  # consecutive cases without any answer from the server
GOVLLM_TAG = "govllm-v0.1.0"

# ── Night ────────────────────────────────────────────────────────────────────

BACKUP_AT, BACKUP_GRACE_MIN = dt.time(22, 0), 45
STOP_AT, GUARD_AT = dt.time(6, 30), dt.time(6, 40)
HIBERNATE_MIN = 15
MIN_FREE_GB, MIN_VM_FREE_GB = 40, 20
BACKUP_LOG = Path(os.environ.get("GOVLLM_BACKUP_LOG", "backup.log"))  # published copy: the path of the PC was here
ROOT = ct.ROOT


class Stop(Exception):
    """The night ends here; the services come back."""


def model_id(slug: str) -> str:
    return f"ollama/{ct.MODELS[slug]}"


def log(out: Path, msg: str) -> None:
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    with contextlib.suppress(Exception):  # a closed window must not stop the cleanup
        print(line, flush=True)
    with (out / "run.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def save(path: Path, data) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def passes_done(out: Path, slug: str) -> list[str]:
    return [label for label, _ in PLAN if (out / "passes" / f"{slug}_{label}.json").exists()]


def next_model(out: Path) -> str | None:
    return next((s for s in SLUGS if len(passes_done(out, s)) < len(PLAN)), None)


# ── Windows ──────────────────────────────────────────────────────────────────


def on_mains() -> bool:
    class Status(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                    ("saver", ctypes.c_ubyte), ("life", ctypes.c_ulong), ("full", ctypes.c_ulong)]
    s = Status()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s))
    return s.ac == 1


def idle_seconds(setting: str) -> int:
    """Idle delay on mains power, in seconds (0 = never)."""
    text = subprocess.run(["powercfg", "/query", "SCHEME_CURRENT", "SUB_SLEEP", setting],
                          capture_output=True, text=True, errors="replace").stdout
    return int(re.findall(r"0x([0-9a-fA-F]{8})\s*$", text, re.M)[-2], 16)  # last two: mains, battery


def set_hibernation(minutes: int) -> None:
    subprocess.run(["powercfg", "/change", "hibernate-timeout-ac", str(minutes)],
                   check=True, capture_output=True)
    if (got := idle_seconds("HIBERNATEIDLE")) != minutes * 60:
        raise RuntimeError(f"hibernation is at {got} s, not {minutes * 60} s")


def hibernation_target(out: Path) -> int:
    """Delay to leave after a night: 15 min, or 0 (never) while auto.py keeps it off between nights."""
    try:
        state = json.loads((out / "auto_state.json").read_text(encoding="utf-8"))
        return 0 if state["hibernation_off"] and not state["stopped"] else HIBERNATE_MIN
    except (OSError, ValueError, KeyError):
        return HIBERNATE_MIN


def reboot_pending() -> list[str]:
    import winreg
    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion"
    found = []
    for name, key in (("Windows component update", base + r"\Component Based Servicing\RebootPending"),
                      ("Windows Update", base + r"\WindowsUpdate\Auto Update\RebootRequired")):
        with contextlib.suppress(FileNotFoundError):
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key))
            found.append(name)
    return found


def night_process() -> int | None:
    """pid of a running `full_run.py night`, if any."""
    text = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
         "Where-Object { $_.CommandLine -match 'full_run\\.py\"?\\s+night' } | "
         "ForEach-Object { $_.ProcessId }"], capture_output=True, text=True).stdout.split()
    return next((int(p) for p in text if p.isdigit() and int(p) not in (os.getpid(), os.getppid())), None)


# ── Before a night ───────────────────────────────────────────────────────────


def git(*a: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True).stdout.strip()


def problems(out: Path, control: bool = True) -> list[str]:
    """Everything that forbids starting. Read-only."""
    p = []
    if not next_model(out):
        p.append("the three models are finished: nothing to run")
    if git("status", "--porcelain", "--", "scripts/candidate_full_run", "scripts/candidate_trial",
           "back/govllm-core/src"):
        p.append("the scripts, the protocol or govllm have uncommitted changes")
    if subprocess.run(["git", "-C", str(ROOT), "diff", "--quiet", GOVLLM_TAG, "--",
                       "back/govllm-core/src"]).returncode:
        p.append(f"govllm is not the code of {GOVLLM_TAG}")
    frozen = out / "protocol_commit.txt"
    head = git("log", "-1", "--format=%H", "--", "scripts/candidate_full_run")
    if frozen.exists() and frozen.read_text().strip() != head:
        p.append("the protocol changed since the first night")
    if not on_mains():
        p.append("the computer is on battery")
    if idle_seconds("STANDBYIDLE"):
        p.append("sleep is enabled on mains power")
    if r := reboot_pending():
        p.append(f"a Windows restart is pending ({', '.join(r)}): restart first")
    free = shutil.disk_usage(out).free / ct.GB
    if free < MIN_FREE_GB:
        p.append(f"only {free:.0f} GB free on the drive (needed: {MIN_FREE_GB})")
    if night_process():
        p.append("a night is already running")
    if not ct.ok("info"):
        return [*p, "Docker does not answer"]
    oll, lit = ct.images()
    for img in (oll, lit, ct.RUNNER_IMAGE):
        if not ct.ok("image", "inspect", img):
            p.append(f"image {img.split('@')[0]} is missing")
    df = ct.docker("run", "--rm", "--network", "none", "-v", f"{ct.VOLUME}:/m:ro", "--entrypoint", "sh",
                   oll, "-c", "df -B1 --output=avail / | tail -1; cd /m/models/manifests && "
                   "find . -type f | xargs sha256sum", check=False).split("\n")
    if not df[0].strip().isdigit() or int(df[0]) / ct.GB < MIN_VM_FREE_GB:
        p.append(f"less than {MIN_VM_FREE_GB} GB free inside the Docker disk")
    on_disk = {line.split()[0] for line in df[1:] if line.strip()}
    if missing := [s for s in SLUGS if DIGESTS[s] not in on_disk]:
        p.append(f"model files missing or changed: {', '.join(missing)}")
    if ct.ok("network", "inspect", ct.NET) or ct.ok("container", "inspect", ct.OLLAMA):
        p.append("an isolated stack is already there: run `rescue` first")
    services = cs.collect()
    if not services["ok"]:
        bad = [k for k, c in services["checks"].items() if not c["ok"]]
        p.append(f"services not all answering: {', '.join(bad) or 'container state'}")
    elif len(ct.docker("exec", "ollama", "ollama", "ps").splitlines()) > 1:
        p.append("the service Ollama has a model loaded: a run may be in progress")
    if control:
        r = subprocess.run([sys.executable, str(HERE / "cards.py"), "control"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        print(r.stdout.strip()[-400:] or r.stderr.strip()[-400:])
        if r.returncode:
            p.append("the verdicts published for the 8 judges are NOT reproduced")
    return p


def cmd_check(args: argparse.Namespace) -> int:
    p = problems(args.out)
    slug = next_model(args.out)
    if slug:
        print(f"next model: {slug}, passes done: {len(passes_done(args.out, slug))}/{len(PLAN)}")
    print("RESULT: " + ("OK, a night may start" if not p else "NOT READY\n  - " + "\n  - ".join(p)))
    return 1 if p else 0


def last_backup_time(now: dt.datetime) -> dt.datetime:
    """The 22:00 backup this night must follow. Started in the day, a night waits for it."""
    day = now.date() if now.time() >= STOP_AT else now.date() - dt.timedelta(days=1)
    return dt.datetime.combine(day, BACKUP_AT)


def backup_done(text: str, due: dt.datetime) -> bool:
    for m in re.finditer(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) backup \S+ done", text, re.M):
        if dt.datetime.fromisoformat(m[1]) >= due:
            return True
    return False


def wait_backup(out: Path) -> None:
    due = last_backup_time(dt.datetime.now())
    log(out, f"waiting for the database backup of {due:%Y-%m-%d %H:%M}")
    while not backup_done(BACKUP_LOG.read_text(encoding="utf-8", errors="replace"), due):
        if dt.datetime.now() > due + dt.timedelta(minutes=BACKUP_GRACE_MIN):
            raise Stop(f"no finished backup {BACKUP_GRACE_MIN} min after {due:%H:%M}")
        time.sleep(10)
    log(out, "database backup finished")


def next_time(t: dt.time, now: dt.datetime) -> dt.datetime:
    d = dt.datetime.combine(now.date(), t)
    return d if d > now else d + dt.timedelta(days=1)


# ── Isolated stack ───────────────────────────────────────────────────────────


def litellm_config() -> str:
    entries = "".join(
        f"  - model_name: {model_id(s)}\n    litellm_params:\n      model: {model_id(s)}\n"
        f"      api_base: http://{ct.OLLAMA}:11434\n      num_ctx: {ct.NUM_CTX}\n"
        f"      num_thread: {ct.NUM_THREAD}\n      timeout: {TIMEOUT_S}\n" for s in SLUGS)
    return (f"model_list:\n{entries}\nrouter_settings:\n  num_retries: 0\n  disable_cooldowns: true\n"
            "\ngeneral_settings:\n  master_key: sk-trial\n")


def stack_up(out: Path) -> None:
    oll, lit = ct.images()
    work = out / "work"
    work.mkdir(exist_ok=True)
    (work / "litellm.yaml").write_text(litellm_config(), encoding="utf-8")
    ct.docker("network", "create", "--internal", ct.NET)
    ct.docker("run", "-d", "--name", ct.OLLAMA, "--network", ct.NET, "--memory", "12g",
              "-v", f"{ct.VOLUME}:/root/.ollama:ro", oll)
    ct.docker("run", "-d", "--name", ct.LITELLM, "--network", ct.NET, "--memory", "1g",
              "-e", "LITELLM_LOCAL_MODEL_COST_MAP=True",
              "-v", f"{work / 'litellm.yaml'}:/app/config.yaml:ro", lit,
              "--config", "/app/config.yaml", "--port", "4000")
    ct.wait_ollama(ct.OLLAMA)
    for c in (ct.OLLAMA, ct.LITELLM):
        nets = ct.docker("inspect", c, "--format",
                         "{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}").split()
        if nets != [ct.NET]:
            raise Stop(f"{c} is attached to {nets}")


def stack_down() -> None:
    ct.docker("rm", "-f", ct.RUNNER, ct.LITELLM, ct.OLLAMA, check=False)  # no volume is removed
    ct.docker("network", "rm", ct.NET, check=False)


def runner_command(out: Path, *inner: str) -> list[str]:
    """Inner pass, in the evaluation image. The annotations are not mounted."""
    return ["docker", "run", "--rm", "--name", ct.RUNNER, "--network", ct.NET, "--memory", "512m",
            "-e", "PYTHONUNBUFFERED=1", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTHONPATH=/govllm",
            "-v", f"{HERE.parent}:/repo/scripts:ro", "-v", f"{ROOT / 'back/govllm-core/src'}:/govllm:ro",
            "-v", f"{out / 'work'}:/work", "-v", f"{ct.RUNNER_VENV}:/venv:ro",
            ct.RUNNER_IMAGE, "/venv/bin/python", "/repo/scripts/candidate_full_run/full_run.py", *inner]


def threads_in_logs(since: str) -> list[str]:
    text = subprocess.run(["docker", "logs", "--since", since, ct.OLLAMA], capture_output=True,
                          text=True, encoding="utf-8", errors="replace").stderr
    return sorted({x for t in re.findall(r"n_threads\s*=\s*(\d+)|NumThreads:(\d+)|--threads (\d+)|\s-t (\d+)", text)
                   for x in t if x})


def run_pass(out: Path, slug: str, label: str, order: str, deadline: dt.datetime) -> float:
    """One cold pass over the 49 cases. Kept only if complete, at 10 threads."""
    part = out / "work" / f"{slug}_{label}.jsonl"
    aside = out / "aside"
    aside.mkdir(exist_ok=True)
    if part.exists():  # interrupted pass: kept, but the pass is redone from a cold start
        part.rename(aside / f"{part.stem}_interrupted_{int(time.time())}.jsonl")
    ct.docker("restart", ct.OLLAMA)
    ct.wait_ollama(ct.OLLAMA)
    started, t0 = ct.now(), time.monotonic()
    log(out, f"{slug} {label}: start")
    watch = ct.MemoryWatch()
    watch.start()
    late = threading.Event()
    p = subprocess.Popen(runner_command(out, "_pass", slug, label), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")

    def stop_when_late() -> None:
        while p.poll() is None:
            if dt.datetime.now() >= deadline:
                late.set()
                ct.docker("rm", "-f", ct.RUNNER, check=False)
                return
            time.sleep(2)

    threading.Thread(target=stop_when_late, daemon=True).start()
    try:
        for line in p.stdout:
            log(out, f"{slug} {label}: {line.rstrip()}")
        code = p.wait()
    finally:
        mem = watch.stop()
        if p.poll() is None:
            ct.docker("rm", "-f", ct.RUNNER, check=False)
    if late.is_set():
        raise Stop(f"{STOP_AT:%H:%M} reached during {slug} {label}: this pass will be redone")
    rows = [json.loads(x) for x in part.read_text(encoding="utf-8").splitlines()] if part.exists() else []
    if code or len(rows) != N_CASES or mem["aborted"]:
        raise Stop(f"{slug} {label} stopped after {len(rows)} cases (exit {code}, memory {mem})")
    threads = threads_in_logs(started)
    data = {"slug": slug, "model": model_id(slug), "label": label, "order": order, "started": started,
            "ended": ct.now(), "seconds": round(time.monotonic() - t0), "threads_in_logs": threads,
            "memory": mem, "commit": git("rev-parse", "HEAD"), "rows": rows}
    if threads != [str(ct.NUM_THREAD)]:
        save(aside / f"{slug}_{label}_INVALID_THREADS_{int(time.time())}.json", data)
        part.unlink()
        raise Stop(f"{slug} {label}: threads {threads} instead of {ct.NUM_THREAD}, pass set aside")
    save(out / "passes" / f"{slug}_{label}.json", data)
    part.unlink()
    not_ok = sum(r["result"]["status"] != "ok" for r in rows)
    retried = sum(r["result"]["attempts"] > 1 for r in rows)
    log(out, f"{slug} {label}: done in {data['seconds'] / 60:.0f} min, threads {threads}, "
             f"{not_ok} unusable, {retried} retried, peak memory {mem['peak_gb']} GB")
    return data["seconds"]


# ── Services back, whatever happened ─────────────────────────────────────────


def restore(out: Path) -> bool:
    """Every step is attempted, even if the previous one failed. Safe to run twice."""
    good = True

    def step(name: str, fn) -> None:
        nonlocal good
        try:
            fn()
        except BaseException as e:  # including sys.exit from the helpers
            good = False
            log(out, f"PROBLEM {name}: {e!r}")

    def start() -> None:
        for n in cs.SERVICES:  # one by one: a failure does not prevent the others
            if not ct.ok("start", n):
                raise RuntimeError(f"docker start {n} failed")

    def verify() -> None:
        after = cs.collect(wait=240)
        save(out / "services_after.json", after)
        before = ct.load_json(out / "services_before.json")
        diff = cs.differences(before, after) if before else []
        bad = [k for k, c in after["checks"].items() if not c["ok"]]
        log(out, f"services: {len(after['checks']) - len(bad)}/{len(after['checks'])} checks ok"
                 + (f", NOT ANSWERING: {', '.join(bad)}" if bad else ", database included")
                 + (f", changed: {diff}" if diff else ""))
        if not after["ok"]:
            raise RuntimeError("some services do not answer")

    try:
        step("isolated stack", stack_down)
        step("start services", start)
        if not good:  # start again those that a failure may have skipped
            step("start services (all at once)", lambda: ct.docker("start", *cs.SERVICES))
        step("check services", verify)
    finally:
        step("hibernation", lambda: set_hibernation(hibernation_target(out)))
        log(out, f"hibernation on mains power: {idle_seconds('HIBERNATEIDLE') // 60} min (0 = off)")
    return good


def spawn_guardian(out: Path) -> None:
    """A detached process that restores everything if this one dies (closed window, crash)."""
    (out / "night_over").unlink(missing_ok=True)
    command = [sys.executable, str(Path(__file__).resolve()), "_guardian", "--out", str(out),
               "--pid", str(os.getpid())]
    # Its own hidden console, inherited by docker: no window that could be closed by mistake.
    # Outside the job of the scheduled task when Windows allows it, so as to outlive the task.
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    for extra in (subprocess.CREATE_BREAKAWAY_FROM_JOB, 0):
        try:
            subprocess.Popen(command, creationflags=flags | extra, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            return
        except PermissionError:
            continue


def cmd_guardian(args: argparse.Namespace) -> int:
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    handle = k.OpenProcess(0x00100000 | 0x0001, False, args.pid)  # SYNCHRONIZE | TERMINATE
    limit = next_time(GUARD_AT, dt.datetime.now())
    while handle and k.WaitForSingleObject(ctypes.c_void_p(handle), 5000) == 0x102:  # still alive
        if dt.datetime.now() >= limit:
            log(args.out, f"guardian: the night is still running at {GUARD_AT:%H:%M}, stopping it")
            k.TerminateProcess(ctypes.c_void_p(handle), 1)
    time.sleep(3)
    if (args.out / "night_over").exists():
        return 0
    log(args.out, "guardian: the night ended without cleaning up, restoring")
    restore(args.out)
    (args.out / "night_over").touch()
    return 0


def cmd_rescue(args: argparse.Namespace) -> int:
    (args.out / "night_over").touch()  # the guardian has nothing left to do
    if pid := night_process():
        log(args.out, f"rescue: stopping the running night (pid {pid})")
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    good = restore(args.out)
    print("RESULT: " + ("everything is back" if good else "see the PROBLEM lines above"))
    return 0 if good else 1


# ── One night ────────────────────────────────────────────────────────────────


def cmd_night(args: argparse.Namespace) -> int:
    out = args.out
    if not args.approved:
        ct.die("a night needs the author's explicit agreement, then --approved")
    if p := problems(out):
        print("NOT STARTED, nothing was changed:\n  - " + "\n  - ".join(p))
        return 1
    slug = next_model(out)
    deadline = next_time(STOP_AT, dt.datetime.now())
    (out / "passes").mkdir(exist_ok=True)
    frozen = out / "protocol_commit.txt"
    if not frozen.exists():
        frozen.write_text(git("log", "-1", "--format=%H", "--", "scripts/candidate_full_run") + "\n")
    log(out, f"NIGHT {slug}: {len(passes_done(out, slug))}/{len(PLAN)} passes done, stop at {deadline:%Y-%m-%d %H:%M}")
    spawn_guardian(out)
    stopped = False
    try:
        set_hibernation(0)
        log(out, "hibernation on mains power: off")
        wait_backup(out)
        if p := problems(out, control=False):  # hours may have passed since the first check
            p = [x for x in p if x != "a night is already running"]
            if p:
                raise Stop("; ".join(p))
        before = cs.collect()
        if not before["ok"]:
            raise Stop("a service does not answer: not stopping anything")
        save(out / "services_before.json", before)
        log(out, f"state of the {len(cs.SERVICES)} services recorded, stopping them")
        stopped = True
        for n in reversed(cs.SERVICES):
            ct.docker("stop", n)
        stack_up(out)
        longest = 0.0
        for label, order in PLAN:
            if label in passes_done(out, slug):
                continue
            if dt.datetime.now() + dt.timedelta(seconds=longest) >= deadline:
                raise Stop(f"not enough time left before {STOP_AT:%H:%M} for {label}")
            if not on_mains():
                log(out, "WARNING: the computer is on battery")
            longest = max(longest, run_pass(out, slug, label, order, deadline))
        log(out, f"{slug}: the {len(PLAN)} passes are complete")
    except Stop as e:
        log(out, f"STOP: {e}")
    except BaseException as e:
        log(out, f"ERROR: {e!r}")
    finally:
        with contextlib.suppress(Exception):
            signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C must not cut the cleanup
        if stopped:
            good = restore(out)
        else:
            set_hibernation(hibernation_target(out))
            log(out, f"services untouched, hibernation on mains power: {hibernation_target(out)} min (0 = off)")
            good = True
        (out / "night_over").touch()
    cmd_status(args)
    return 0 if good and len(passes_done(out, slug)) == len(PLAN) else 1


# ── Progress, without the answers ────────────────────────────────────────────


def cmd_status(args: argparse.Namespace) -> int:
    out = args.out
    for slug in SLUGS:
        done = [ct.load_json(out / "passes" / f"{slug}_{x}.json") for x in passes_done(out, slug)]
        rows = [r["result"] for d in done for r in d["rows"]]
        current = sorted((out / "work").glob(f"{slug}_*.jsonl")) if (out / "work").exists() else []
        n = 0
        for f in current:
            part = [json.loads(x)["result"] for x in f.read_text(encoding="utf-8").splitlines(True)
                    if x.endswith("\n")]
            n, rows = n + len(part), rows + part
        line = f"{slug:14} passes {len(done)}/{len(PLAN)}"
        if n:
            line += f", current {n}/{N_CASES}"
        if rows:
            errors = {s: sum(r["status"] == s for r in rows) for s in sorted({r["status"] for r in rows}) if s != "ok"}
            mean = statistics.mean(r["latency_ms"] for r in rows) / 1000
            line += (f", errors {errors or 0}, retried {sum(r['attempts'] > 1 for r in rows)}, "
                     f"{mean:.0f} s per case")
            if left := len(PLAN) * N_CASES - len(rows):
                line += f", about {left * mean / 3600:.1f} h left"
        print(line)
    return 0


# ── Inside the runner container ──────────────────────────────────────────────


def candidate_quirks():
    """quirks_candidates.json, without the " /no_think" suffix that no_think_models adds."""
    from govllm.quirks import ModelQuirks

    class CandidateQuirks(ModelQuirks):
        def no_think_suffix(self, judge_model: str) -> str:
            return ""

    return CandidateQuirks.from_file(HERE / "quirks_candidates.json")


def load_cases() -> list[dict]:
    """The 49 cases in the order of the published runs, with their text, no annotation."""
    cases = json.loads((HERE / "published_cases.json").read_text(encoding="utf-8"))
    if len(cases) != N_CASES or any("expected" in c for c in cases):
        raise SystemExit("published_cases.json is not the expected file")
    return cases


def request_sha(slug: str, case: dict, order: str) -> str:
    from govllm import CRITERIA
    from govllm.client import encode_body
    from govllm.prompts import CHECKLIST_SYSTEM_PROMPT, build_checklist_prompt

    user = build_checklist_prompt(CRITERIA[case["criterion"]], case["prompt"], case["response"], order)
    body = encode_body(model_id(slug), [{"role": "system", "content": CHECKLIST_SYSTEM_PROMPT},
                                        {"role": "user", "content": user}],
                       {"temperature": 0.0, "think": False})
    return hashlib.sha256(body).hexdigest()


def requests_digest(slug: str) -> str:
    """One hash over the 147 request bodies of a model (3 orders x 49 cases)."""
    return hashlib.sha256("".join(request_sha(slug, c, o) for o in ("original", "reversed", "permuted")
                                  for c in load_cases()).encode()).hexdigest()


def inner_pass(slug: str, label: str) -> None:
    import asyncio

    import httpx
    from govllm import CRITERIA, Judge
    from govllm.client import ChatResponse, encode_body
    from govllm.judge import WARMUP_TIMEOUT_S

    order = dict(PLAN)[label]
    dest = Path("/work") / f"{slug}_{label}.jsonl"
    ollama, litellm = f"http://{ct.OLLAMA}:11434", f"http://{ct.LITELLM}:4000"
    frozen = json.loads((HERE / "requests.json").read_text(encoding="utf-8"))
    if requests_digest(slug) != frozen[slug]:
        raise SystemExit("the requests are not the frozen ones")
    calls: list[dict] = []

    class RecordingClient:
        """Same bytes as govllm's client; records every HTTP call, warm-ups included."""

        def __init__(self, http: httpx.AsyncClient) -> None:
            self.http = http

        async def chat(self, model, messages, params, timeout):
            body = encode_body(model, messages, params)
            call = {"kind": "warmup" if len(messages) == 1 else "checklist",
                    "request_sha256": hashlib.sha256(body).hexdigest(), "error": None}
            calls.append(call)
            t0 = time.monotonic()
            content = None
            try:
                r = await self.http.post(f"{litellm}/chat/completions", content=body, timeout=timeout,
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": "Bearer sk-trial"})
                r.raise_for_status()
                data = r.json()
                choice = data["choices"][0]
                content = choice["message"].get("content")
                call["finish_reason"] = choice.get("finish_reason")
                usage = data.get("usage") or {}
                call["prompt_tokens"] = usage.get("prompt_tokens")
                call["completion_tokens"] = usage.get("completion_tokens")
            except Exception as e:  # reported, never raised
                call["error"] = f"{type(e).__name__}: {e}"[:300]
            call["latency_ms"] = int((time.monotonic() - t0) * 1000)
            return ChatResponse(content if isinstance(content, str) else None, call["error"],
                                call["latency_ms"])

    async def main() -> None:
        async with httpx.AsyncClient() as http:
            async def stack() -> tuple[str, str]:
                version = (await http.get(f"{ollama}/api/version", timeout=30)).json()["version"]
                tags = (await http.get(f"{ollama}/api/tags", timeout=30)).json()["models"]
                return version, next((m["digest"].removeprefix("sha256:") for m in tags
                                      if m["name"] == ct.MODELS[slug]), "absent")

            for _ in range(180):  # LiteLLM starts slowly
                with contextlib.suppress(httpx.HTTPError):
                    if (await http.get(f"{litellm}/health/liveliness", timeout=5)).status_code == 200:
                        break
                await asyncio.sleep(1)
            else:
                raise SystemExit("LiteLLM does not answer")
            judge = Judge(model_id(slug), RecordingClient(http), quirks=candidate_quirks(),
                          inference_server="ollama", inference_server_version=ct.OLLAMA_VERSION,
                          model_digest=DIGESTS[slug], num_ctx=ct.NUM_CTX, checklist_timeout=TIMEOUT_S,
                          warmup_timeout=WARMUP_TIMEOUT_S)
            silent, previous_retried = 0, False
            with dest.open("w", encoding="utf-8") as f:
                for i, c in enumerate(load_cases(), 1):
                    if (seen := await stack()) != (ct.OLLAMA_VERSION, DIGESTS[slug]):
                        raise SystemExit(f"the stack changed: Ollama {seen[0]}, model {seen[1][:12]}")
                    calls.clear()
                    res = await judge.checklist(CRITERIA[c["criterion"]], c["prompt"], c["response"],
                                                order, max_retries=MAX_RETRIES)
                    want = request_sha(slug, c, order)
                    if any(x["request_sha256"] != want for x in calls if x["kind"] == "checklist"):
                        raise SystemExit("a request differs from the frozen one")
                    row = {"case_id": c["id"], "criterion": c["criterion"], "case_num": c["case_num"],
                           "label": label, "position": i, "result": res.model_dump(mode="json"),
                           # attempt that gave the recorded answer; None if no attempt did
                           "answered_by_attempt": res.attempts if res.status not in ("call_error", "json_error") else None,
                           # the model's prompt cache then follows a warm-up, not the previous case
                           "after_warmup": res.attempts > 1, "previous_case_retried": previous_retried,
                           "calls": [dict(x) for x in calls]}
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
                    os.fsync(f.fileno())
                    previous_retried = res.attempts > 1
                    errors = [x["error"] or "no JSON" for x in calls[:-1] if x["kind"] == "checklist"]
                    print(f"{i:2}/{N_CASES} {res.status} {res.latency_ms / 1000:.0f} s"
                          + (f", attempt {res.attempts}, before: {errors}" if errors else ""), flush=True)
                    silent = silent + 1 if res.status == "call_error" else 0
                    if silent >= STOP_AFTER_CALL_ERRORS:
                        raise SystemExit(f"{silent} cases in a row without any answer from the server")

    asyncio.run(main())


# ── CLI ──────────────────────────────────────────────────────────────────────


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream:
            stream.reconfigure(encoding="utf-8", errors="replace")
    if sys.argv[1:2] == ["_pass"]:
        inner_pass(sys.argv[2], sys.argv[3])
        return 0
    commands = {"check": cmd_check, "night": cmd_night, "status": cmd_status, "rescue": cmd_rescue,
                "_guardian": cmd_guardian}
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=commands)
    ap.add_argument("--out", type=Path, required=True, help="results directory, outside the repository")
    ap.add_argument("--approved", action="store_true", help="the author agreed to THIS night")
    ap.add_argument("--pid", type=int, help=argparse.SUPPRESS)
    args = ap.parse_args()
    args.out = args.out.resolve()
    if args.out == ROOT or ROOT in args.out.parents:
        ct.die("--out must be outside the repository")
    args.out.mkdir(parents=True, exist_ok=True)
    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
