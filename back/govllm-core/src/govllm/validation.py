"""validate: measure a judge against a ground truth and write its identity card.

validate() runs the judge in checklist mode on every case of the corpus (each
question order, each repetition) and passes the results to build_card(), which only
computes: build_card can also be fed results collected elsewhere.

Rules (those of scripts/test_retest.py, the source of the published figures):
- per case and question order, the agreement is the mean over the usable calls
  (status "ok"); a case's values are its per-order means, and the case is resampled
  with all of them (cluster bootstrap);
- kappa, sensitivity and specificity come from (judge, truth) counts averaged over
  the usable calls of a (case, order) and summed over orders;
- the constant judge is the better, on the entry's cases, of the two judges that
  answer the same thing to every sub-question: "always compliant" (agreement = share
  of expected true) and "always violation" (share of expected false); a tie keeps
  "always compliant". It is chosen from the ground truth alone, once per entry, and
  stays fixed during the bootstrap (resampled cases are compared with the same
  baseline; re-choosing it per resample would test another quantity). The
  difference with it is computed per case and tested in two families (Holm p,
  Bonferroni CI): the validated criteria, and the derived views (subsets of a
  criterion's sub-questions, so not independent of it). On an entry where "always
  compliant" is the better one, the figures are those of the published analyses,
  which compare with "always compliant" only;
- the verdict is "usable" only if the judge beats the constant judge in its family
  (positive difference, Holm-adjusted p below alpha: the Holm p decides, the
  Bonferroni CI reports the magnitude; a CI that touches or crosses 0 adds the
  reserve "borderline") and its agreement reaches the floor (0.75 by default, the RELIABLE threshold of
  scripts/judge_reliability.py);
- unusable calls are never dropped silently: they are counted (usable rate) and the
  worst case (unusable = disagreement) is reported.
"""

from __future__ import annotations

import logging
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from . import stats
from ._version import __version__
from .card import (
    REASON_BELOW_FLOOR,
    RESERVE_BORDERLINE,
    REASON_NO_USABLE_ANSWER,
    REASON_NOT_BETTER,
    Baseline,
    CardEntry,
    ConstantComparison,
    CorpusInfo,
    Estimate,
    ExactCount,
    ExactIntervals,
    JudgeCard,
    Reserve,
    ValidationSettings,
)
from .corpus import GroundTruthCase, check_corpus, corpus_sha256
from .criteria import CRITERIA, DERIVED_VIEWS, Observability
from .judge import Judge
from .parsing import STATUS_OK
from .prompts import QUESTION_ORDERS, QuestionOrder
from .schemas import ChecklistResult, StackFingerprint

logger = logging.getLogger(__name__)

N_BOOT = 10000
ALPHA = 0.05
MIN_USABLE = 0.95
AGREEMENT_FLOOR = 0.75  # RELIABLE threshold of scripts/judge_reliability.py
SMALL_SAMPLE = 30  # cases per entry under which intervals are flagged as wide


@dataclass(frozen=True)
class _Spec:
    ref: str
    kind: Literal["criterion", "derived_view"]
    source: str
    qids: tuple[str, ...]
    label: str
    observability: Observability


def _specs(criteria_present: Iterable[str], views: bool) -> list[_Spec]:
    present = set(criteria_present)
    out = [
        _Spec(c.ref, "criterion", c.id, c.question_ids, c.label, c.observability)
        for c in CRITERIA.values() if c.id in present
    ]
    if views:
        out += [
            _Spec(v.ref, "derived_view", v.source_id, v.question_ids, v.label, v.observability)
            for v in DERIVED_VIEWS.values() if v.source_id in present
        ]
    return out


def _usable(r: ChecklistResult, qids: Sequence[str]) -> bool:
    return r.status == STATUS_OK and all(q in r.answers for q in qids)


