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

Decision, fixed before the run. The variable is adopted only if both conditions hold:
  1. The 7 judges that repeat themselves exactly on a fixed stack (five_runs_identical in
     docs/ground_truth/analysis/test_retest.json): identical raw answers in the 3 passes.
  2. ministral-3:8b, which does not: its verdicts (the true/false answers) with the variable
     differ from each pass without it on no more cases than two published runs differ from
     each other on the same cases (VERDICT_LIMIT). Its raw text is not compared: it changes
     from one run to the next on almost every case.
A failed call or a missing judge also means "not adopted". With 10 cases, condition 2 is only a
coarse check: it can miss a small effect on ministral-3:8b.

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
VARIABLE_JUDGE = "ollama/ministral-3:8b"
# Largest number of cases on which the verdicts of two of the five published runs
# (retest-orig-r1 to r5) differ for VARIABLE_JUDGE, by --cases-per-criterion:
# on the 10 cases selected by default, and on all 49.
VERDICT_LIMIT = {2: 2, 0: 5}


def docker(*args: str, stdin: str | None = None) -> str:
    r = subprocess.run(["docker", *args], input=stdin, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"docker {' '.join(args[:3])}: {r.stderr.strip()[-500:]}")
    return r.stdout


def logs(name: str) -> str:
    r = subprocess.run(["docker", "logs", name], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout + r.stderr


def differences(a: dict, b: dict, field: int) -> int:
    return sum(a[c][field] != b[c][field] for c in a)


def outcome(judge: str, before: dict, no_cloud: dict, after: dict, limit: int) -> str:
    """Each pass: case id -> (status, raw answer, verdicts) for one judge."""
    passes = (before, no_cloud, after)
    if not before or any(p.keys() != before.keys() for p in passes):
        return "incomplete"
    if any(r[0] != "ok" for p in passes for r in p.values()):
        return "failed call"
    if judge == VARIABLE_JUDGE:
        worst = max(differences(before, no_cloud, 2), differences(after, no_cloud, 2))
        return "within usual variation" if worst <= limit else "beyond usual variation"
    return "identical" if before == no_cloud == after else "different"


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
                 stdin="SELECT coalesce(json_object_agg(case_id, json_build_array(status, raw_response, answers::json)), '{}') "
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


def report(results: dict, judges: list[str], ollama_version: str, limit: int) -> str:
    rows = {j: [results.get(f"{p}|{j}", {}) for p in PASSES] for j in judges}
    outcomes = {j: outcome(j, *rows[j], limit) for j in judges}

    def line(judge: str, field: int) -> str:
        b, n, a = rows[judge]
        if outcomes[judge] == "incomplete":
            return f"| `{judge}` | | | | incomplete |"
        pairs = " | ".join(str(differences(x, y, field)) for x, y in ((b, a), (b, n), (a, n)))
        return f"| `{judge}` | {pairs} | {outcomes[judge]} |"

    head = ["| Judge | before / after | before / no_cloud | after / no_cloud | Result |", "|---|---|---|---|---|"]
    lines = ["# OLLAMA_NO_CLOUD=1: effect on the judges' answers", "",
             f"Ollama {ollama_version}, {THREADS} threads, temperature 0, original question order.", "",
             "## Repeatable judges: cases whose raw answer differs", "",
             "Required: 0 everywhere.", "", *head, *(line(j, 1) for j in judges if j != VARIABLE_JUDGE)]
    if VARIABLE_JUDGE in judges:
        lines += ["", f"## `{VARIABLE_JUDGE}`, reported separately: cases whose verdicts differ", "",
                  f"Not repeatable on a fixed stack. Required: at most {limit} in each comparison with no_cloud, "
                  "the most seen between two published runs on these cases.", "", *head, line(VARIABLE_JUDGE, 2)]
        if len(rows[VARIABLE_JUDGE][0]) < 49:
            lines += ["", "With so few cases, this is only a coarse check: a small effect can go unnoticed."]
    missing = [j for j in default_judges() if j not in judges]
    adopted = not missing and all(o in ("identical", "within usual variation") for o in outcomes.values())
    lines += ["", "**Decision:** " + ("adopt the variable." if adopted else "do not adopt the variable.")]
    if missing:
        lines += ["", "Judges not run: " + ", ".join(f"`{j}`" for j in missing) + "."]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--judges", nargs="+", help="default: the 8 judges of docs/benchmark/models.json")
    ap.add_argument("--cases-per-criterion", type=int, choices=sorted(VERDICT_LIMIT), default=2,
                    help="0 = every case (default: 2, i.e. 10 cases)")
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
    text = report(results, judges, reference["ollama_version"], VERDICT_LIMIT[args.cases_per_criterion])
    (args.out / "no_cloud_report.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


def default_judges() -> list[str]:
    sys.path.insert(0, str(ROOT / "scripts"))
    from model_registry import MODELS  # noqa: PLC0415

    return [m["id"] for m in MODELS.values()]


if __name__ == "__main__":
    sys.exit(main())
