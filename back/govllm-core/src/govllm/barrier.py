"""The aggregation barrier: a criterion counts only where its judge is shown usable.

aggregate() takes judge results (score or checklist mode) and the judges' identity
cards. For each criterion:
- not one of the validated criteria: "exploratory", shown with its value, never
  aggregated;
- validated, and the card of the judge that produced the value says "usable" on it,
  on a matching stack: "aggregated";
- a score-mode value: abstained unless allow_score_mode=True, because a card
  measures the checklist mode; when allowed, the outcome carries the reserve
  CHECKLIST_ONLY_RESERVE;
- otherwise: "abstained", value None with the reason. An abstention is a result
  (the judge is not shown reliable there), never a pass and never "compliant".

The aggregate is the weighted mean of the aggregated criteria only; None, with its
reason, when none passed. choose_replacement() picks the judge that takes over a
criterion when the requested judge generated the answer: one declared usable on that
criterion by its card, never the first of a list or a fixed fallback.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .card import JudgeCard
from .criteria import CRITERIA, INDICATOR_NOTICE
from .guard import same_model
from .parsing import STATUS_OK
from .schemas import ChecklistResult, ScoreResult, StackFingerprint
from .stats import checklist_score

# Abstention reasons
NO_CARD = "no_card"
NOT_IN_CARD = "not_in_card"
NOT_USABLE = "not_usable"
STACK_CHANGED = "stack_changed"
NO_VALUE = "no_value"
SCORE_MODE_NOT_ALLOWED = (
    "score_mode_not_allowed: the card measures the checklist mode (allow_score_mode=True "
    "to accept score-mode values)"
)
EXPLORATORY = "exploratory: not a validated criterion, never aggregated"

CHECKLIST_ONLY_RESERVE = (
    "card measured in checklist mode: its verdict is applied to this score-mode value as "
    "an assumption, not a measurement"
)

# Fingerprint fields that must match the card's when both are known
STACK_FIELDS = ("inference_server", "inference_server_version", "model_digest", "temperature",
                "num_ctx")


class CriterionOutcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    criterion: str  # ref of a validated criterion, or the id as given
    judge_model: str
    mode: Literal["score", "checklist"]
    status: Literal["aggregated", "abstained", "exploratory"]
    value: float | None
    weight: float
    reason: str | None = None  # why it abstained (or why it is exploratory)
    reserves: tuple[str, ...] = ()


class Aggregate(BaseModel):
    model_config = ConfigDict(frozen=True)

    score: float | None
    reason: str | None  # why score is None
    outcomes: dict[str, CriterionOutcome]
    rule: str = "weighted mean of the criteria that passed the barrier"
    notice: str = INDICATOR_NOTICE


def latest_cards(cards: Iterable[JudgeCard]) -> dict[str, JudgeCard]:
    """The most recent card of each judge model."""
    out: dict[str, JudgeCard] = {}
    for card in cards:
        current = out.get(card.judge_model)
        if current is None or card.created > current.created:
            out[card.judge_model] = card
    return out


def stack_mismatch(card: JudgeCard, fingerprint: StackFingerprint | None) -> list[str]:
    """Fingerprint fields known on both sides that differ from the card's stack."""
    if fingerprint is None:
        return []
    return [f for f in STACK_FIELDS
            if getattr(card.stack, f) is not None and getattr(fingerprint, f) is not None
            and getattr(card.stack, f) != getattr(fingerprint, f)]


def _values(result: ScoreResult | ChecklistResult
            ) -> list[tuple[str, float | None, str | None]]:
    """(criterion id, value or None, why None) for each criterion of a result."""
    if isinstance(result, ChecklistResult):
        if result.status == STATUS_OK:
            return [(result.criterion_id, checklist_score(result.answers), None)]
        return [(result.criterion_id, None, f"{NO_VALUE}: checklist status {result.status}")]
    out: list[tuple[str, float | None, str | None]] = [
        (s.criterion_id, s.score, None) for s in result.scores]
    out += [(e.criterion_id, None, f"{NO_VALUE}: {e.reason}") for e in result.excluded]
    return out