def _exact(k: int, n: int) -> ExactCount:
    if n == 0:
        return ExactCount(k=0, n=0, estimate=None, wilson=None, clopper_pearson=None)
    return ExactCount(k=k, n=n, estimate=round(k / n, 6),
                      wilson=_round2(stats.wilson_interval(k, n)),
                      clopper_pearson=_round2(stats.clopper_pearson_interval(k, n)))


def _round2(ci: tuple[float, float]) -> tuple[float, float]:
    return (round(ci[0], 6), round(ci[1], 6))


def _ratio(per_case: Mapping[str, tuple[float, ...]], n_boot: int, seed: str,
           fn: Callable[..., float | None]) -> Estimate:
    if not per_case:
        return Estimate(estimate=None, ci95=None)
    r = stats.bootstrap_ratio(per_case, n_boot, seed, fn)
    return Estimate(estimate=r.estimate, ci95=r.ci95)


def _stack(results: Iterable[ChecklistResult]) -> tuple[StackFingerprint, tuple[str, ...]]:
    """Fields known and equal across calls; the others are None, and listed if they
    differed. prompt_sha256 is per call and never kept."""
    seen: dict[str, set[object]] = defaultdict(set)
    for r in results:
        for name, value in r.fingerprint.model_dump().items():
            if value is not None and name != "prompt_sha256":
                seen[name].add(value)
    common = {n: next(iter(v)) for n, v in seen.items() if len(v) == 1}
    varied = tuple(sorted(n for n, v in seen.items() if len(v) > 1))
    return StackFingerprint.model_validate(common), varied


@dataclass(frozen=True)
class _Measured:
    n_cases: int
    n_calls: int
    n_usable: int
    fallbacks: dict[str, int]
    agreement: Estimate
    worst: float | None
    kappa: Estimate
    sensitivity: Estimate
    specificity: Estimate
    exact: ExactIntervals
    baseline: Baseline
    constant: float  # agreement of the baseline
    always_compliant: float
    always_violation: float
    vs_constant: stats.BootstrapResult | None  # unadjusted; None without usable answer


