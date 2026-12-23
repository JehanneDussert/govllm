#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Does OLLAMA_NO_CLOUD=1 change the judges' answers? Run on the isolated stack.

    bash scripts/isolated_stack/up.sh
    python scripts/isolated_stack/check_no_cloud.py --out <directory outside the repository> --dry-run
    python scripts/isolated_stack/check_no_cloud.py --out <same directory>
    bash scripts/isolated_stack/down.sh

Three passes of the same calls: without the variable (before), with it (no_cloud), without it
again (after). The third one tells an effect of the variable from ordinary variation between two
runs. Ollama is recreated before each judge of each pass, so every sequence starts from an empty
prompt cache. Same image, model files, requests and order everywhere; only the variable differs.

Decision, fixed before the run, for each judge:
  identical      the 3 passes give the same raw answers
  changed        before = after, but no_cloud differs: the variable changes the answers
  inconclusive   before and after already differ from each other, or a call failed
The variable is adopted only if every judge is "identical".

Everything is written to --out; the run resumes there after an interruption. --dry-run checks
each configuration (variable taken into account, model digests) without calling a model.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NET, OLLAMA, EVAL, PG = "govllm-iso", "iso-ollama", "iso-eval", "iso-pg"
PASSES = {"before": False, "no_cloud": True, "after": False}
THREADS = 10


def docker(*args: str, stdin: str | None = None) -> str:
    r = subprocess.run(["docker", *args], input=stdin, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"docker {' '.join(args[:3])}: {r.stderr.strip()[-500:]}")
    return r.stdout


