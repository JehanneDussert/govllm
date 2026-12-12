"""Golden: the reference analyses of docs/ground_truth/analysis/*.json are reproduced
exactly by their scripts from frozen inputs.

- test_retest.json      <- scripts/test_retest.py on fixtures/gt_all.csv.gz (database
                           export, make_fixtures.py analysis)
- groundtruth_stats*.json <- scripts/groundtruth_stats.py on docs/ground_truth/results/

The scripts write to fixed relative paths: each runs in a temporary directory, and the
JSON it writes there is compared with the committed one. Slow (~1 min for test_retest,
10 000 bootstrap draws, as published).
"""

import gzip
import json
import shutil
import subprocess
import sys

import pytest

from golden import capture

REPO = capture.REPO
SCRIPTS = REPO / "scripts"
ANALYSIS = REPO / "docs" / "ground_truth" / "analysis"

pytestmark = pytest.mark.skipif(
    not (SCRIPTS / "test_retest.py").exists(),
    reason="needs the repository checkout (scripts/, docs/), not the container",
)


def _run(script: str, args: list[str], cwd) -> None:
    subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        cwd=cwd, check=True, capture_output=True,
        env={**__import__("os").environ, "PYTHONPATH": str(SCRIPTS), "PYTHONIOENCODING": "utf-8"},
    )


def _load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def test_test_retest_reproduced(tmp_path):
    csv_path = tmp_path / "gt_all.csv"
    csv_path.write_bytes(gzip.decompress((capture.FIXTURES / "gt_all.csv.gz").read_bytes()))
    _run("test_retest.py", [str(csv_path)], tmp_path)
    assert _load(tmp_path / "docs/ground_truth/analysis/test_retest.json") == _load(ANALYSIS / "test_retest.json")


# groundtruth_stats_paper_original.json is a HISTORICAL ARTEFACT of arXiv v1 and is
# kept as published: do not regenerate it (decision of the author, 2026-12-12).
# It was written on 2026-10-16 (0e00c08), before the 2026-10-19 changes to
# groundtruth_stats.py (878c57d: unusable answers recorded instead of dropped;
# 48f88ae: full 8-judge grid with statuses). Re-running the current script gives the
# same point estimates but some different CI bounds. The test is a strict xfail: it
# documents that the file is not reproducible by the current script, and fails
# (XPASS) if the file or the script changes so that it suddenly is.
# The reference figures are those of test_retest.json (reproducible runs).
@pytest.mark.parametrize("args, name", [
    ([], "groundtruth_stats"),
    (["--condition", "original"], "groundtruth_stats_original"),
    (["--models", "paper"], "groundtruth_stats_paper"),
    pytest.param(
        ["--models", "paper", "--condition", "original"], "groundtruth_stats_paper_original",
        marks=pytest.mark.xfail(strict=True, reason=(
            "historical artefact of arXiv v1, kept as published and not regenerated: "
            "written 2026-10-16, before the 2026-10-19 script changes (878c57d, "
            "48f88ae); same estimates, some CI bounds differ")),
    ),
])
def test_groundtruth_stats_reproduced(tmp_path, args, name):
    shutil.copytree(REPO / "docs/ground_truth/results", tmp_path / "docs/ground_truth/results")
    _run("groundtruth_stats.py", [*args, "--no-figure"], tmp_path)
    assert _load(tmp_path / f"docs/ground_truth/analysis/{name}.json") == _load(ANALYSIS / f"{name}.json")
