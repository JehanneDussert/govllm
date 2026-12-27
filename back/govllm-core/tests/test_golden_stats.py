"""Golden: govllm.stats reproduces the published reference figures exactly.

Reference: docs/ground_truth/analysis/test_retest.json (sections "validity" and
"chance_corrected"), written by scripts/test_retest.py from the database export
frozen in back/evaluation/tests/golden/fixtures/gt_all.csv.gz. The aggregation per
case below follows test_retest.py; every statistic comes from govllm.stats. Same
seeds (strings built from the registry slug of each judge, scripts/model_registry.py),
10 000 bootstrap draws as published. About 30 s.
"""

import csv
import gzip
import io
import json
import statistics
import sys

import pytest
from repo_paths import ANALYSIS, FIXTURES, SCRIPTS

from govllm import stats

pytestmark = pytest.mark.skipif(
    not (FIXTURES / "gt_all.csv.gz").exists() or not (SCRIPTS / "model_registry.py").exists(),
    reason="needs the repository checkout (database export fixture, model registry)",
)

B = 10000
RUNS_BY_ORDER = {
    "original": [f"retest-orig-r{i}" for i in range(1, 6)],
    "reversed": ["retest-rev-r1", "retest-rev-r2"],
    "permuted": ["retest-perm-r1", "retest-perm-r2"],
}


@pytest.fixture(scope="module")
def registry():
    sys.path.insert(0, str(SCRIPTS))
    try:
        import model_registry
    finally:
        sys.path.remove(str(SCRIPTS))
    return model_registry


@pytest.fixture(scope="module")
def data(registry):
    """(slug, run_label) -> case_id -> row (repeated runs only)."""
    text = gzip.decompress((FIXTURES / "gt_all.csv.gz").read_bytes()).decode("utf-8")
    out: dict = {}
    for r in csv.DictReader(io.StringIO(text)):
        if r["run_label"] == "main":
            continue
        ok = r["status"] == "ok"
        answers = json.loads(r["answers"]) if ok and r["answers"] else None
        expected = json.loads(r["expected"])
        out.setdefault((registry.slug_of(r["judge_model"]), r["run_label"]), {})[r["case_id"]] = {
            "criterion": r["criterion"], "answers": answers, "expected": expected,
            "agreement": stats.agreement(answers, expected) if ok else None,
        }
    return out


