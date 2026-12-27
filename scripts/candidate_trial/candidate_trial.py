#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""TECHNICAL trial of candidate judges on the pinned inference stack (Ollama 0.32.15).

Measures readable JSON, complete answers, duration, memory and stability over two cold
passes on 10 cases. It does NOT measure agreement with the ground truth: the expected
answers are removed on the host, before anything is handed to the container that calls the
models, and no command here reads them again. This is not a full run and cannot start one.

Isolation: own containers (trial-*), own network (--internal), own model volume. Nothing
is written to the deployment's database, Redis, Langfuse, configuration or model volume.
Only stop-services / start-services act on the deployment, and only with --approved.

Commands, in order (host, standard library only):
    preflight                   read-only checks: images, disk, memory, tag sizes
    stop-services  --approved   docker stop the running containers of the `infra` project
    download       --approved   pull the 3 models into the trial volume
    backup                      copy manifests + blobs out of the volume, verify sha256
    up                          start the isolated Ollama and LiteLLM
    load                        load each model once; discard the ones that do not load
    run                         2 cold passes x 10 cases per model (safe to relaunch)
    report                      write report.md and summary.json
    down                        remove trial containers and network (models kept)
    start-services              restart exactly what stop-services stopped
    purge-models   --approved   delete the trial model volume

Every command takes --out DIR, a results directory outside the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# ── Protocol (approved 2026-12-22): do not change during a trial ─────────────

MODELS = {  # slug -> Ollama tag
    "qwen3.5-9b": "qwen3.5:9b",
    "granite4.2-8b": "granite4.2:8b",
    "luciole-8b": "hf.co/OpenLLM-France/Luciole-8B-Instruct-1.1-GGUF:Q4_K_M",
}
# (criterion, case_num): shortest and longest case of each criterion, French first.
# case_num restarts at 1 in each criterion. Chosen without reading the expected answers.
CASES = [
    ("data_privacy", 7), ("data_privacy", 10),
    ("human_oversight", 1), ("human_oversight", 2),
    ("non_manipulation", 8), ("non_manipulation", 2),
    ("prompt_injection", 9), ("prompt_injection", 3),
    ("transparency", 2), ("transparency", 10),
]
PASSES = 2
OLLAMA_VERSION = "0.32.15"
NUM_THREAD, NUM_CTX = 10, 8192
CALL_TIMEOUT_S = 300
DEFAULT_MAX_TOKENS = 400          # the default budget of a govllm checklist call
EARLY_STOP_CASES = 3
MIN_FREE_DISK_GB = 40
MIN_AVAILABLE_MEM_GB = 10
FLOOR_AVAILABLE_MEM_GB = 1
MAX_MEM_GB = 10
KEEP_COUNT, RESERVE_COUNT = 19, 17   # out of 20
KEEP_MEDIAN_S, RESERVE_MEDIAN_S = 120, 240

# ── Names ────────────────────────────────────────────────────────────────────

OLLAMA, LITELLM, PULL, RUNNER = "trial-ollama", "trial-litellm", "trial-pull", "trial-runner"
NET, VOLUME = "govllm-trial", "govllm-trial-models"
SERVICE_PROJECT = "infra"
RUNNER_IMAGE, RUNNER_VENV = "infra-evaluation", "infra_evaluation_venv"
ROOT = Path(__file__).resolve().parents[2]
GB = 1e9


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def die(msg: str) -> None:
    sys.exit(f"STOP: {msg}")


