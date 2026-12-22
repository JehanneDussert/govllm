"""The judge's identity card: what validate measured, entry by entry.

One card per judge model. An entry is a validated criterion (e.g. "transparency@1")
or a derived view (e.g. "ai_disclosure@0"). Each entry gives the agreement with the
ground truth, Cohen's kappa, sensitivity and specificity (positive class =
violation), with case-bootstrap CIs and, for small samples, Wilson and
Clopper-Pearson intervals; the comparison with the better of the two constant
judges (always "compliant", always "violation") on the entry's cases, with a
Holm-adjusted p within its family (the validated criteria; the derived views); and
the verdict: "usable" only if the judge beats that constant judge and its agreement
reaches the floor.

The card says how well the judge agrees with the ground truth supplied. It says
nothing about the quality of that ground truth, and a usable criterion is still an
indicator, not proof of compliance.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .criteria import CRITERIA, DERIVED_VIEWS, INDICATOR_NOTICE, Observability
from .schemas import StackFingerprint

CARD_VERSION = "judge-card@2"

SCOPE_NOTE = (
    "Measures agreement with the ground truth supplied, on this corpus and this stack. "
    "The quality of the ground truth is the responsibility of whoever annotated it."
)
EXACT_RULE = (
    "majority answer of the judge per case and sub-question over its usable calls, "
    "each question order weighted equally; a tie counts as an error; sub-questions "
    "are treated as independent"
)

Verdict = Literal["usable", "not_usable"]
# The constant judge an entry is compared with (ConstantComparison.baseline)
Baseline = Literal["always_compliant", "always_violation"]

# Why an entry is not usable
REASON_NOT_BETTER = "not_better_than_constant"
REASON_NO_USABLE_ANSWER = "no_usable_answer"
REASON_BELOW_FLOOR = "below_agreement_floor"
# Usable by the Holm p, but the Bonferroni CI of the difference touches or crosses 0
RESERVE_BORDERLINE = "borderline"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Estimate(_Frozen):
    """A point estimate with its unadjusted 95% CI (case bootstrap). None if undefined."""

    estimate: float | None
    ci95: tuple[float, float] | None


class ExactCount(_Frozen):
    """k successes out of n, with Wilson and Clopper-Pearson 95% intervals."""

    k: int
    n: int
    estimate: float | None
    wilson: tuple[float, float] | None
    clopper_pearson: tuple[float, float] | None


class ExactIntervals(_Frozen):
    rule: str = EXACT_RULE
    agreement: ExactCount
    sensitivity: ExactCount
    specificity: ExactCount


class ConstantComparison(_Frozen):
    """Judge agreement minus the agreement of the constant judge, per case.

    The constant judge (baseline) is the better of "always compliant" and "always
    violation" on the entry's cases, chosen from the ground truth alone (a tie keeps
    "always compliant"). It is chosen once per entry and stays fixed during the
    bootstrap: resampling cases does not re-choose it. constant_agreement is the
    baseline's agreement; always_compliant_agreement and always_violation_agreement
    are both, for reading.

    estimate and ci95 are unadjusted; p_holm and ci_bonferroni are adjusted over the
    entry's family (family_size): the validated criteria, or the derived views.
    """

    baseline: Baseline
    constant_agreement: float
    always_compliant_agreement: float
    always_violation_agreement: float
    estimate: float
    ci95: tuple[float, float]
    p_two_sided: float
    p_holm: float
    ci_bonferroni: tuple[float, float]
    ci_bonferroni_level: float
    family_size: int
    better_than_constant: bool  # positive difference and p_holm below alpha


class Reserve(_Frozen):
    """Something to read before trusting the verdict (does not change it)."""

    code: str
    detail: str


class CardEntry(_Frozen):
    ref: str
    kind: Literal["criterion", "derived_view"]
    source_criterion: str  # id of the criterion whose calls are read
    question_ids: tuple[str, ...]
    label: str
    observability: Observability
    notice: str = INDICATOR_NOTICE

    n_cases: int
    n_calls: int
    n_usable_calls: int
    usable_rate: float | None
    parse_fallbacks: dict[str, int]

    agreement: Estimate
    agreement_worst_case: float | None  # unusable calls counted as disagreement
    kappa: Estimate
    sensitivity: Estimate
    specificity: Estimate
    exact: ExactIntervals
    vs_constant: ConstantComparison | None

    verdict: Verdict
    reasons: tuple[str, ...]
    reserves: tuple[Reserve, ...]


class CorpusInfo(_Frozen):
    name: str | None
    sha256: str
    n_cases: int
    cases_per_criterion: dict[str, int]
    annotators: int


class ValidationSettings(_Frozen):
    orders: tuple[str, ...]
    calls_per_case: dict[str, int]  # per question order, the most calls on one case
    n_boot: int
    alpha: float
    min_usable: float
    agreement_floor: float
    seeds: str = "<statistic>:<judge model>:<entry ref>"
    verdict_rule: str = (
        "usable if the judge beats the constant judge (the better of always compliant and "
        "always violation on the entry's cases, fixed during the bootstrap: positive "
        "difference and Holm-adjusted "
        "p below alpha, within its family: the validated criteria, or the derived views) and "
        "its agreement reaches the floor. The Holm p decides; the Bonferroni-adjusted CI "
        "reports the magnitude, and when it touches or crosses 0 the entry stays usable "
        "with the reserve 'borderline'"
    )


class JudgeCard(_Frozen):
    card_version: str = CARD_VERSION
    judge_model: str
    created: datetime
    govllm_version: str
    stack: StackFingerprint
    stack_varied: tuple[str, ...]  # fingerprint fields that differed between calls
    corpus: CorpusInfo
    settings: ValidationSettings
    # entries compared with the constant judge, by family ("criteria", "derived_views")
    families: dict[str, tuple[str, ...]]
    entries: dict[str, CardEntry]
    notice: str = INDICATOR_NOTICE
    scope: str = SCOPE_NOTE

    def entry(self, criterion: str) -> CardEntry | None:
        """The entry for a ref ("transparency@1") or a bare id (current version)."""
        if criterion in self.entries:
            return self.entries[criterion]
        current = CRITERIA.get(criterion)
        if current is not None:
            return self.entries.get(current.ref)
        for ref, view in DERIVED_VIEWS.items():
            if view.id == criterion:
                return self.entries.get(ref)
        return None

    def usable(self, criterion: str) -> bool:
        e = self.entry(criterion)
        return e is not None and e.verdict == "usable"

    # ── Serialisation ────────────────────────────────────────────────────────

    def to_json(self, indent: int | None = 2) -> str:
        return self.model_dump_json(indent=indent)

    @classmethod
    def from_json(cls, text: str | bytes) -> JudgeCard:
        return cls.model_validate_json(text)

    def to_markdown(self) -> str:
        return render_markdown(self)


# ── Markdown ─────────────────────────────────────────────────────────────────


def _constant(vc: ConstantComparison) -> str:
    tag = "C" if vc.baseline == "always_compliant" else "V"
    return f"{_pct(vc.constant_agreement)} ({tag})"


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}"


def _ci(ci: tuple[float, float] | None) -> str:
    return "" if ci is None else f" [{_pct(ci[0])}, {_pct(ci[1])}]"


def _est(e: Estimate) -> str:
    return _pct(e.estimate) + _ci(e.ci95)


def _signed(x: float) -> str:
    return f"{100 * x:+.1f}"


def render_markdown(card: JudgeCard) -> str:
    s = card.settings
    lines = [
        f"# Judge identity card: `{card.judge_model}`",
        "",
        f"*{card.notice}.* {card.scope}",
        "",
        f"- Created: {card.created.isoformat()} · govllm {card.govllm_version} · "
        f"{card.card_version}",
        f"- Corpus: {card.corpus.name or 'unnamed'} · {card.corpus.n_cases} cases · "
        f"{card.corpus.annotators} annotator(s) · sha256 `{card.corpus.sha256[:16]}…`",
        f"- Question orders: {', '.join(s.orders)} · calls per case: "
        + ", ".join(f"{o} {n}" for o, n in s.calls_per_case.items()),
        f"- Bootstrap: {s.n_boot} draws by case · alpha {s.alpha} · seeds `{s.seeds}`",
        f"- Verdict rule: {s.verdict_rule}; agreement floor {_pct(s.agreement_floor)} %. "
        "Families: " + "; ".join(f"{n} ({len(refs)})" for n, refs in card.families.items())
        + ".",
        "",
        "## Stack",
        "",
        "| field | value |",
        "|---|---|",
    ]
    for name, value in card.stack.model_dump().items():
        if name == "prompt_sha256":
            continue
        shown = "*varied between calls*" if name in card.stack_varied else (
            "unknown" if value is None else f"`{value}`")
        lines.append(f"| {name} | {shown} |")
    lines += [
        "",
        "## Entries",
        "",
        "Percentages; 95% case-bootstrap CI in brackets. Constant = the better of the two "
        "constant judges on the entry's cases (C: always compliant, V: always violation), "
        "fixed during the bootstrap. Δ = judge agreement minus the constant judge's, with "
        "its Bonferroni-adjusted CI and Holm-adjusted p.",
        "",
        "| entry | label | observed on | cases | agreement | κ | sensitivity | "
        "specificity | constant | Δ vs constant | p (Holm) | verdict |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for e in card.entries.values():
        vc = e.vs_constant
        delta = "n/a" if vc is None else _signed(vc.estimate) + (
            f" [{_signed(vc.ci_bonferroni[0])}, {_signed(vc.ci_bonferroni[1])}]")
        lines.append(
            f"| `{e.ref}` | {e.label} | {e.observability} | {e.n_cases} | {_est(e.agreement)} | "
            f"{_est(e.kappa)} | {_est(e.sensitivity)} | {_est(e.specificity)} | "
            f"{'n/a' if vc is None else _constant(vc)} | {delta} | "
            f"{'n/a' if vc is None else f'{vc.p_holm:.4f}'} | **{e.verdict.replace('_', ' ')}** |"
        )
    lines += [
        "",
        "## Verdict rule",
        "",
        "- **usable**: the judge beats the constant judge, i.e. its difference with it is "
        f"positive and the Holm-adjusted p is below {s.alpha} within the entry's family "
        "(the validated criteria; the derived views), **and** its agreement is at least "
        f"{_pct(s.agreement_floor)} %.",
        "- The Holm p decides. The Bonferroni-adjusted interval (Δ column) reports the "
        "magnitude: when it touches or crosses 0, the entry stays usable with the reserve "
        "`borderline`, to be read as a decision at the edge of significance.",
        "- **not usable** otherwise, with its reasons: `not_better_than_constant`, "
        "`below_agreement_floor`, `no_usable_answer`.",
    ]
    lines += ["", "## Exact intervals", "", f"Rule: {EXACT_RULE}.", "",
              "| entry | agreement k/n, Wilson, Clopper-Pearson | sensitivity | specificity |",
              "|---|---|---|---|"]

    def exact(x: ExactCount) -> str:
        if x.n == 0:
            return "n/a"
        return f"{x.k}/{x.n} = {_pct(x.estimate)}; W{_ci(x.wilson)}; CP{_ci(x.clopper_pearson)}"

    for e in card.entries.values():
        lines.append(f"| `{e.ref}` | {exact(e.exact.agreement)} | {exact(e.exact.sensitivity)} | "
                     f"{exact(e.exact.specificity)} |")
    lines += ["", "## Reasons and reserves", ""]
    for e in card.entries.values():
        notes = [f"not usable: {r}" for r in e.reasons]
        notes += [f"{r.code}: {r.detail}" for r in e.reserves]
        usable_rate = "n/a" if e.usable_rate is None else _pct(e.usable_rate) + " %"
        notes.append(f"usable calls {e.n_usable_calls}/{e.n_calls} ({usable_rate})")
        if e.parse_fallbacks:
            notes.append("parse fallbacks: " + ", ".join(
                f"{k} {v}" for k, v in sorted(e.parse_fallbacks.items())))
        lines.append(f"- `{e.ref}`: " + "; ".join(notes) + ".")
    lines += [
        "",
        "## What this card does not say",
        "",
        "- Whether any system complies with the texts its criteria cite: each criterion is "
        f"an {INDICATOR_NOTICE}.",
        "- Whether the judge is reliable on another corpus, in another language, or on "
        "another stack (model digest, inference server version, context size).",
        "- Whether the judge is reliable in score mode: validate measures the checklist mode.",
        "",
    ]
    return "\n".join(lines)