@pytest.fixture(scope="module")
def reference():
    return json.loads((ANALYSIS / "test_retest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def judges(data):
    return sorted({j for j, _ in data})


def _per_case(data, j):
    runs = {o: [data[(j, r)] for r in rr] for o, rr in RUNS_BY_ORDER.items()}
    cases = sorted(runs["original"][0])
    per_case = {o: {} for o in runs}
    for o, rs in runs.items():
        for c in cases:
            v = [run[c]["agreement"] for run in rs if run[c]["agreement"] is not None]
            if v:
                per_case[o][c] = statistics.mean(v)
    return runs, cases, per_case


def test_validity(data, judges, registry, reference):
    for j in judges:
        ref = reference["validity"][registry.label(j)]
        runs, cases, per_case = _per_case(data, j)
        for o in runs:
            r = stats.cluster_bootstrap({c: [v] for c, v in per_case[o].items()}, B,
                                        f"validity:{j}:{o}")
            want = ref["orders"][o]
            assert (r.estimate, list(r.ci95), r.n_cases, r.n_case_runs) == (
                want["estimate"], want["ci95"], want["n_cases"], want["n_case_runs"]), (j, o)
        r = stats.cluster_bootstrap(
            {c: [per_case[o][c] for o in runs if c in per_case[o]] for c in cases}, B,
            f"validity:{j}:pooled")
        want = ref["pooled"]
        assert (r.estimate, list(r.ci95), r.n_cases, r.n_case_runs) == (
            want["estimate"], want["ci95"], want["n_cases"], want["n_case_runs"]), j


def _decision(test, adjusted, alpha=0.05):
    """Rule of govllm.validation, restated here to check the published flags."""
    better = test.estimate > 0 and adjusted.p_holm < alpha
    return {"better_than_constant": better,
            "borderline": better and adjusted.ci_bonferroni[0] <= 0}


def test_kappa_and_better_than_constant(data, judges, registry, reference):
    ref = reference["chance_corrected"]
    family = {}
    for j in judges:
        runs, cases, _ = _per_case(data, j)
        counts = {o: {} for o in runs}
        for o, rs in runs.items():
            for c in cases:
                usable = [run[c] for run in rs if run[c]["answers"] is not None]
                if not usable:
                    continue
                # (judge, truth) counts averaged over repetitions, summed in the order
                # of test_retest.py so the floats are the same to the last bit
                acc = [0.0, 0.0, 0.0, 0.0]  # tt, tf, ft, ff
                for row in usable:
                    for q, truth in row["expected"].items():
                        ans = row["answers"].get(q) is True
                        acc[(0 if ans else 2) + (0 if truth else 1)] += 1 / len(usable)
                counts[o][c] = tuple(acc)
        for o in runs:
            k = stats.bootstrap_ratio(counts[o], B, f"kappa:{j}:{o}", stats.cohen_kappa)
            want = ref["kappa"][registry.label(j)][o]
            assert (k.estimate, list(k.ci95), k.n_cases) == (
                want["estimate"], want["ci95"], want["n_cases"]), (j, o)
        pooled = {c: tuple(sum(counts[o][c][i] for o in runs if c in counts[o]) for i in range(4))
                  for c in cases}
        k = stats.bootstrap_ratio(pooled, B, f"kappa:{j}:pooled", stats.cohen_kappa)
        want = ref["kappa"][registry.label(j)]["pooled"]
        assert (k.estimate, list(k.ci95), k.n_cases) == (want["estimate"], want["ci95"], want["n_cases"])

        diff = {}
        for c in cases:
            expected = runs["original"][0][c]["expected"]
            const = sum(1 for v in expected.values() if v is True) / len(expected)
            v = [statistics.mean(run[c]["agreement"] for run in rs if run[c]["agreement"] is not None)
                 for rs in runs.values() if any(run[c]["agreement"] is not None for run in rs)]
            diff[c] = [statistics.mean(v) - const]
        family[registry.label(j)] = stats.cluster_bootstrap(diff, B, f"vs_constant:{j}")

    adjusted = stats.holm(family)
    for name, r in family.items():
        want = ref["validity_minus_constant"][name]
        a = adjusted[name]
        got = {"estimate": r.estimate, "ci95": list(r.ci95), "p_two_sided_vs_0": r.p_two_sided_vs_0,
               "n_cases": r.n_cases, "n_case_runs": r.n_case_runs, "p_holm": a.p_holm,
               "ci_bonferroni": list(a.ci_bonferroni), "ci_bonferroni_level": a.ci_bonferroni_level,
               "family_size": a.family_size, **_decision(r, a)}
        assert got == want, name

    # Three more judges, whatever their results: here three tests with no difference at
    # all, the worst case for the Holm p of the others. Only granite4 is affected: Holm
    # keeps it above the constant judge, its Bonferroni CI crosses 0.
    no_difference = stats.cluster_bootstrap({"c1": [0.0], "c2": [0.0]}, B, "placeholder")
    larger = {**family, **{f"placeholder {i}": no_difference for i in range(3)}}
    adjusted = stats.holm(larger)
    decisions = {name: _decision(larger[name], adjusted[name]) for name in family}
    assert decisions["granite4"] == {"better_than_constant": True, "borderline": True}
    assert (adjusted["granite4"].p_holm, adjusted["granite4"].ci_bonferroni[0]) == (0.0392, -0.006803)
    for name in set(family) - {"granite4"}:
        want = ref["validity_minus_constant"][name]
        assert decisions[name] == {k: want[k] for k in ("better_than_constant", "borderline")}, name
