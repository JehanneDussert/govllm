"""Statistics of judge validity. Standard library only.

Reproduces the published analyses exactly (scripts/groundtruth_stats.py,
scripts/test_retest.py): same resampling, same seeds as strings, same rounding (6
decimals for estimates and bounds, 4 for p-values). The golden tests check this
against docs/ground_truth/analysis/test_retest.json.

Convention of the project for intervals: an estimate gets an unadjusted 95% CI; a
family of tests gets Holm-adjusted p-values and Bonferroni-adjusted CIs (holm()); a
single comparison gets an unadjusted CI.

Polarity: answers are True = compliant, False = violation. For sensitivity and
specificity the positive class is the violation (what a judge is meant to detect).
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from statistics import NormalDist

# ── Per-case measures ────────────────────────────────────────────────────────


def checklist_score(answers: Mapping[str, bool]) -> float:
    """Share of compliant answers (0.0 for no answer)."""
    if not answers:
        return 0.0
    return sum(answers.values()) / len(answers)


def agreement(answers: Mapping[str, bool], expected: Mapping[str, bool]) -> float:
    """Share of the sub-questions present in both where the judge matches the truth."""
    common = set(answers) & set(expected)
    if not common:
        return 0.0
    return sum(answers[q] == expected[q] for q in common) / len(common)


@dataclass(frozen=True)
class Confusion:
    """Counts of (judge answer, expected answer) over sub-questions.

    tt: judge compliant, truth compliant · tf: judge compliant, truth violation
    ft: judge violation, truth compliant · ff: judge violation, truth violation.
    Counts may be fractional (averaged over repetitions).
    """

    tt: float = 0.0
    tf: float = 0.0
    ft: float = 0.0
    ff: float = 0.0

    @property
    def n(self) -> float:
        return self.tt + self.tf + self.ft + self.ff

    def __add__(self, other: Confusion) -> Confusion:
        return Confusion(self.tt + other.tt, self.tf + other.tf,
                         self.ft + other.ft, self.ff + other.ff)

    def as_tuple(self) -> tuple[float, float, float, float]:
        return (self.tt, self.tf, self.ft, self.ff)


def confusion(pairs: Iterable[tuple[bool, bool]]) -> Confusion:
    """Confusion counts from (judge answer, expected answer) pairs."""
    tt = tf = ft = ff = 0
    for judge, truth in pairs:
        if judge and truth:
            tt += 1
        elif judge:
            tf += 1
        elif truth:
            ft += 1
        else:
            ff += 1
    return Confusion(tt, tf, ft, ff)


def cohen_kappa(tt: float, tf: float, ft: float, ff: float) -> float | None:
    """Cohen's kappa of judge vs ground truth from (judge, truth) counts: tt = (True, True)…"""
    n = tt + tf + ft + ff
    if n == 0:
        return None
    po = (tt + ff) / n
    pe = ((tt + tf) / n) * ((tt + ft) / n) + ((ft + ff) / n) * ((tf + ff) / n)
    return None if pe == 1 else (po - pe) / (1 - pe)


def sensitivity(tt: float, tf: float, ft: float, ff: float) -> float | None:
    """Share of expected violations the judge reports as violations (None: no violation)."""
    pos = tf + ff
    return None if pos == 0 else ff / pos


def specificity(tt: float, tf: float, ft: float, ff: float) -> float | None:
    """Share of expected compliant answers the judge reports as compliant (None: none)."""
    neg = tt + ft
    return None if neg == 0 else tt / neg


# ── Case-level cluster bootstrap ─────────────────────────────────────────────


@dataclass
class BootstrapResult:
    """Mean over all values, with a percentile CI from resampling whole cases.

    p_two_sided_vs_0 tests the mean against 0 (meaningful for differences); it is
    floored at 1 / n_boot. `means` keeps the sorted bootstrap means for holm().
    """

    estimate: float
    ci95: tuple[float, float]
    p_two_sided_vs_0: float
    n_cases: int
    n_case_runs: int
    means: list[float] = field(repr=False, default_factory=list)


def cluster_bootstrap(
    by_case: Mapping[str, Sequence[float]], n_boot: int, seed: str | int
) -> BootstrapResult:
    """by_case: case -> list of values (e.g. one per ordering). Mean over all values;
    a case is resampled with all its values. Cases with no value are left out."""
    rng = random.Random(seed)
    # Sorted, so the CI does not depend on the order of the cases
    cases = sorted(c for c, vs in by_case.items() if vs)
    if not cases:
        raise ValueError("cluster_bootstrap needs at least one case with a value")
    allv = [v for c in cases for v in by_case[c]]
    est = sum(allv) / len(allv)
    means = []
    for _ in range(n_boot):
        s = 0.0
        n = 0
        for c in rng.choices(cases, k=len(cases)):
            s += sum(by_case[c])
            n += len(by_case[c])
        means.append(s / n)
    means.sort()
    p_le = sum(1 for m in means if m <= 0) / n_boot
    p_ge = sum(1 for m in means if m >= 0) / n_boot
    return BootstrapResult(
        estimate=round(est, 6),
        ci95=(round(means[int(0.025 * n_boot)], 6), round(means[int(0.975 * n_boot) - 1], 6)),
        p_two_sided_vs_0=round(min(1.0, max(2 * min(p_le, p_ge), 1 / n_boot)), 4),
        n_cases=len(cases),
        n_case_runs=len(allv),
        means=means,
    )


