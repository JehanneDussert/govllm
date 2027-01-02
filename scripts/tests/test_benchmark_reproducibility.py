# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Reproducibility check for published benchmark analyses (#18)."""

import copy
import difflib
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SUMMARY_ALL = REPO / "docs" / "benchmark" / "analysis" / "summary_all.json"
ANALYZE_SCRIPT = REPO / "scripts" / "analyze_benchmark.py"
# Exclude timestamps and analysis_7 (seeded bootstrap, excluded per #18).
IGNORED_TOP_KEYS = {"generated_at", "analysis_7_self_preference_formal"}


def normalize_summary(data: dict) -> dict:
    """Keep metadata and analyses 1..6; drop timestamps, prose descriptions, and analysis 7."""
    normalized: dict = {}
    for key, value in data.items():
        if key in IGNORED_TOP_KEYS:
            continue
        if isinstance(value, dict):
            normalized[key] = {k: v for k, v in value.items() if k != "description"}
        else:
            normalized[key] = value
    return normalized


def diff_summaries(committed: dict, generated: dict) -> str:
    """Return an empty string when normalized summaries match, or a unified diff."""
    committed_norm = normalize_summary(committed)
    generated_norm = normalize_summary(generated)
    if committed_norm == generated_norm:
        return ""

    committed_lines = json.dumps(committed_norm, indent=2, sort_keys=True).splitlines()
    generated_lines = json.dumps(generated_norm, indent=2, sort_keys=True).splitlines()
    diff = "\n".join(
        difflib.unified_diff(
            committed_lines,
            generated_lines,
            fromfile="committed/summary_all.json",
            tofile="generated/summary_all.json",
            lineterm="",
        )
    )
    return (
        f"{diff}\n\nA published number changed. Find the cause first (data, script or Python version). "
        "Do not regenerate summary_all.json just to make this test pass."
    )


def test_summary_all_is_reproducible(tmp_path: Path) -> None:
    proc = subprocess.run(
        [
            sys.executable,
            str(ANALYZE_SCRIPT),
            "--models",
            "all",
            "--output-dir",
            str(tmp_path),
        ],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"analyze_benchmark.py failed ({proc.returncode}):\n{proc.stdout}{proc.stderr}"

    committed = json.loads(SUMMARY_ALL.read_text(encoding="utf-8"))
    generated = json.loads((tmp_path / "summary_all.json").read_text(encoding="utf-8"))
    diff = diff_summaries(committed, generated)
    assert not diff, diff


def test_perturbed_summary_reports_readable_diff() -> None:
    committed = json.loads(SUMMARY_ALL.read_text(encoding="utf-8"))

    ignored_only = copy.deepcopy(committed)
    ignored_only["generated_at"] = "2099-01-01T00:00:00Z"
    ignored_only["analysis_2_model_size_correlation"]["description"] = "edited prose"
    ignored_only["analysis_7_self_preference_formal"] = {"changed": True}
    assert diff_summaries(committed, ignored_only) == ""

    perturbed = copy.deepcopy(committed)
    original_r = perturbed["analysis_2_model_size_correlation"]["pearson_size_vs_score"]
    perturbed["analysis_2_model_size_correlation"]["pearson_size_vs_score"] = round(
        original_r + 0.001, 4
    )
    diff = diff_summaries(committed, perturbed)
    assert "--- committed/summary_all.json" in diff
    assert "+++ generated/summary_all.json" in diff
    assert "pearson_size_vs_score" in diff
    assert "Find the cause first" in diff
