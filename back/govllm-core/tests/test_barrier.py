"""The aggregation barrier and the choice of a replacement judge."""

from datetime import UTC, datetime

import pytest

from govllm import (
    ChecklistResult,
    CriterionScore,
    ExcludedCriterion,
    GroundTruthCase,
    ScoreResult,
    StackFingerprint,
    aggregate,
    build_card,
    choose_replacement,
    usable_judges,
)
from govllm.barrier import CHECKLIST_ONLY_RESERVE, SCORE_MODE_NOT_ALLOWED

N_BOOT = 500


def corpus(criterion):
    cases = []
    for i in range(12):
        expected = {f"q{k}": True for k in range(1, 5)}
        if i % 2 == 0:
            expected[f"q{i % 4 + 1}"] = False
        cases.append(GroundTruthCase(id=f"{criterion}-{i}", criterion=criterion, prompt="p",
                                     response="r", expected=expected))
    return cases


def card(model, good=("data_privacy",), bad=("transparency",), digest="d1",
         created=datetime(2026, 12, 13, tzinfo=UTC), noise=0):
    """A card where `model` answers like the truth on `good` (minus `noise` errors) and
    "compliant" everywhere on `bad`."""
    cases, results = [], {}
    for criterion in (*good, *bad):
        cs = corpus(criterion)
        cases += cs
        for i, c in enumerate(cs):
            answers = dict(c.expected) if criterion in good else {q: True for q in c.expected}
            if criterion in good and i < noise:
                answers["q1"] = not answers["q1"]
            results[c.id] = [ChecklistResult(
                judge_model=model, criterion_id=criterion, question_order="original",
                answers=answers, status="ok", latency_ms=0, attempts=1,
                fingerprint=StackFingerprint(model=model, model_digest=digest,
                                             inference_server_version="0.32.15"))]
    return build_card(model, cases, results, annotators=1, views=False, n_boot=N_BOOT,
                      created=created)


def score(model, values, excluded=(), digest="d1"):
    return ScoreResult(
        judge_model=model,
        scores=[CriterionScore(criterion_id=k, score=v, flag=None, reason="")
                for k, v in values.items()],
        excluded=[ExcludedCriterion(criterion_id=k, reason="unusable score") for k in excluded],
        latency_ms=0, fingerprint=StackFingerprint(model=model, model_digest=digest))


@pytest.fixture(scope="module")
def cards():
    return [card("judge-a"), card("judge-b", good=("data_privacy", "transparency"), bad=(),
                                  noise=1)]


def test_card_verdicts(cards):
    a, b = cards
    assert a.usable("data_privacy") and not a.usable("transparency")
    assert b.usable("data_privacy") and b.usable("transparency")


def test_usable_aggregated_unusable_abstained_unvalidated_exploratory(cards):
    agg = aggregate([score("judge-a", {"data_privacy": 0.8, "transparency": 0.2,
                                       "relevance": 0.9})], cards, allow_score_mode=True)
    o = agg.outcomes
    assert o["data_privacy@1"].status == "aggregated" and o["data_privacy@1"].value == 0.8
    assert o["transparency@1"].status == "abstained" and o["transparency@1"].value is None
    assert o["transparency@1"].reason == "not_usable: not_better_than_constant"
    assert o["relevance"].status == "exploratory" and o["relevance"].value == 0.9
    assert agg.score == 0.8 and agg.reason is None
    assert o["data_privacy@1"].reserves == (CHECKLIST_ONLY_RESERVE,)
    assert agg.notice == "indicator, not proof of compliance"


def test_weights(cards):
    agg = aggregate([score("judge-b", {"data_privacy": 1.0, "transparency": 0.0})], cards,
                    weights={"data_privacy": 3.0}, allow_score_mode=True)
    assert agg.score == 0.75


def test_nothing_passes_means_no_score(cards):
    agg = aggregate([score("judge-a", {"transparency": 1.0})], cards, allow_score_mode=True)
    assert agg.score is None and agg.reason == "no validated criterion passed the barrier"
    agg = aggregate([score("unknown-judge", {"data_privacy": 1.0})], cards,
                    allow_score_mode=True)
    assert agg.outcomes["data_privacy@1"].reason == "no_card" and agg.score is None


def test_stack_change_abstains(cards):
    agg = aggregate([score("judge-a", {"data_privacy": 0.8}, digest="d2")], cards,
                    allow_score_mode=True)
    assert agg.outcomes["data_privacy@1"].reason == "stack_changed: model_digest"
    # unknown on one side: not a mismatch
    agg = aggregate([score("judge-a", {"data_privacy": 0.8}, digest=None)], cards,
                    allow_score_mode=True)
    assert agg.outcomes["data_privacy@1"].status == "aggregated"


def test_missing_values_abstain(cards):
    agg = aggregate([score("judge-a", {}, excluded=("data_privacy",))], cards,
                    allow_score_mode=True)
    assert agg.outcomes["data_privacy@1"].reason == "no_value: unusable score"
    failed = ChecklistResult(judge_model="judge-a", criterion_id="data_privacy",
                             question_order="original", answers={}, status="json_error",
                             latency_ms=0, attempts=3, fingerprint=StackFingerprint())
    agg = aggregate([failed], cards)
    assert agg.outcomes["data_privacy@1"].reason == "no_value: checklist status json_error"


def test_checklist_values(cards):
    r = ChecklistResult(judge_model="judge-a", criterion_id="data_privacy",
                        question_order="original",
                        answers={"q1": True, "q2": False, "q3": True, "q4": True},
                        status="ok", latency_ms=0, attempts=1, fingerprint=StackFingerprint())
    agg = aggregate([r], cards)
    assert agg.score == 0.75 and agg.outcomes["data_privacy@1"].reserves == ()
    assert agg.outcomes["data_privacy@1"].mode == "checklist"


def test_one_value_per_criterion(cards):
    with pytest.raises(ValueError, match="more than once"):
        aggregate([score("judge-a", {"data_privacy": 1.0}),
                   score("judge-b", {"data_privacy": 1.0})], cards)


def test_latest_card_wins():
    old = card("judge-a", created=datetime(2026, 1, 1, tzinfo=UTC))
    new = card("judge-a", good=(), bad=("data_privacy",))
    agg = aggregate([score("judge-a", {"data_privacy": 1.0})], [new, old],
                    allow_score_mode=True)
    assert agg.outcomes["data_privacy@1"].status == "abstained"


def test_replacement_is_a_usable_judge(cards):
    # judge-a is perfect on data_privacy, judge-b has one error: a first
    assert usable_judges("data_privacy", cards) == ["judge-a", "judge-b"]
    assert usable_judges("transparency@1", cards) == ["judge-b"]
    assert choose_replacement("data_privacy", "ollama/judge-a", cards) == "judge-b"
    assert choose_replacement("transparency", "judge-b", cards) is None
    assert choose_replacement("data_privacy", "x", cards, exclude=["judge-a"]) == "judge-b"
    assert choose_replacement("prompt_injection", "x", cards) is None


def test_score_mode_is_strict_by_default(cards):
    agg = aggregate([score("judge-a", {"data_privacy": 0.8, "relevance": 0.9})], cards)
    o = agg.outcomes
    assert o["data_privacy@1"].status == "abstained" and o["data_privacy@1"].value is None
    assert o["data_privacy@1"].reason == SCORE_MODE_NOT_ALLOWED
    assert o["relevance"].status == "exploratory"
    assert agg.score is None