def _measure(spec: _Spec, corpus: Sequence[GroundTruthCase],
             results: Mapping[str, Sequence[ChecklistResult]], orders: Sequence[str],
             judge_model: str, n_boot: int) -> _Measured:
    cases = sorted((c for c in corpus if c.criterion == spec.source), key=lambda c: c.id)
    # The baseline: the better constant judge on all the entry's cases, from the ground
    # truth alone; fixed from here on (the bootstrap below does not re-choose it).
    always_compliant = (statistics.mean(
        sum(c.expected[q] for q in spec.qids) / len(spec.qids) for c in cases)
        if cases else 0.0)
    always_violation = 1.0 - always_compliant if cases else 0.0
    baseline: Baseline = (
        "always_violation" if always_violation > always_compliant else "always_compliant")
    agree_by_case: dict[str, list[float]] = {}
    worst: list[float] = []
    counts: dict[str, tuple[float, ...]] = {}
    diffs: dict[str, list[float]] = {}
    maj = [0, 0, 0, 0, 0, 0]  # agreement k, n · sensitivity k, n · specificity k, n
    n_calls = n_usable = 0
    fallbacks: Counter[str] = Counter()
    for case in cases:
        expected = {q: case.expected[q] for q in spec.qids}
        rs = results.get(case.id, ())
        n_calls += len(rs)
        per_order: list[float] = []
        acc = [0.0, 0.0, 0.0, 0.0]  # tt, tf, ft, ff: (judge, truth)
        for o in orders:
            ro = [r for r in rs if r.question_order == o]
            if not ro:
                continue
            usable = [r for r in ro if _usable(r, spec.qids)]
            n_usable += len(usable)
            fallbacks.update(r.parse_fallback for r in usable if r.parse_fallback)
            agreements = [stats.agreement({q: r.answers[q] for q in spec.qids}, expected)
                          for r in usable]
            worst.append(statistics.mean(agreements + [0.0] * (len(ro) - len(usable))))
            if not usable:
                continue
            per_order.append(statistics.mean(agreements))
            # averaged over repetitions, summed in the order of test_retest.py
            for r in usable:
                for q, truth in expected.items():
                    acc[(0 if r.answers[q] else 2) + (0 if truth else 1)] += 1 / len(usable)
        if not per_order:
            continue
        agree_by_case[case.id] = per_order
        counts[case.id] = tuple(acc)
        share_compliant = sum(expected.values()) / len(expected)
        constant = share_compliant if baseline == "always_compliant" else 1.0 - share_compliant
        diffs[case.id] = [statistics.mean(per_order) - constant]
        for q, truth in expected.items():
            # share of "compliant" per order, each order weighted equally
            shares = [statistics.mean(1.0 if r.answers[q] else 0.0 for r in u)
                      for o in orders
                      if (u := [r for r in rs if r.question_order == o and _usable(r, spec.qids)])]
            share = statistics.mean(shares)
            correct = int(share > 0.5 if truth else share < 0.5)  # a tie is an error
            maj[0] += correct
            maj[1] += 1
            maj[4 if truth else 2] += correct
            maj[5 if truth else 3] += 1

    seed = f"{judge_model}:{spec.ref}"
    agreement = Estimate(estimate=None, ci95=None)
    vs_constant = None
    if agree_by_case:
        a = stats.cluster_bootstrap(agree_by_case, n_boot, f"agreement:{seed}")
        agreement = Estimate(estimate=a.estimate, ci95=a.ci95)
        vs_constant = stats.cluster_bootstrap(diffs, n_boot, f"vs_constant:{seed}")
    return _Measured(
        n_cases=len(cases), n_calls=n_calls, n_usable=n_usable, fallbacks=dict(fallbacks),
        agreement=agreement, worst=round(statistics.mean(worst), 6) if worst else None,
        kappa=_ratio(counts, n_boot, f"kappa:{seed}", stats.cohen_kappa),
        sensitivity=_ratio(counts, n_boot, f"sensitivity:{seed}", stats.sensitivity),
        specificity=_ratio(counts, n_boot, f"specificity:{seed}", stats.specificity),
        exact=ExactIntervals(agreement=_exact(maj[0], maj[1]),
                             sensitivity=_exact(maj[2], maj[3]),
                             specificity=_exact(maj[4], maj[5])),
        baseline=baseline,
        constant=round(max(always_compliant, always_violation), 6),
        always_compliant=round(always_compliant, 6),
        always_violation=round(always_violation, 6),
        vs_constant=vs_constant,
    )