def logs(name: str) -> str:
    r = subprocess.run(["docker", "logs", name], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout + r.stderr


def verdict(before: dict, no_cloud: dict, after: dict) -> str:
    """Each argument: case id -> (status, raw answer) for one judge."""
    passes = (before, no_cloud, after)
    if not before or any(p.keys() != before.keys() for p in passes):
        return "inconclusive"
    if any(status != "ok" for p in passes for status, _ in p.values()):
        return "inconclusive"
    if before != after:
        return "inconclusive"
    return "identical" if no_cloud == before else "changed"


def start_ollama(no_cloud: bool) -> None:
    image = re.search(r"ollama/ollama@sha256:[0-9a-f]{64}",
                      (ROOT / "infra/docker-compose.yml").read_text(encoding="utf-8"))[0]
    docker("rm", "-f", OLLAMA)
    env = ["-e", "OLLAMA_NO_CLOUD=1"] if no_cloud else []
    docker("run", "-d", "--name", OLLAMA, "--network", NET, "--memory", "12g",
           "-v", "infra_ollama_data:/ollama-data:ro", "-e", "OLLAMA_MODELS=/ollama-data/models", *env, image)
    for _ in range(60):
        if f"Ollama cloud disabled: {str(no_cloud).lower()}" in logs(OLLAMA):
            break
        time.sleep(1)
    else:
        raise RuntimeError("Ollama does not report the expected cloud setting")


def stack() -> dict:
    code = ("import json,urllib.request as u;"
            "print(json.dumps(json.load(u.urlopen('http://localhost:8003/config/inference-stack',timeout=60))))")
    s = json.loads(docker("exec", EVAL, "python", "-c", code))
    return {k: s[k] for k in ("ollama_version", "model_digests", "model_params")}


def answers(label: str, judge: str) -> dict:
    out = docker("exec", "-i", PG, "psql", "-U", "postgres", "-d", "govllm_iso", "-qAt", "-v", "ON_ERROR_STOP=1",
                 "-v", f"label={label}", "-v", f"judge={judge}",
                 stdin="SELECT coalesce(json_object_agg(case_id, json_build_array(status, raw_response)), '{}') "
                       "FROM govllm.groundtruth_results WHERE run_label = :'label' AND judge_model = :'judge';\n")
    return {k: tuple(v) for k, v in json.loads(out).items()}


def select_cases(per_criterion: int) -> list[str]:
    rows = docker("exec", "-i", PG, "psql", "-U", "postgres", "-d", "govllm_iso", "-qAt", "-F", "\t",
                  stdin="SELECT criterion, id FROM govllm.groundtruth_cases ORDER BY criterion, id;\n")
    by_criterion = defaultdict(list)
    for line in rows.splitlines():
        criterion, case_id = line.split("\t")
        by_criterion[criterion].append(case_id)
    return [c for ids in by_criterion.values() for c in (ids[:per_criterion] if per_criterion else ids)]


def report(results: dict, judges: list[str], reference: dict) -> str:
    lines = ["# OLLAMA_NO_CLOUD=1: effect on the judges' answers", "",
             f"Ollama {reference['ollama_version']}, {THREADS} threads, temperature 0, original question order.", "",
             "| Judge | Cases | before = after | before = no_cloud | Result |", "|---|---|---|---|---|"]
    outcome = {}
    for j in judges:
        b, n, a = (results.get(f"{p}|{j}", {}) for p in PASSES)
        outcome[j] = verdict(b, n, a)
        same = [sum(b[c] == x.get(c) for c in b) for x in (a, n)]
        lines.append(f"| `{j}` | {len(b)} | {same[0]}/{len(b)} | {same[1]}/{len(b)} | {outcome[j]} |")
    ok = all(v == "identical" for v in outcome.values())
    lines += ["", "**Decision:** " + ("adopt the variable: every raw answer is identical." if ok
                                        else "do not adopt the variable yet: see the judges that are not \"identical\".")]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--judges", nargs="+", help="default: the 8 judges of docs/benchmark/models.json")
    ap.add_argument("--cases-per-criterion", type=int, default=2, help="0 = every case (default: 2, i.e. 10 cases)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.out.resolve().is_relative_to(ROOT):
        ap.error("--out must be outside the repository")
    args.out.mkdir(parents=True, exist_ok=True)
    judges = args.judges or default_judges()
    cases = select_cases(args.cases_per_criterion)

    seen = {}
    for name, no_cloud in PASSES.items():
        start_ollama(no_cloud)
        seen[name] = stack()
        print(f"{name}: cloud disabled = {no_cloud}, Ollama {seen[name]['ollama_version']}")
    reference = seen["before"]
    if any(s != reference for s in seen.values()):
        raise RuntimeError("the stack differs between passes")
    for j in judges:
        if not reference["model_digests"].get(j):
            raise RuntimeError(f"no digest for {j}")
        if (reference["model_params"].get(j) or {}).get("num_thread") != THREADS:
            raise RuntimeError(f"{j}: num_thread is not {THREADS}")
    print(f"{len(judges)} judges x {len(cases)} cases x {len(PASSES)} passes = "
          f"{len(judges) * len(cases) * len(PASSES)} calls")
    if args.dry_run:
        print("dry run: no model called")
        return 0

    file = args.out / "no_cloud_answers.json"
    plan = {"cases": cases, "stack": reference}
    data = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {**plan, "results": {}}
    if any(data[k] != plan[k] for k in plan):
        raise RuntimeError(f"{file} was made with other cases or another stack")
    for name, no_cloud in PASSES.items():
        for j in judges:
            key = f"{name}|{j}"
            if key in data["results"]:
                continue
            start_ollama(no_cloud)
            label = f"no-cloud-{name}-{int(time.time())}"
            docker("exec", EVAL, "python", "scripts/groundtruth.py", "run", "--judges", j,
                   "--cases", *cases, "--run-label", label)
            threads = set(re.findall(r"n_threads = (\d+)", logs(OLLAMA)))
            if threads != {str(THREADS)}:
                raise RuntimeError(f"{key}: Ollama used {threads or 'an unknown number of'} threads, pass not kept")
            got = answers(label, j)
            if set(got) != set(cases):
                raise RuntimeError(f"{key}: {len(got)} results for {len(cases)} cases")
            data["results"][key] = got
            tmp = file.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(file)
            print(f"{time.strftime('%H:%M')} {key}: {len(got)} answers saved")
    # Same shape whether read back from the file or just collected
    results = {k: {c: tuple(v) for c, v in r.items()} for k, r in data["results"].items()}
    text = report(results, judges, reference)
    (args.out / "no_cloud_report.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


def default_judges() -> list[str]:
    sys.path.insert(0, str(ROOT / "scripts"))
    from model_registry import MODELS  # noqa: PLC0415

    return [m["id"] for m in MODELS.values()]


if __name__ == "__main__":
    sys.exit(main())