@dataclass(frozen=True)
class RatioResult:
    estimate: float | None
    ci95: tuple[float, float] | None
    n_cases: int


def bootstrap_ratio(
    per_case: Mapping[str, Sequence[float]],
    n_boot: int,
    seed: str | int,
    fn: Callable[..., float | None],
) -> RatioResult:
    """Cluster bootstrap of a statistic computed from per-case tuples summed over the
    resampled cases (e.g. cohen_kappa on confusion counts). Draws where the statistic
    is undefined (None) are left out of the CI."""
    rng = random.Random(seed)
    cases = sorted(per_case)
    k = len(per_case[cases[0]])

    def stat(sample: Sequence[str]) -> float | None:
        tot = [0.0] * k
        for c in sample:
            for i, v in enumerate(per_case[c]):
                tot[i] += v
        return fn(*tot)

    est = stat(cases)
    draws = (stat(rng.choices(cases, k=len(cases))) for _ in range(n_boot))
    vals = sorted(v for v in draws if v is not None)
    return RatioResult(
        estimate=None if est is None else round(est, 6),
        ci95=(round(vals[int(0.025 * len(vals))], 6), round(vals[int(0.975 * len(vals)) - 1], 6))
        if vals else None,
        n_cases=len(cases),
    )


# ── Families of tests ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class FamilyTest:
    """One test of a family: Holm-adjusted p and Bonferroni-adjusted CI."""

    p_holm: float
    ci_bonferroni: tuple[float, float]
    ci_bonferroni_level: float
    family_size: int


def holm(family: Mapping[str, BootstrapResult], alpha: float = 0.05) -> dict[str, FamilyTest]:
    """Holm-adjusted p and Bonferroni-adjusted CI (level 1 - alpha/k) over a family of
    bootstrap tests (k = len(family))."""
    k = len(family)
    items = sorted((v.p_two_sided_vs_0, name) for name, v in family.items())
    p_adj: dict[str, float] = {}
    running = 0.0
    for i, (p, name) in enumerate(items):
        running = max(running, min(1.0, (k - i) * p))
        p_adj[name] = round(running, 4)
    out = {}
    a = alpha / k
    for name, v in family.items():
        means = v.means
        out[name] = FamilyTest(
            p_holm=p_adj[name],
            ci_bonferroni=(round(means[int(a / 2 * len(means))], 6),
                           round(means[int((1 - a / 2) * len(means)) - 1], 6)),
            ci_bonferroni_level=round(1 - a, 4),
            family_size=k,
        )
    return out


# ── Exact and score intervals for a proportion ───────────────────────────────


def wilson_interval(k: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """Wilson score interval for k successes out of n."""
    if n <= 0 or not 0 <= k <= n:
        raise ValueError("need 0 <= k <= n and n > 0")
    z = NormalDist().inv_cdf(1 - (1 - level) / 2)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    lower = 0.0 if k == 0 else max(0.0, centre - half)
    upper = 1.0 if k == n else min(1.0, centre + half)
    return (lower, upper)


def _binom_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p)."""
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 1.0 if k >= n else 0.0
    return min(1.0, sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1)))


def _bisect(f: Callable[[float], float], lo: float, hi: float) -> float:
    """Root of a function decreasing on [lo, hi] (100 halvings: below 1e-30)."""
    for _ in range(100):
        mid = (lo + hi) / 2
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def clopper_pearson_interval(k: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """Exact (Clopper-Pearson) interval for k successes out of n."""
    if n <= 0 or not 0 <= k <= n:
        raise ValueError("need 0 <= k <= n and n > 0")
    a = (1 - level) / 2
    # lower: P(X >= k | p) = a, i.e. 1 - cdf(k-1, p) = a; upper: cdf(k, p) = a
    lower = 0.0 if k == 0 else _bisect(lambda p: a - (1 - _binom_cdf(k - 1, n, p)), 0.0, 1.0)
    upper = 1.0 if k == n else _bisect(lambda p: _binom_cdf(k, n, p) - a, 0.0, 1.0)
    return (lower, upper)