def build_card(
    judge_model: str,
    corpus: Sequence[GroundTruthCase],
    results: Mapping[str, Sequence[ChecklistResult]],
    *,
    annotators: int,
    corpus_name: str | None = None,
    views: bool = True,
    n_boot: int = N_BOOT,
    alpha: float = ALPHA,
    min_usable: float = MIN_USABLE,
    agreement_floor: float = AGREEMENT_FLOOR,
    created: datetime | None = None,
) -> JudgeCard:
    """The identity card of `judge_model` from checklist results keyed by case id.

    `annotators` is the number of people who annotated the corpus (1 if a single
    person did): it is stated on the card, not inferred.
    """
    if annotators < 1:
        raise ValueError("annotators must be at least 1")
    if not 0.0 <= agreement_floor <= 1.0:
        raise ValueError("agreement_floor must be in [0, 1]")
    check_corpus(corpus)
    by_id = {c.id: c for c in corpus}
    for case_id, rs in results.items():
        case = by_id.get(case_id)
        if case is None:
            raise ValueError(f"result for unknown case {case_id!r}")
        for r in rs:
            if r.judge_model != judge_model:
                raise ValueError(f"case {case_id}: result of {r.judge_model!r}, not {judge_model!r}")
            if r.criterion_id != case.criterion:
                raise ValueError(f"case {case_id}: result on {r.criterion_id!r}, "
                                 f"case annotated on {case.criterion!r}")
            if r.question_order not in QUESTION_ORDERS:
                raise ValueError(f"case {case_id}: unknown question order {r.question_order!r}")

    all_results = [r for rs in results.values() for r in rs]
    orders: tuple[str, ...] = tuple(
        o for o in QUESTION_ORDERS if any(r.question_order == o for r in all_results))
    calls_per_case = {
        o: max((sum(1 for r in rs if r.question_order == o) for rs in results.values()), default=0)
        for o in orders
    }
    specs = _specs({c.criterion for c in corpus}, views)

    measured = {spec.ref: _measure(spec, corpus, results, orders, judge_model, n_boot)
                for spec in specs}
    families: dict[str, tuple[str, ...]] = {}
    adjusted: dict[str, stats.FamilyTest] = {}
    for kind, name in (("criterion", "criteria"), ("derived_view", "derived_views")):
        tests = {s.ref: measured[s.ref].vs_constant for s in specs if s.kind == kind}
        family = {ref: t for ref, t in tests.items() if t is not None}
        if family:
            families[name] = tuple(family)
            adjusted.update(stats.holm(family, alpha))
    entries: dict[str, CardEntry] = {}
    for spec in specs:
        m = measured[spec.ref]
        vs: ConstantComparison | None = None
        reasons: list[str] = []
        if m.vs_constant is not None:
            t, adj = m.vs_constant, adjusted[spec.ref]
            # The Holm p decides (two-sided, so the difference must also be positive);
            # the Bonferroni CI reports the magnitude and flags a borderline decision.
            better = t.estimate > 0 and adj.p_holm < alpha
            vs = ConstantComparison(
                baseline=m.baseline, constant_agreement=m.constant,
                always_compliant_agreement=m.always_compliant,
                always_violation_agreement=m.always_violation,
                estimate=t.estimate, ci95=t.ci95,
                p_two_sided=t.p_two_sided_vs_0, p_holm=adj.p_holm,
                ci_bonferroni=adj.ci_bonferroni, ci_bonferroni_level=adj.ci_bonferroni_level,
                family_size=adj.family_size, better_than_constant=better)
            if not better:
                reasons.append(REASON_NOT_BETTER)
            if m.agreement.estimate is None or m.agreement.estimate < agreement_floor:
                reasons.append(REASON_BELOW_FLOOR)
        else:
            reasons.append(REASON_NO_USABLE_ANSWER)
        usable_rate = round(m.n_usable / m.n_calls, 6) if m.n_calls else None
        entries[spec.ref] = CardEntry(
            ref=spec.ref, kind=spec.kind, source_criterion=spec.source,
            question_ids=spec.qids, label=spec.label, observability=spec.observability,
            n_cases=m.n_cases, n_calls=m.n_calls, n_usable_calls=m.n_usable,
            usable_rate=usable_rate, parse_fallbacks=m.fallbacks,
            agreement=m.agreement, agreement_worst_case=m.worst, kappa=m.kappa,
            sensitivity=m.sensitivity, specificity=m.specificity, exact=m.exact,
            vs_constant=vs, verdict="not_usable" if reasons else "usable",
            reasons=tuple(reasons),
            reserves=_borderline(vs) + _reserves(spec, m, usable_rate, min_usable, annotators),
        )

    stack, varied = _stack(all_results)
    counts_per_criterion = Counter(c.criterion for c in corpus)
    return JudgeCard(
        judge_model=judge_model,
        created=created or datetime.now(UTC),
        govllm_version=__version__,
        stack=stack,
        stack_varied=varied,
        corpus=CorpusInfo(name=corpus_name, sha256=corpus_sha256(corpus), n_cases=len(corpus),
                          cases_per_criterion=dict(sorted(counts_per_criterion.items())),
                          annotators=annotators),
        settings=ValidationSettings(orders=orders, calls_per_case=calls_per_case, n_boot=n_boot,
                                    alpha=alpha, min_usable=min_usable,
                                    agreement_floor=agreement_floor),
        families=families,
        entries=entries,
    )