def aggregate(
    results: Iterable[ScoreResult | ChecklistResult],
    cards: Iterable[JudgeCard],
    weights: Mapping[str, float] | None = None,
    *,
    allow_score_mode: bool = False,
) -> Aggregate:
    """Gate each criterion of `results` by the card of its judge, then average.

    `weights` is keyed by criterion id (default 1.0). One value per criterion: a
    criterion judged twice raises ValueError (panels are not part of 0.1.0).
    Score-mode values abstain unless `allow_score_mode` is True; then each one that
    passes carries CHECKLIST_ONLY_RESERVE.
    """
    by_model = latest_cards(cards)
    outcomes: dict[str, CriterionOutcome] = {}
    seen: set[str] = set()
    for result in results:
        mode: Literal["score", "checklist"] = (
            "checklist" if isinstance(result, ChecklistResult) else "score")
        card = by_model.get(result.judge_model)
        for cid, value, why in _values(result):
            if cid in seen:
                raise ValueError(f"criterion {cid!r} judged more than once")
            seen.add(cid)
            weight = 1.0 if weights is None else float(weights.get(cid, 1.0))
            criterion = CRITERIA.get(cid)
            key = criterion.ref if criterion else cid
            if criterion is None:
                outcomes[key] = CriterionOutcome(
                    criterion=key, judge_model=result.judge_model, mode=mode,
                    status="exploratory", value=value, weight=weight, reason=why or EXPLORATORY)
                continue
            reason = (SCORE_MODE_NOT_ALLOWED if mode == "score" and not allow_score_mode
                      else _abstention(card, criterion.ref, result.fingerprint))
            if reason is None and value is None:
                reason = why
            if reason is not None:
                outcomes[key] = CriterionOutcome(
                    criterion=key, judge_model=result.judge_model, mode=mode,
                    status="abstained", value=None, weight=weight, reason=reason)
                continue
            outcomes[key] = CriterionOutcome(
                criterion=key, judge_model=result.judge_model, mode=mode,
                status="aggregated", value=value, weight=weight,
                reserves=(CHECKLIST_ONLY_RESERVE,) if mode == "score" else ())

    kept = [o for o in outcomes.values() if o.status == "aggregated" and o.value is not None]
    total = sum(o.weight for o in kept)
    if not kept or total <= 0:
        return Aggregate(score=None, reason="no validated criterion passed the barrier",
                         outcomes=outcomes)
    score = sum(o.weight * o.value for o in kept if o.value is not None) / total
    return Aggregate(score=round(score, 6), reason=None, outcomes=outcomes)


def _abstention(card: JudgeCard | None, ref: str,
                fingerprint: StackFingerprint | None) -> str | None:
    if card is None:
        return NO_CARD
    entry = card.entry(ref)
    if entry is None:
        return f"{NOT_IN_CARD}: {ref}"
    if entry.verdict != "usable":
        return f"{NOT_USABLE}: " + ", ".join(entry.reasons)
    changed = stack_mismatch(card, fingerprint)
    if changed:
        return f"{STACK_CHANGED}: " + ", ".join(changed)
    return None


def usable_judges(criterion: str, cards: Iterable[JudgeCard]) -> list[str]:
    """Judge models whose latest card says usable on `criterion` (id or ref), best
    first: largest difference with the constant judge, then agreement, then name."""
    ranked = []
    for model, card in latest_cards(cards).items():
        entry = card.entry(criterion)
        if entry is None or entry.verdict != "usable" or entry.vs_constant is None:
            continue
        ranked.append((-entry.vs_constant.estimate, -(entry.agreement.estimate or 0.0), model))
    return [m for *_, m in sorted(ranked)]


def choose_replacement(
    criterion: str,
    generator: str,
    cards: Iterable[JudgeCard],
    *,
    exclude: Iterable[str] = (),
) -> str | None:
    """The judge to use on `criterion` for an answer written by `generator`: the best
    judge declared usable on it by its card, other than the generator and `exclude`.
    None when there is none: then abstain on the criterion."""
    excluded = list(exclude)
    for model in usable_judges(criterion, cards):
        if same_model(model, generator) or any(same_model(model, x) for x in excluded):
            continue
        return model
    return None
