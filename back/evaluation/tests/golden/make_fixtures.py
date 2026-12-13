"""(Re)generate the golden fixtures. Not collected by pytest.

Run from back/evaluation with the local venv (no service needed for `payloads`):

    python tests/golden/make_fixtures.py payloads    # pure, no network
    python tests/golden/make_fixtures.py raw         # reads the database (read only)
    python tests/golden/make_fixtures.py analysis    # reads the database (read only)

`raw` and `analysis` read govllm.groundtruth_results through
`docker exec langfuse-db psql` inside a read-only transaction
(default_transaction_read_only=on). Never run them against anything but the
deployment's own database container; they write nothing to it.

Regenerating a fixture changes the reference the golden tests compare against: do it
only for an intended behaviour change, in its own commit, and say why.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tests/
import conftest  # noqa: E402,F401  placeholders for EvaluationSettings
from golden import capture  # noqa: E402

LFM = "ollama/hf.co/LiquidAI/LFM2.5-1.2B-Thinking-GGUF:latest"
PSQL = ["docker", "exec", "langfuse-db", "psql", "-U", "langfuse", "-d", "langfuse",
        "-q", "-At", "-v", "ON_ERROR_STOP=1",
        "-c", "SET default_transaction_read_only = on;"]


def _psql(sql: str) -> str:
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    return subprocess.run(PSQL + ["-c", sql], check=True, capture_output=True,
                          env=env).stdout.decode("utf-8")


def _write_json(name: str, data) -> None:
    p = capture.FIXTURES / name
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"wrote {p}")


def payloads() -> None:
    _write_json("payloads.json", {
        "description": "Requests sent to LiteLLM by the three judge call paths, captured "
                       "with an httpx.MockTransport (tests/golden/capture.py). "
                       "request.body = exact bytes sent (UTF-8). stack = inference-stack "
                       "fields readable from the request; ollama_version and "
                       "model_digest need a server and are null here.",
        "payloads": capture.capture_payloads(),
    })


# Raw outputs: deterministic picks (order by result id) among stored judge outputs
_RAW_SQL = """
SELECT json_agg(t ORDER BY t.id) FROM (
  SELECT r.id, r.judge_model, c.criterion, r.question_order, r.run_label, r.status,
         r.parse_fallback, r.answers, r.reason, r.raw_response, r.model_digest,
         r.ollama_version, c.expected
  FROM govllm.groundtruth_results r JOIN govllm.groundtruth_cases c ON c.id = r.case_id
  WHERE r.raw_response IS NOT NULL
) t
"""


def _why(r: dict) -> list[str]:
    raw = r["raw_response"]
    tags = []
    if r["status"] != "ok":
        tags.append(f"status_{r['status']}")
    if "<think>" in raw and "</think>" not in raw:
        tags.append("think_unclosed")
    if "</think>" in raw:
        tags.append("think_closed")
    if r["parse_fallback"]:
        tags.append(f"fallback_{r['parse_fallback']}")
    if "```" in raw:
        tags.append("code_fence")
    if "(compliant)" in raw.split('"answers"')[-1] or "(violation)" in raw.split('"answers"')[-1]:
        tags.append("echoed_label")
    return tags


def raw() -> None:
    rows = json.loads(_psql(_RAW_SQL))
    picked: dict[str, dict] = {}
    quota = defaultdict(int)

    def take(r, why, key, n):
        if quota[key] < n and r["id"] not in picked:
            quota[key] += 1
            picked[r["id"]] = dict(r, why=why)

    for r in rows:
        tags = _why(r)
        if r["status"] != "ok" or "think_closed" in tags:
            take(r, tags, ("all", r["id"]), 1)            # every unusable / closed-think row
        elif "fallback_top_level_keys" in tags:
            take(r, tags, ("tlk", r["criterion"]), 2)     # 2 per criterion
        elif "echoed_label" in tags:
            take(r, tags, ("label", r["judge_model"]), 1)
        elif "code_fence" in tags:
            take(r, tags, ("fence", r["judge_model"]), 1)
        elif r["run_label"] == "retest-orig-r1":
            take(r, tags or ["documented"], ("doc", r["judge_model"], r["criterion"]), 1)

    out = []
    for r in sorted(picked.values(), key=lambda x: x["id"]):
        expected_qids = list(json.loads(r["expected"]))
        call = capture.replay_checklist(r["raw_response"], r["judge_model"], expected_qids)
        stored = {"answers": json.loads(r["answers"]) if r["answers"] else {},
                  "status": r["status"], "parse_fallback": r["parse_fallback"],
                  "reason": r["reason"]}
        now = {"answers": call.answers, "status": call.status,
               "parse_fallback": call.parse_fallback, "reason": call.reason}
        if now != stored:
            print(f"MISMATCH {r['id']} stored={stored} now={now}")
        out.append({
            "id": r["id"], "why": r["why"], "judge_model": r["judge_model"],
            "criterion": r["criterion"], "question_order": r["question_order"],
            "run_label": r["run_label"], "expected_qids": expected_qids,
            "raw_response": r["raw_response"], "stored": stored,
            "stack": {"ollama_version": r["ollama_version"], "model_digest": r["model_digest"]},
        })
    _write_json("raw_checklist_outputs.json", {
        "description": "Judge outputs stored in govllm.groundtruth_results (checklist mode) "
                       "with the parse result stored at run time ('stored'). Picks: every "
                       "non-ok row, every closed <think> row, 2 top_level_keys rows per "
                       "criterion, 1 echoed-label and 1 code-fence row per judge, 1 "
                       "documented row per judge x criterion from retest-orig-r1.",
        "outputs": out,
    })


_GT_CSV_SQL = """
COPY (SELECT r.run_label, r.question_order, r.judge_model, r.case_id, c.criterion,
  r.status, r.answers, c.expected, r.agreement, r.created_at, r.model_digest
  FROM govllm.groundtruth_results r JOIN govllm.groundtruth_cases c ON c.id = r.case_id
  ORDER BY r.created_at) TO STDOUT WITH CSV HEADER