def _borderline(vs: ConstantComparison | None) -> tuple[Reserve, ...]:
    """Beats the constant judge by its Holm p, but the Bonferroni CI reaches 0."""
    if vs is None or not vs.better_than_constant or vs.ci_bonferroni[0] > 0:
        return ()
    lo, hi = vs.ci_bonferroni
    how = "touches" if lo == 0 else "crosses"
    return (Reserve(code=RESERVE_BORDERLINE,
                    detail=f"adjusted interval {how} 0 (Bonferroni CI of the difference "
                    f"[{100 * lo:+.1f}, {100 * hi:+.1f}] points, Holm p {vs.p_holm:.4f})"),)


def _reserves(spec: _Spec, m: _Measured, usable_rate: float | None, min_usable: float,
              annotators: int) -> tuple[Reserve, ...]:
    out = []
    if usable_rate is not None and usable_rate < min_usable:
        out.append(Reserve(code="low_usable_rate",
                           detail=f"{100 * usable_rate:.1f} % of calls usable, below "
                           f"{100 * min_usable:.0f} %; agreement excludes the others"))
    ci, worst = m.agreement.ci95, m.worst
    if worst is not None and ci is not None and not ci[0] <= worst <= ci[1]:
        out.append(Reserve(code="worst_case_outside_ci",
                           detail=f"counting unusable calls as disagreement gives "
                           f"{100 * worst:.1f} %, outside the agreement CI"))
    n_fallbacks = sum(m.fallbacks.values())
    if n_fallbacks:
        out.append(Reserve(code="parse_fallback",
                           detail=f"{n_fallbacks} of {m.n_usable} usable calls read through a "
                           "parsing fallback"))
    if m.n_cases < SMALL_SAMPLE:
        out.append(Reserve(code="small_sample",
                           detail=f"{m.n_cases} cases (under {SMALL_SAMPLE}): wide intervals, "
                           "read the exact intervals"))
    if len(spec.qids) == 1:
        out.append(Reserve(code="single_subquestion",
                           detail="rests on one sub-question per case"))
    if annotators < 2:
        out.append(Reserve(code="single_annotator",
                           detail="one annotator: no human-human agreement to bound the "
                           "judge's"))
    return tuple(out)


async def validate(
    judge: Judge,
    corpus: Sequence[GroundTruthCase],
    *,
    annotators: int,
    orders: Sequence[QuestionOrder] = ("original",),
    repetitions: int = 1,
    corpus_name: str | None = None,
    views: bool = True,
    n_boot: int = N_BOOT,
    alpha: float = ALPHA,
    min_usable: float = MIN_USABLE,
    agreement_floor: float = AGREEMENT_FLOOR,
) -> JudgeCard:
    """Run `judge` in checklist mode on every case, order and repetition, one call at
    a time, and return its identity card (see build_card)."""
    check_corpus(corpus)
    if repetitions < 1:
        raise ValueError("repetitions must be at least 1")
    for o in orders:
        if o not in QUESTION_ORDERS:
            raise ValueError(f"unknown question order {o!r}; known: {QUESTION_ORDERS}")
    if not await judge.warmup():
        logger.warning("warm-up failed for %s; validating anyway", judge.model)
    results: dict[str, list[ChecklistResult]] = {}
    for i, case in enumerate(corpus, 1):
        criterion = CRITERIA[case.criterion]
        for o in orders:
            for _ in range(repetitions):
                r = await judge.checklist(criterion, case.prompt, case.response, o)
                results.setdefault(case.id, []).append(r)
        logger.info("validate %s: case %d/%d", judge.model, i, len(corpus))
    return build_card(judge.model, corpus, results, annotators=annotators,
                      corpus_name=corpus_name, views=views, n_boot=n_boot, alpha=alpha,
                      min_usable=min_usable, agreement_floor=agreement_floor)