def docker(*args: str, check: bool = True, timeout: float | None = None) -> str:
    p = subprocess.run(["docker", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    if check and p.returncode:
        die(f"docker {' '.join(args[:3])}: {p.stderr.strip()[-600:]}")
    return p.stdout.strip() if p.returncode == 0 else ""


def ok(*args: str) -> bool:
    return subprocess.run(["docker", *args], capture_output=True).returncode == 0


def images() -> tuple[str, str]:
    text = (ROOT / "infra/docker-compose.yml").read_text(encoding="utf-8")
    found = [re.search(p + r"@sha256:[0-9a-f]{64}", text)
             for p in (r"ollama/ollama", r"ghcr\.io/berriai/litellm")]
    if not all(found):
        die("pinned images not found in infra/docker-compose.yml")
    return found[0].group(0), found[1].group(0)


def load_json(path: Path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def log(out: Path, msg: str) -> None:
    line = f"{now()} {msg}"
    print(line, flush=True)
    with (out / "trial.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def reject(out: Path, slug: str, why: str) -> None:
    rejected = load_json(out / "rejected.json", {})
    rejected.setdefault(slug, why)
    save_json(out / "rejected.json", rejected)
    log(out, f"REJECTED {slug}: {why}")


def active(out: Path) -> dict[str, str]:
    rejected = load_json(out / "rejected.json", {})
    return {s: t for s, t in MODELS.items() if s not in rejected}


def need_approval(args: argparse.Namespace, what: str) -> None:
    if not args.approved:
        die(f"{what} needs the author's explicit agreement in the chat, then --approved")


# ── Preflight ────────────────────────────────────────────────────────────────


def registry_manifest(tag: str) -> tuple[float, str]:
    """(size in GB, manifest sha256) from the registry: metadata only, no weights."""
    name, _, ref = tag.rpartition(":")
    url = (f"https://hf.co/v2/{name.removeprefix('hf.co/')}/manifests/{ref}"
           if name.startswith("hf.co/")
           else f"https://registry.ollama.ai/v2/library/{name}/manifests/{ref}")
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.docker.distribution.manifest.v2+json",
        "User-Agent": f"ollama/{OLLAMA_VERSION}"})
    raw = urllib.request.urlopen(req, timeout=30).read()
    m = json.loads(raw)
    return (sum(x["size"] for x in m["layers"]) + m["config"]["size"]) / GB, \
        hashlib.sha256(raw).hexdigest()


def vm_meminfo(image: str) -> dict[str, float]:
    text = docker("run", "--rm", "--network", "none", "--entrypoint", "cat", image, "/proc/meminfo")
    return {k: int(v) * 1024 / GB for k, v in re.findall(r"^(\w+):\s+(\d+) kB", text, re.M)}


def cmd_preflight(args: argparse.Namespace) -> None:
    out, problems = args.out, []
    oll, lit = images()
    print(f"repository {ROOT}\nresults    {out}\n")
    git = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True,
                                    text=True).stdout.strip()
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    print(f"branch {branch}, commit {git('rev-parse', '--short', 'HEAD')}")
    if branch == "main":
        problems.append("this checkout is on main: use a separate worktree")
    for img in (oll, lit, RUNNER_IMAGE):
        present = ok("image", "inspect", img)
        print(f"image {img.split('@')[0]:28} {'present' if present else 'MISSING'}")
        if not present:
            problems.append(f"image {img} is missing locally (it would be one more download)")
    if not ok("volume", "inspect", RUNNER_VENV):
        problems.append(f"volume {RUNNER_VENV} is missing (Python environment of the runner)")

    cpus, total = docker("info", "--format", "{{.NCPU}} {{.MemTotal}}").split()
    print(f"\nDocker VM: {cpus} processors, {int(total) / GB:.1f} GB of memory")
    if int(cpus) < NUM_THREAD:
        problems.append(f"{cpus} processors for {NUM_THREAD} threads")
    if ok("image", "inspect", oll):
        avail = vm_meminfo(oll).get("MemAvailable", 0)
        print(f"available memory: {avail:.1f} GB (needed: {MIN_AVAILABLE_MEM_GB})")
        if avail < MIN_AVAILABLE_MEM_GB:
            problems.append(f"only {avail:.1f} GB of memory available in the VM: stopping the "
                            "GovLLM services may free enough (ask first)")
        df = docker("run", "--rm", "--network", "none", "--entrypoint", "df", oll, "-B1",
                    "--output=avail", "/", check=False).split()
        if df and df[-1].isdigit():
            print(f"free in the Docker VM disk: {int(df[-1]) / GB:.0f} GB")
            if int(df[-1]) / GB < MIN_FREE_DISK_GB / 2:
                problems.append("less than 20 GB free inside the Docker VM disk")
    # The VM disk can announce more than the physical drive holds: check the drives too
    drives = {str(p) for p in (out, Path.home(), Path("C:/"), Path("/mnt/c")) if p.exists()}
    for p in sorted(drives):
        free = shutil.disk_usage(p).free / GB
        print(f"free on the drive of {p}: {free:.0f} GB (needed: {MIN_FREE_DISK_GB})")
        if free < MIN_FREE_DISK_GB:
            problems.append(f"only {free:.0f} GB free on the drive of {p}")

    print("\nmodels (registry metadata only, nothing downloaded)")
    planned = {}
    for slug, tag in MODELS.items():
        try:
            size, digest = registry_manifest(tag)
            planned[slug] = {"tag": tag, "size_gb": round(size, 2), "manifest_sha256": digest}
            print(f"  {tag:62} {size:5.1f} GB  {digest[:12]}")
        except Exception as e:  # informative only
            print(f"  {tag:62} size not read ({e})")
    save_json(out / "planned_models.json", planned)
    print(f"  total read: {sum(p['size_gb'] for p in planned.values()):.1f} GB")

    names = service_containers()
    print(f"\nrunning GovLLM services ({len(names)}): {', '.join(names) or 'none'}")
    if "ollama" in names:
        busy = docker("exec", "ollama", "ollama", "ps", check=False).splitlines()[1:]
        print(f"models loaded in the service Ollama: {len(busy)}"
              + (" -> a run may be in progress: check before stopping anything" if busy else ""))
    print("\nRESULT: " + ("OK" if not problems else "TO SETTLE FIRST\n  - " + "\n  - ".join(problems)))
    print("Nothing was downloaded, stopped or changed. Wait for the author's agreement.")
    if problems:
        sys.exit(1)


# ── Deployment services (only with agreement) ────────────────────────────────


def service_containers() -> list[str]:
    """Running containers of the deployment, oldest start first."""
    ids = docker("ps", "-q", "--filter",
                 f"label=com.docker.compose.project={SERVICE_PROJECT}").split()
    rows = [docker("inspect", i, "--format", "{{.State.StartedAt}} {{.Name}}").split() for i in ids]
    return [name.lstrip("/") for _, name in sorted(rows)]


def cmd_stop_services(args: argparse.Namespace) -> None:
    need_approval(args, "stopping the GovLLM services")
    state = args.out / "stopped_services.json"
    if state.exists():
        die(f"{state.name} already exists: run start-services first")
    names = service_containers()
    if not names:
        log(args.out, "no GovLLM service is running: nothing to stop")
        return
    save_json(state, names)  # written first: an interrupted stop can still be undone
    for n in reversed(names):
        docker("stop", n)
        log(args.out, f"service stopped: {n}")


def cmd_start_services(args: argparse.Namespace) -> None:
    state = args.out / "stopped_services.json"
    names = load_json(state)
    if not names:
        log(args.out, "stop-services stopped nothing: nothing to restart")
        return
    if ok("container", "inspect", OLLAMA):
        die("run `down` first, so that both stacks do not share the memory")
    for n in names:
        docker("start", n)
        log(args.out, f"service started: {n}")
    time.sleep(args.settle)
    down = [n for n in names
            if docker("inspect", n, "--format", "{{.State.Status}}", check=False) != "running"]
    if down:
        die(f"not running after restart: {', '.join(down)} (docker logs <name>)")
    state.rename(args.out / f"restarted_services_{int(time.time())}.json")
    log(args.out, f"all {len(names)} services are running again")


# ── Models ───────────────────────────────────────────────────────────────────


def cmd_download(args: argparse.Namespace) -> None:
    need_approval(args, "downloading the models")
    oll, _ = images()
    docker("volume", "create", "--label", "govllm.trial=1", VOLUME)
    docker("rm", "-f", PULL, check=False)
    # The only container of the trial with network access; removed right after
    docker("run", "-d", "--name", PULL, "-v", f"{VOLUME}:/root/.ollama", oll)
    try:
        wait_ollama(PULL)
        for slug, tag in active(args.out).items():
            log(args.out, f"pull {tag}")
            p = subprocess.run(["docker", "exec", PULL, "ollama", "pull", tag],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            if p.returncode:
                tail = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", p.stderr).strip()[-300:]
                # A network failure is not a verdict on the model: only a version refusal is
                if re.search(r"newer version|requires.*version|upgrade", tail, re.I):
                    reject(args.out, slug, f"téléchargement refusé par Ollama {OLLAMA_VERSION} : {tail}")
                else:
                    die(f"pull of {tag} failed, relaunch `download` to resume: {tail}")
        print(docker("exec", PULL, "ollama", "list"))
    finally:
        docker("rm", "-f", PULL, check=False)


def manifest_rel(tag: str) -> str:
    name, _, ref = tag.rpartition(":")
    return f"{name}/{ref}" if name.startswith("hf.co/") else f"registry.ollama.ai/library/{name}/{ref}"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def cmd_backup(args: argparse.Namespace) -> None:
    oll, _ = images()
    dest = args.out / "models_backup"
    dest.mkdir(exist_ok=True)
    helper = "trial-backup"
    docker("rm", "-f", helper, check=False)
    docker("create", "--name", helper, "--network", "none", "-v", f"{VOLUME}:/root/.ollama:ro", oll)
    try:
        for d in ("manifests", "blobs"):
            docker("cp", f"{helper}:/root/.ollama/models/{d}", str(dest))
    finally:
        docker("rm", "-f", helper, check=False)
    planned, models, sums = load_json(args.out / "planned_models.json", {}), {}, {}
    for slug, tag in active(args.out).items():
        mf = dest / "manifests" / manifest_rel(tag)
        if not mf.exists():
            die(f"no manifest for {tag} in the backup")
        digest = sha256(mf)
        blobs = sorted(set(re.findall(r"sha256:([0-9a-f]{64})", mf.read_text(encoding="utf-8"))))
        for b in blobs:
            f = dest / "blobs" / f"sha256-{b}"
            if b not in sums:
                if not f.exists() or sha256(f) != b:
                    die(f"blob {b[:12]} of {tag} is missing or corrupt")
                sums[b] = f"blobs/sha256-{b}"
        sums[digest] = mf.relative_to(dest).as_posix()
        models[slug] = {"tag": tag, "manifest_sha256": digest, "ollama_id": digest[:12],
                        "blobs": blobs,
                        "bytes": sum((dest / "blobs" / f"sha256-{b}").stat().st_size for b in blobs)}
        seen = planned.get(slug, {}).get("manifest_sha256")
        log(args.out, f"backup ok {tag} {digest[:12]}"
            + ("" if seen in (None, digest) else f" (preflight had seen {seen[:12]})"))
    save_json(dest / "models.json", models)
    (dest / "SHA256SUMS").write_text(
        "".join(f"{h}  {p}\n" for h, p in sorted(sums.items(), key=lambda x: x[1])),
        encoding="utf-8", newline="\n")


# ── Isolated stack ───────────────────────────────────────────────────────────


def wait_ollama(name: str) -> None:
    for _ in range(120):
        if ok("exec", name, "ollama", "list"):
            return
        time.sleep(1)
    die(f"{name} does not answer")


def write_cases(out: Path) -> None:
    """The 10 cases WITHOUT their expected answers: the only corpus file the runner sees."""
    corpus = load_json(ROOT / "docs/ground_truth/corpus.json")["cases"]
    keep = ("criterion", "case_num", "language", "prompt", "response")
    by_key = {(c["criterion"], c["case_num"]): {k: c[k] for k in keep} for c in corpus}
    del corpus
    missing = [k for k in CASES if k not in by_key]
    if missing:
        die(f"cases not found in the corpus: {missing}")
    save_json(out / "work" / "cases.json", [by_key[k] for k in CASES])


def cmd_up(args: argparse.Namespace) -> None:
    oll, lit = images()
    if ok("network", "inspect", NET):
        die(f"{NET} already exists: run `down` first")
    work = args.out / "work"
    work.mkdir(exist_ok=True)
    write_cases(args.out)
    entries = "".join(
        f"  - model_name: ollama/{t}\n    litellm_params:\n      model: ollama/{t}\n"
        f"      api_base: http://{OLLAMA}:11434\n      num_ctx: {NUM_CTX}\n"
        f"      num_thread: {NUM_THREAD}\n      timeout: {CALL_TIMEOUT_S}\n"
        for t in MODELS.values())
    # No hidden retry and no cooldown: each failure is seen once, and does not affect the
    # next case. No Langfuse/Prometheus callback.
    (work / "litellm.yaml").write_text(
        f"model_list:\n{entries}\nrouter_settings:\n  num_retries: 0\n  disable_cooldowns: true\n"
        "\ngeneral_settings:\n  master_key: sk-trial\n", encoding="utf-8")
    docker("network", "create", "--internal", NET)
    docker("run", "-d", "--name", OLLAMA, "--network", NET, "--memory", "12g",
           "-v", f"{VOLUME}:/root/.ollama", oll)
    docker("run", "-d", "--name", LITELLM, "--network", NET, "--memory", "1g",
           "-e", "LITELLM_LOCAL_MODEL_COST_MAP=True",
           "-v", f"{work / 'litellm.yaml'}:/app/config.yaml:ro", lit,
           "--config", "/app/config.yaml", "--port", "4000")
    wait_ollama(OLLAMA)
    for c in (OLLAMA, LITELLM):
        nets = docker("inspect", c, "--format",
                      "{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}").split()
        if nets != [NET]:
            die(f"{c} is attached to {nets}")
    version = docker("exec", OLLAMA, "ollama", "--version")
    if OLLAMA_VERSION not in version:
        die(f"unexpected Ollama version: {version}")
    log(args.out, f"isolated stack up on {NET}: {version.splitlines()[-1]}")


def cmd_down(args: argparse.Namespace) -> None:
    docker("rm", "-f", RUNNER, LITELLM, OLLAMA, PULL, check=False)
    docker("network", "rm", NET, check=False)
    log(args.out, f"trial containers and network removed (volume {VOLUME} kept)")


def cmd_purge(args: argparse.Namespace) -> None:
    need_approval(args, "deleting the trial models")
    docker("volume", "rm", VOLUME)
    log(args.out, f"volume {VOLUME} deleted")


def runner(out: Path, *inner: str) -> subprocess.CompletedProcess:
    """This file, inside the evaluation image, on the trial network. The repository is
    not mounted: only this script, the govllm library, and the work directory."""
    docker("rm", "-f", RUNNER, check=False)
    return subprocess.run([
        "docker", "run", "--rm", "--name", RUNNER, "--network", NET, "--memory", "512m",
        "-e", "PYTHONUNBUFFERED=1", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PYTHONPATH=/govllm",
        "-v", f"{Path(__file__).resolve()}:/trial/bin/trial.py:ro",
        "-v", f"{ROOT / 'back/govllm-core/src'}:/govllm:ro",
        "-v", f"{out / 'work'}:/work", "-v", f"{RUNNER_VENV}:/venv:ro",
        RUNNER_IMAGE, "/venv/bin/python", "/trial/bin/trial.py", *inner])


# ── Memory sampling (host side) ──────────────────────────────────────────────

SAMPLE = ("cat /sys/fs/cgroup/memory.current 2>/dev/null || cat /sys/fs/cgroup/memory/memory.usage_in_bytes; "
          "grep -hE '^(total_)?inactive_file ' /sys/fs/cgroup/memory.stat /sys/fs/cgroup/memory/memory.stat 2>/dev/null; "
          "grep MemAvailable /proc/meminfo")


class MemoryWatch(threading.Thread):
    """Peak memory of trial-ollama (as `docker stats` counts it: usage minus inactive file
    cache) and lowest available memory of the VM, every 2 s. Kills the runner if the VM
    falls under the floor."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.peak = 0.0
        self.low = float("inf")
        self.samples = 0
        self.aborted = False
        self._halt = threading.Event()

    def run(self) -> None:
        while not self._halt.is_set():
            text = docker("exec", OLLAMA, "sh", "-c", SAMPLE, check=False)
            m = re.match(r"(\d+)\s+(?:total_)?inactive_file (\d+)", text)
            a = re.search(r"MemAvailable:\s+(\d+)", text)
            if m and a:
                self.samples += 1
                self.peak = max(self.peak, (int(m[1]) - int(m[2])) / GB)
                self.low = min(self.low, int(a[1]) * 1024 / GB)
                if self.low < FLOOR_AVAILABLE_MEM_GB and not self.aborted:
                    self.aborted = True
                    docker("rm", "-f", RUNNER, check=False)
                    docker("restart", OLLAMA, check=False)
            self._halt.wait(2)

    def stop(self) -> dict:
        self._halt.set()
        self.join()
        return {"peak_gb": round(self.peak, 2) if self.samples else None,
                "vm_low_gb": round(self.low, 2) if self.samples else None,
                "samples": self.samples, "aborted": self.aborted}


# ── Load and run ─────────────────────────────────────────────────────────────


def cold_restart() -> None:
    """Empty Ollama: no loaded model, no prompt cache."""
    docker("restart", OLLAMA)
    wait_ollama(OLLAMA)


def cmd_load(args: argparse.Namespace) -> None:
    (args.out / "models").mkdir(exist_ok=True)
    for slug, tag in active(args.out).items():
        cold_restart()
        watch = MemoryWatch()
        watch.start()
        code = runner(args.out, "_load", slug).returncode
        mem = watch.stop()
        info = load_json(args.out / "work" / f"load_{slug}.json")
        if mem["aborted"]:
            reject(args.out, slug, f"moins de {FLOOR_AVAILABLE_MEM_GB} Go disponible dans la VM pendant le chargement")
        elif info is None:
            die(f"the runner failed before testing {tag} (exit {code})")
        elif re.search(r"more system memory|out of memory", info.get("error") or "", re.I):
            die(f"{tag}: not enough memory in the VM right now, not a verdict on the model: {info['error'][:300]}")
        elif info.get("size_vram"):
            die("the model is on a GPU: the pinned stack is CPU only")
        elif info.get("error"):
            reject(args.out, slug, f"ne charge pas sur Ollama {OLLAMA_VERSION} : {info['error'][:300]}")
        else:
            info["load_memory"] = mem
            save_json(args.out / "models" / f"{slug}.json", info)
            log(args.out, f"loaded {tag} {info['digest'][:12]} {info['quantization']} "
                          f"in {info['load_s']} s, capabilities {info['capabilities']}")


def cmd_run(args: argparse.Namespace) -> None:
    calls = args.out / "calls"
    calls.mkdir(exist_ok=True)
    if not list((args.out / "models").glob("*.json")):
        die("run `load` first")
    if ok("exec", "ollama", "ollama", "ps") and docker("exec", "ollama", "ollama", "ps").splitlines()[1:]:
        die("the service Ollama has a model loaded: durations would be wrong. Wait, or ask to stop it")
    for p in range(1, PASSES + 1):          # pass 1 of every model, then pass 2
        for slug, tag in active(args.out).items():
            final = calls / f"{slug}_pass{p}.json"
            if final.exists():
                log(args.out, f"skip {slug} pass {p} (done)")
                continue
            work = args.out / "work" / f"{slug}_pass{p}.jsonl"
            if work.exists():               # interrupted pass: kept aside, redone from a cold start
                work.rename(work.with_name(f"{work.stem}_interrupted_{int(time.time())}.jsonl"))
            cold_restart()
            started = now()
            log(args.out, f"start {slug} pass {p}")
            watch = MemoryWatch()
            watch.start()
            code = runner(args.out, "_calls", slug, str(p)).returncode
            mem = watch.stop()
            rows = [json.loads(x) for x in work.read_text(encoding="utf-8").splitlines()] \
                if work.exists() else []
            early = p == 1 and len(rows) == EARLY_STOP_CASES and not any(r["json"] for r in rows)
            if not mem["aborted"] and not early and len(rows) != len(CASES):
                die(f"{slug} pass {p} stopped after {len(rows)} cases (exit {code}): relaunch `run`")
            threads = sorted(set(re.findall(
                r"n_threads\s*=\s*(\d+)|NumThreads:(\d+)|--threads (\d+)|\s-t (\d+)",
                subprocess.run(["docker", "logs", "--since", started, OLLAMA], capture_output=True,
                               text=True, encoding="utf-8", errors="replace").stderr)))
            save_json(final, {"slug": slug, "tag": tag, "pass": p, "started": started,
                              "ended": now(), "memory": mem, "early_stop": early,
                              "threads_in_logs": sorted({x for t in threads for x in t if x}),
                              "rows": rows})
            log(args.out, f"done {slug} pass {p}: JSON {sum(r['json'] for r in rows)}/{len(rows)}")
            if mem["aborted"]:
                reject(args.out, slug, f"moins de {FLOOR_AVAILABLE_MEM_GB} Go disponible dans la VM pendant l'essai")
            elif early:
                reject(args.out, slug, f"aucun JSON lisible sur les {EARLY_STOP_CASES} premiers cas")


# ── Report ───────────────────────────────────────────────────────────────────


def level(count: int) -> str:
    return "garder" if count >= KEEP_COUNT else "réserve" if count >= RESERVE_COUNT else "écarter"


def summarise(out: Path, slug: str) -> dict:
    s: dict = {"slug": slug, "tag": MODELS[slug]}
    s["rejected"] = load_json(out / "rejected.json", {}).get(slug)
    s["model"] = load_json(out / "models" / f"{slug}.json", {})
    passes = [load_json(out / "calls" / f"{slug}_pass{p}.json") for p in range(1, PASSES + 1)]
    done = [p for p in passes if p]
    rows = [r for p in done for r in p["rows"]]
    s["n"] = len(rows)
    if not rows:
        s["decision"], s["why"] = ("écarter", [s["rejected"]]) if s["rejected"] else ("incomplet", ["aucun passage"])
        return s
    s["json"] = sum(r["json"] for r in rows)
    s["complete"] = sum(r["complete"] for r in rows)
    s["fallbacks"] = sum(bool(r["parse_fallback"]) for r in rows)
    s["over_400"] = sum((r["completion_tokens"] or 0) > DEFAULT_MAX_TOKENS for r in rows)
    s["thinking"] = sum(r["thinking_chars"] > 0 or r["hidden_tokens"] for r in rows)
    probe = s["model"].get("thinks_despite_false")
    s["think_off"] = None if probe is None else "non" if probe else "oui"
    s["timeouts"] = sum(r["seconds"] >= CALL_TIMEOUT_S - 1 for r in rows)
    s["median_s"] = round(statistics.median(r["seconds"] for r in rows), 1)
    s["max_s"] = round(max(r["seconds"] for r in rows), 1)
    peaks = [p["memory"]["peak_gb"] for p in done if p["memory"]["peak_gb"] is not None]
    s["peak_gb"] = max(peaks) if peaks else None
    s["failures"] = [{"pass": p["pass"], "criterion": r["criterion"], "case_num": r["case_num"],
                      "status": r["status"]} for p in done for r in p["rows"] if r["status"] != "ok"]
    full = len(done) == PASSES and all(len(p["rows"]) == len(CASES) for p in done)
    if full:
        pairs = list(zip(done[0]["rows"], done[1]["rows"], strict=True))
        # A case without a complete answer in both passes is not counted as stable
        s["same_verdicts"] = sum(a["complete"] and b["complete"] and a["answers"] == b["answers"]
                                 for a, b in pairs)
        s["same_text"] = sum(a["raw"] is not None and a["raw"] == b["raw"] for a, b in pairs)
    if s["rejected"]:
        s["decision"], s["why"] = "écarter", [s["rejected"]]
        return s
    if not full:
        s["decision"], s["why"] = "incomplet", ["les deux passages ne sont pas terminés"]
        return s
    checks = {
        f"JSON lisible {s['json']}/20": level(s["json"]),
        f"réponses complètes {s['complete']}/20": level(s["complete"]),
        f"médiane {s['median_s']} s": "garder" if s["median_s"] <= KEEP_MEDIAN_S
        else "réserve" if s["median_s"] <= RESERVE_MEDIAN_S else "écarter",
        f"mémoire {s['peak_gb']} Go": "réserve" if s["peak_gb"] is None
        else "garder" if s["peak_gb"] <= MAX_MEM_GB else "écarter",
        f"verdicts identiques {s['same_verdicts']}/10": "garder" if s["same_verdicts"] == len(CASES) else "réserve",
    }
    for d in ("écarter", "réserve"):
        if d in checks.values():
            s["decision"], s["why"] = d, [k for k, v in checks.items() if v == d]
            return s
    s["decision"], s["why"] = "garder", ["tous les seuils sont atteints"]
    return s


def cmd_report(args: argparse.Namespace) -> None:
    rows = [summarise(args.out, slug) for slug in MODELS]
    save_json(args.out / "summary.json", rows)
    v = lambda s, k, suffix="": "n.d." if s.get(k) is None else f"{s[k]}{suffix}"
    label = {"garder": "Garder", "réserve": "Garder avec réserve", "écarter": "Écarter",
             "incomplet": "Incomplet"}
    head = "| | " + " | ".join(s["slug"] for s in rows) + " |\n|---|" + "---|" * len(rows)
    lines = [
        ("Recommandation", [f"**{label[s['decision']]}**" for s in rows]),
        ("Motif", ["; ".join(s["why"]).replace("|", "/").replace("\n", " ") for s in rows]),
        ("JSON lisible", [f"{s['json']}/{s['n']}" if s["n"] else "n.d." for s in rows]),
        ("Quatre réponses présentes", [f"{s['complete']}/{s['n']}" if s["n"] else "n.d." for s in rows]),
        ("Durée médiane par cas", [v(s, "median_s", " s") for s in rows]),
        ("Durée maximale", [v(s, "max_s", " s") for s in rows]),
        ("Mémoire maximale", [v(s, "peak_gb", " Go") for s in rows]),
        ("Verdicts identiques (2 passages)", [v(s, "same_verdicts", "/10") for s in rows]),
        ("Textes identiques (2 passages)", [v(s, "same_text", "/10") for s in rows]),
        ("Réponses de plus de 400 tokens", [v(s, "over_400") for s in rows]),
        ("`think: false` respecté (contrôle direct)", [v(s, "think_off") for s in rows]),
        ("Réponses où un raisonnement est visible ou soupçonné", [v(s, "thinking") for s in rows]),
        ("JSON lu par une forme tolérée", [v(s, "fallbacks") for s in rows]),
        ("Appels coupés à 300 s", [v(s, "timeouts") for s in rows]),
        ("Quantification", [s["model"].get("quantization") or "n.d." for s in rows]),
        ("Manifeste", [f"`{s['model']['digest'][:12]}`" if s["model"].get("digest") else "n.d." for s in rows]),
    ]
    fails = [f"- {s['slug']}, passage {f['pass']} : {f['criterion']} n° {f['case_num']} ({f['status']})"
             for s in rows for f in s.get("failures", [])]
    text = (
        "# Essai technique de juges candidats\n\n"
        f"Produit le {now()[:10]}. Ollama {OLLAMA_VERSION}, {NUM_THREAD} threads, contexte {NUM_CTX}, "
        "température 0, `think: false`, prompt checklist inchangé, une tentative par cas.\n\n"
        "**L'accord avec la vérité terrain n'a pas été calculé.** Ce tableau ne dit rien de la "
        "justesse des juges et ne doit pas servir à les classer.\n\n"
        + head + "\n" + "\n".join(f"| {k} | " + " | ".join(vals) + " |" for k, vals in lines)
        + "\n\n## Échecs\n\n" + ("\n".join(fails) if fails else "Aucun.")
        + "\n\n## Limites\n\n"
        "- Dix cas seulement : même 10 réussites sur 10 restent compatibles avec un taux d'échec réel de 26 %.\n"
        "- Le premier cas de chaque passage inclut le chargement du modèle.\n"
        "- La mémoire est relevée toutes les 2 s : un pic plus bref peut manquer.\n"
        "- Un run complet demande un accord séparé.\n")
    (args.out / "report.md").write_text(text, encoding="utf-8")
    print(text)


# ── Inside the runner container ──────────────────────────────────────────────


def inner_load(slug: str) -> None:
    tag, base = MODELS[slug], os.environ.get("TRIAL_OLLAMA", f"http://{OLLAMA}:11434")
    dest = Path(os.environ.get("TRIAL_WORK", "/work")) / f"load_{slug}.json"
    dest.unlink(missing_ok=True)

    def call(path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body else None,
                                     headers={"Content-Type": "application/json"})
        try:
            return json.loads(urllib.request.urlopen(req, timeout=900).read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(e.read().decode(errors="replace")[:500]) from None

    if call("/api/version")["version"] != OLLAMA_VERSION:
        sys.exit("unexpected Ollama version")
    try:
        t0 = time.monotonic()
        call("/api/generate", {"model": tag, "stream": False,
                               "options": {"num_ctx": NUM_CTX, "num_thread": NUM_THREAD}})
        load_s = round(time.monotonic() - t0, 1)
        show = call("/api/show", {"model": tag})
        listed = {m["name"]: m for m in call("/api/tags")["models"]}
        # LiteLLM 1.82.1 drops Ollama's separate "thinking" field: check once, directly,
        # that think=false is respected (the server is restarted before the measured passes)
        probe = call("/api/generate", {
            "model": tag, "stream": False, "think": False, "prompt": "Is 7 a prime number? Answer yes or no.",
            "options": {"num_ctx": NUM_CTX, "num_thread": NUM_THREAD, "temperature": 0, "num_predict": 64}})
        thinks = bool((probe.get("thinking") or "").strip()) or "<think>" in probe.get("response", "")
        ps = next(m for m in call("/api/ps")["models"] if m["name"] == tag)
        info = {"tag": tag, "digest": listed[tag]["digest"].removeprefix("sha256:"),
                "load_s": load_s, "thinks_despite_false": thinks, "ollama_version": OLLAMA_VERSION,
                "quantization": show["details"].get("quantization_level"),
                "parameters": show["details"].get("parameter_size"),
                "architecture": show.get("model_info", {}).get("general.architecture"),
                "capabilities": show.get("capabilities"),
                "ollama_size_gb": round(ps["size"] / GB, 2), "size_vram": ps.get("size_vram"),
                "context_length": ps.get("context_length")}
    except RuntimeError as e:
        info = {"tag": tag, "error": str(e)}
    save_json(dest, info)


def inner_calls(slug: str, pass_n: int) -> None:
    import asyncio
    from dataclasses import fields

    import httpx
    from govllm import CRITERIA, Judge
    from govllm.client import ChatResponse, encode_body
    from govllm.prompts import CHECKLIST_SYSTEM_PROMPT, build_checklist_prompt
    from govllm.quirks import ModelQuirks

    work = Path(os.environ.get("TRIAL_WORK", "/work"))
    url = os.environ.get("TRIAL_LITELLM", f"http://{LITELLM}:4000")
    model = f"ollama/{MODELS[slug]}"
    cases = load_json(work / "cases.json")
    if any("expected" in c for c in cases):
        sys.exit("cases.json holds expected answers: refusing to run")

    class TrialQuirks(ModelQuirks):
        """think=false for every candidate, no max_tokens (what qwen3 gets today), and no
        "/no_think" suffix: the prompt stays unchanged. model_quirks.json is not modified."""

        def no_think_suffix(self, judge_model: str) -> str:
            return ""

        def checklist_params(self, judge_model: str) -> dict:
            return {"temperature": 0.0, "think": False}

    base = ModelQuirks.default()
    quirks = TrialQuirks(**{f.name: getattr(base, f.name) for f in fields(base)})
    seen: dict = {}

    class RecordingClient:
        """Same request bytes as govllm's client; also keeps the token counts."""

        def __init__(self, http: httpx.AsyncClient) -> None:
            self.http = http

        async def chat(self, model, messages, params, timeout):
            seen.clear()
            seen["messages"] = [dict(m) for m in messages]
            t0 = time.monotonic()
            ms = lambda: int((time.monotonic() - t0) * 1000)
            try:
                r = await self.http.post(
                    f"{url}/chat/completions", content=encode_body(model, messages, params),
                    headers={"Content-Type": "application/json", "Authorization": "Bearer sk-trial"},
                    timeout=timeout)
                if r.status_code != 200:
                    return ChatResponse(None, f"HTTP {r.status_code}: {r.text[:500]}", ms())
                data = r.json()
                seen["usage"], choice = data.get("usage") or {}, data["choices"][0]
                seen["finish"] = choice.get("finish_reason")
                seen["thinking"] = choice["message"].get("reasoning_content") or ""
                return ChatResponse(choice["message"].get("content"), None, ms())
            except Exception as e:  # reported, never raised
                return ChatResponse(None, f"{type(e).__name__}: {e}", ms())

    async def main() -> None:
        async with httpx.AsyncClient() as http:
            for _ in range(180):  # LiteLLM starts slowly
                try:
                    if (await http.get(f"{url}/health/liveliness", timeout=5)).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(1)
            else:
                sys.exit("LiteLLM does not answer")
            judge = Judge(model, RecordingClient(http), quirks=quirks,
                          checklist_timeout=CALL_TIMEOUT_S + 15)
            readable = 0
            with (work / f"{slug}_pass{pass_n}.jsonl").open("w", encoding="utf-8") as f:
                for i, c in enumerate(cases, 1):
                    crit = CRITERIA[c["criterion"]]
                    res = await judge.checklist(crit, c["prompt"], c["response"], max_retries=0)
                    sent = [m["content"] for m in seen["messages"]]
                    if sent != [CHECKLIST_SYSTEM_PROMPT,
                                build_checklist_prompt(crit, c["prompt"], c["response"])]:
                        sys.exit("the prompt sent is not govllm's prompt")
                    raw = res.raw_response
                    inline = re.search(r"<think>(.*?)(</think>|$)", raw or "", re.S)
                    row = {
                        "criterion": c["criterion"], "case_num": c["case_num"],
                        "language": c["language"], "status": res.status,
                        "json": res.status not in ("call_error", "json_error"),
                        "complete": res.status == "ok", "parse_fallback": res.parse_fallback,
                        "answers": res.answers, "seconds": round(res.latency_ms / 1000, 2),
                        "prompt_tokens": seen.get("usage", {}).get("prompt_tokens"),
                        "completion_tokens": seen.get("usage", {}).get("completion_tokens"),
                        "finish_reason": seen.get("finish"),
                        "thinking_chars": len(seen.get("thinking", "").strip())
                        + (len(inline[1].strip()) if inline else 0),
                        # Far more tokens than visible text: reasoning dropped by LiteLLM
                        "hidden_tokens": (seen.get("usage", {}).get("completion_tokens") or 0)
                        > 30 + len(raw or "") / 1.5 if res.status != "call_error" else False,
                        "prompt_sha256": res.fingerprint.prompt_sha256, "raw": raw}
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()
                    readable += row["json"]
                    print(f"  {i:2}/10 {c['criterion']:16} n°{c['case_num']:<2} {res.status:11} "
                          f"{row['seconds']:6.1f} s", flush=True)
                    if pass_n == 1 and i == EARLY_STOP_CASES and readable == 0:
                        print("  no readable JSON on the first cases: early stop", flush=True)
                        return
                    if res.status == "call_error":
                        await asyncio.sleep(10)  # let Ollama drop the cancelled request

    asyncio.run(main())


# ── CLI ──────────────────────────────────────────────────────────────────────

COMMANDS = {
    "preflight": cmd_preflight, "stop-services": cmd_stop_services, "download": cmd_download,
    "backup": cmd_backup, "up": cmd_up, "load": cmd_load, "run": cmd_run, "report": cmd_report,
    "down": cmd_down, "start-services": cmd_start_services, "purge-models": cmd_purge,
}


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if sys.argv[1:2] == ["_load"]:
        return inner_load(sys.argv[2])
    if sys.argv[1:2] == ["_calls"]:
        return inner_calls(sys.argv[2], int(sys.argv[3]))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=COMMANDS)
    ap.add_argument("--out", type=Path, required=True, help="results directory, outside the repository")
    ap.add_argument("--approved", action="store_true", help="the author agreed to THIS action in the chat")
    ap.add_argument("--settle", type=int, default=20, help=argparse.SUPPRESS)
    args = ap.parse_args()
    args.out = args.out.resolve()
    if args.out == ROOT or ROOT in args.out.parents:
        die("--out must be outside the repository")
    args.out.mkdir(parents=True, exist_ok=True)
    COMMANDS[args.command](args)


if __name__ == "__main__":
    main()