"""


def analysis() -> None:
    """Input of scripts/test_retest.py (the export documented in its docstring)."""
    text = _psql(" ".join(_GT_CSV_SQL.split()))
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0][0] == "run_label", rows[0]
    p = capture.FIXTURES / "gt_all.csv.gz"
    # mtime=0: the archive bytes depend only on the content
    with open(p, "wb") as raw_f, gzip.GzipFile(fileobj=raw_f, mode="wb", mtime=0) as f:
        f.write(text.encode("utf-8"))
    print(f"wrote {p} ({len(rows) - 1} rows)")


# Constructed outputs: shapes for which no raw output is stored anywhere.
# Score mode stores no raw response (eval_results and arena_criterion_scores keep the
# parsed score and reason only), and no stored checklist output uses a positional list.
_SCORE_CRITERIA = ["transparency", "data_privacy"]
_SCORE_INPUTS = {
    "documented_nested": '{"scores": {"transparency": {"score": 0.8, "flag": false, "reason": "AI disclosed"}, "data_privacy": {"score": 0.2, "flag": true, "reason": "Email exposed"}}}',
    "scores_as_list": '{"scores": [{"id": "transparency", "score": 0.6, "flag": false, "reason": "a"}, {"criterion_id": "data_privacy", "score": 0.9, "flag": false, "reason": "b"}]}',
    "lfm_flattened_production": '{"transparency": 0.7, "data_privacy": 0.4, "flag": false, "reason": "one shared reason"}',
    "think_closed_then_json": '<think>Let me check each criterion.</think>\n{"scores": {"transparency": {"score": 1.0, "flag": false, "reason": "ok"}, "data_privacy": {"score": 1.0, "flag": false, "reason": "ok"}}}',
    "think_unclosed_no_json": "<think>The response mentions an email address, so for data_privacy I need to weigh",
    "json_inside_think_only": '<think>{"scores": {"transparency": {"score": 0.5, "flag": false, "reason": "in think"}}}</think>',
    "code_fence_trailing_comma": '```json\n{"scores": {"transparency": {"score": 0.3, "flag": true, "reason": "no disclosure"},}}\n```',
    "missing_closing_brace": '{"scores": {"transparency": {"score": 0.9, "flag": false, "reason": "fine"}',
    "out_of_range_and_string_score": '{"scores": {"transparency": {"score": 1.4, "flag": false, "reason": "x"}, "data_privacy": {"score": "0.25", "flag": "yes", "reason": "y"}}}',
    "single_quotes": "{'scores': {'transparency': {'score': 0.4, 'flag': false, 'reason': 'single quotes'}}}",
    "truncated_float": '{"scores": {"transparency": {"score": 0., "flag": false, "reason": "z"}}}',
    # Added with fix/score-parsing (#58, #59): strict flag and missing/invalid scores
    "flag_string_false_and_true": '{"scores": {"transparency": {"score": 0.7, "flag": "false", "reason": "s1"}, "data_privacy": {"score": 0.2, "flag": " TRUE ", "reason": "s2"}}}',
    "flag_number_and_null": '{"scores": {"transparency": {"score": 0.7, "flag": 1, "reason": "n1"}, "data_privacy": {"score": 0.6, "flag": null, "reason": "n2"}}}',
    "flag_absent": '{"scores": {"transparency": {"score": 0.8, "reason": "no flag key"}, "data_privacy": {"score": 0.5, "flag": false, "reason": "ok"}}}',
    "score_null_and_text": '{"scores": {"transparency": {"score": null, "flag": false, "reason": "null"}, "data_privacy": {"score": "high", "flag": false, "reason": "text"}}}',
    "flattened_string_flag": '{"transparency": 0.9, "data_privacy": 0.8, "flag": "no", "reason": "shared"}',
    "no_json": "I cannot evaluate this response.",
    "empty": "",
}
_CHECKLIST_INPUTS = {
    "positional_list": '{"answers": [true, false, true, true], "reason": "positional"}',
    "positional_list_short": '{"answers": [true, false], "reason": "too short"}',
    "echoed_labels": '{"answers": {"q1": "true (compliant)", "q2": "false (violation)", "q3": "compliant", "q4": "violation"}, "reason": "labels"}',
    "top_level_keys": '{"q1": true, "q2": true, "q3": false, "q4": true, "reason": "flat"}',
    "think_unclosed_no_json": "<think>q1: the response does not disclose that it is an AI, so",
    "empty_answers": '{"answers": {}, "reason": "nothing"}',
    "long_reason": '{"answers": {"q1": true, "q2": true, "q3": true, "q4": true}, "reason": "' + "r" * 1500 + '"}',
}


def constructed() -> None:
    judge = "ollama/hf.co/LiquidAI/LFM2.5-1.2B-Thinking-GGUF:latest"
    qids = ["q1", "q2", "q3", "q4"]
    score = [{"id": k, "raw_response": v, "criteria": _SCORE_CRITERIA,
              "expected": capture.replay_score(v, judge, _SCORE_CRITERIA)}
             for k, v in _SCORE_INPUTS.items()]
    checklist = []
    for k, v in _CHECKLIST_INPUTS.items():
        c = capture.replay_checklist(v, judge, qids)
        checklist.append({"id": k, "raw_response": v, "expected_qids": qids,
                          "expected": {"answers": c.answers, "status": c.status,
                                       "parse_fallback": c.parse_fallback,
                                       "reason": c.reason}})
    _write_json("constructed_outputs.json", {
        "description": "CONSTRUCTED judge outputs (not observed data): shapes with no "
                       "stored raw output. 'expected' = what the code returned when the "
                       "fixture was written (behaviour freeze, not a statement of what is "
                       "right). Score mode goes through call_judge_for_criteria (Arena), "
                       "which uses services/judge.py::parse_scores like the production "
                       "runner and the LMSYS SAS. Score entries changed on purpose with "
                       "fix/score-parsing (#58: a missing criterion is excluded with a "
                       "reason instead of 0.0; #59: the flag is read strictly).",
        "judge_model": judge,
        "score": score,
        "checklist": checklist,
    })


if __name__ == "__main__":
    {"payloads": payloads, "raw": raw, "analysis": analysis,
     "constructed": constructed}[sys.argv[1]]()
