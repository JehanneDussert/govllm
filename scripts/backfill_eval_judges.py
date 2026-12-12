#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""
Fill in eval_results.judges for rows written before the column existed.

The judge is recovered per trace_id, as in mark_self_judged.py, from:
  1. the benchmark result files (docs/benchmark/results/{gen}_{judge}.json), which carry
     the trace_id of every scored entry and the judge's model id;
  2. otherwise, the Langfuse trace metadata (`judge_model`, written by eval_runner).
Rows whose judge cannot be recovered stay NULL (unknown): once aggregate_judges is set,
they no longer count in the aggregates. Only rows with judges IS NULL are touched.

Dry run by default (prints counts); --apply writes. Afterwards, rebuild the cache so that
cached entries carry their judges:
    docker exec -w /app evaluation python scripts/backfill_matrix_cache.py
(or restart the evaluation service, which rebuilds the cache at startup).

Run on the host, from the repository root (needs Docker and the langfuse-db container):
    python scripts/backfill_eval_judges.py            # dry run
    python scripts/backfill_eval_judges.py --apply
    python scripts/backfill_eval_judges.py --container pg-restore-test --user postgres   # rehearsal
"""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

RESULTS = Path("docs/benchmark/results")
# ON_ERROR_STOP: an SQL error (e.g. the judges column not migrated yet) fails the run
# instead of returning no rows.
DB = ["docker", "exec", "-i", "langfuse-db", "psql", "-U", "langfuse", "-d", "langfuse", "-At", "-F", "\t",
      "-v", "ON_ERROR_STOP=1"]


def psql(sql: str) -> list[list[str]]:
    out = subprocess.run(DB, input=sql, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return [line.split("\t") for line in out.strip().splitlines() if line]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write the judges (default: dry run)")
    ap.add_argument("--container", default="langfuse-db", help="PostgreSQL container (e.g. a throwaway restore)")
    ap.add_argument("--user", default="langfuse")
    args = ap.parse_args()
    DB[3], DB[6] = args.container, args.user

    bench_judge: dict[str, str] = {}
    for f in sorted(RESULTS.glob("*.json")):
        if f.name.endswith(".partial.json"):
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        for r in d["results"]:
            if r.get("trace_id"):
                bench_judge[r["trace_id"]] = d["judge_model"]

    has_col = psql("SELECT 1 FROM information_schema.columns WHERE table_schema = 'govllm' "
                   "AND table_name = 'eval_results' AND column_name = 'judges';")
    if not has_col:
        raise SystemExit("eval_results.judges does not exist yet: deploy first (the evaluation "
                         "service applies migrations.sql at startup), then run this script.")
    rows = psql(
        "SELECT e.id, e.trace_id, coalesce(t.metadata->>'judge_model', '') "
        "FROM govllm.eval_results e LEFT JOIN public.traces t ON t.id = e.trace_id "
        "WHERE e.judges IS NULL;"
    )
    found: dict[str, str] = {}
    sources, conflicts = Counter(), 0
    for row_id, trace_id, lf_judge in rows:
        judge = bench_judge.get(trace_id)
        if judge and lf_judge and lf_judge != judge:
            conflicts += 1
        if judge:
            sources["benchmark file"] += 1
        elif lf_judge:
            judge = lf_judge
            sources["langfuse metadata"] += 1
        if judge:
            found[row_id] = judge

    print(f"rows with judges IS NULL: {len(rows)}")
    print(f"judge recovered: {len(found)} {dict(sources)}; unknown: {len(rows) - len(found)}; "
          f"source conflicts (benchmark file kept): {conflicts}")
    print("per judge:", dict(sorted(Counter(found.values()).items())))
    if not args.apply:
        print("dry run: nothing written (use --apply)")
        return
    if not found:
        return
    values = ",\n".join(f"('{i}'::uuid, '{j}')" for i, j in found.items())
    res = psql(
        f"UPDATE govllm.eval_results e SET judges = ARRAY[v.judge] FROM (VALUES\n{values}\n) AS v(id, judge) "
        "WHERE e.id = v.id AND e.judges IS NULL;"
    )
    print(f"updated: {res} — now rebuild the cache (restart evaluation, or backfill_matrix_cache.py)")


if __name__ == "__main__":
    main()
