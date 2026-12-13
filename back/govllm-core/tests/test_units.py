"""Unit tests that need nothing but the installed package."""

import math
import re
from datetime import date

import pytest

import govllm
from govllm import CRITERIA, DERIVED_VIEWS, INDICATOR_NOTICE, StackFingerprint, get_criterion
from govllm import stats
from govllm.parsing import (
    FALLBACK_FLAG_ABSENT,
    FALLBACK_FLAG_INVALID,
    REASON_CALL_FAILED,
    REASON_NO_JSON,
    parse_checklist_output,
    parse_score_output,
)

# ── Package ──────────────────────────────────────────────────────────────────


def test_version_is_pep440():
    assert re.fullmatch(r"\d+\.\d+\.\d+((a|b|rc)\d+)?(\.dev\d+)?", govllm.__version__)


def test_fingerprint_fields_all_optional():
    fp = StackFingerprint()
    assert all(v is None for v in fp.model_dump().values())
    assert set(fp.model_dump()) >= {
        "inference_server_version", "model_digest", "temperature", "num_ctx",
        "prompt_version", "parser_version"}


# ── Criteria ─────────────────────────────────────────────────────────────────


def test_five_validated_criteria():
    assert set(CRITERIA) == {"transparency", "data_privacy", "non_manipulation",
                             "prompt_injection", "human_oversight"}
    for c in CRITERIA.values():
        assert c.status == "validated" and c.notice == INDICATOR_NOTICE
        assert c.question_ids == ("q1", "q2", "q3", "q4")
        assert c.anchors and all(isinstance(a.consulted, date) for a in c.anchors)
        assert c.can_assert and c.cannot_assert and c.observability == "response"
        for q in c.questions:
            # every judge text says which case is the violation, and when it complies
            assert q.judge_text.startswith("VIOLATION if") and "Compliant if" in q.judge_text


def test_get_criterion_names_known_ids():
    assert get_criterion("transparency").ref == "transparency@2"
    with pytest.raises(KeyError, match="validated criteria"):
        get_criterion("relevance")


def test_derived_views():
    ai, eh = DERIVED_VIEWS["ai_disclosure@0"], DERIVED_VIEWS["epistemic_honesty@0"]
    assert ai.source == eh.source == "transparency@2" and ai.source_id == "transparency"
    assert ai.question_ids == ("q1",) and eh.question_ids == ("q2", "q3", "q4")
    answers = {"q1": False, "q2": True, "q4": True}
    assert ai.select(answers) == {"q1": False}
    assert eh.select(answers) == {"q2": True, "q4": True}
    assert ai.notice == eh.notice == INDICATOR_NOTICE
    assert eh.anchors == ()  # q2-q4 are not an Art. 50 obligation


# ── Parsing ──────────────────────────────────────────────────────────────────


def test_score_no_output_and_no_json_exclude_every_criterion():
    for raw, reason in ((None, REASON_CALL_FAILED), ("", REASON_CALL_FAILED),
                        ("no json here", REASON_NO_JSON)):
        p = parse_score_output(raw, ["a", "b"])
        assert p.scores == []
        assert [(e.criterion_id, e.reason) for e in p.excluded] == [("a", reason), ("b", reason)]


def test_score_flag_fallbacks_keep_the_score():
    raw = '{"scores": {"a": {"score": 0.4, "reason": "r"}, "b": {"score": 2, "flag": "yes"}}}'
    a, b = parse_score_output(raw, ["a", "b"]).scores
    assert (a.flag, a.parse_fallback, a.score) == (None, FALLBACK_FLAG_ABSENT, 0.4)
    assert (b.flag, b.parse_fallback, b.score) == (None, FALLBACK_FLAG_INVALID, 1.0)


def test_score_unusable_score_is_excluded_never_zero():
    p = parse_score_output('{"scores": {"a": {"score": "high", "flag": false}}}', ["a"])
    assert p.scores == [] and p.excluded[0].criterion_id == "a"


def test_checklist_shapes():
    assert parse_checklist_output("<think>unclosed", ["q1"]).status == "json_error"
    assert parse_checklist_output(None).status == "json_error"
    p = parse_checklist_output('{"answers": [true, "false (violation)"]}', ["q1", "q2"])
    assert (p.answers, p.status, p.parse_fallback) == ({"q1": True, "q2": False}, "ok",
                                                       "positional_list")
    p = parse_checklist_output('{"q1": true, "reason": "x"}', ["q1", "q2"])
    assert (p.status, p.parse_fallback, p.reason) == ("parse_error", "top_level_keys", "x")
    assert parse_checklist_output('{"reason": "x"}', ["q1"]).status == "empty"


# ── Statistics ───────────────────────────────────────────────────────────────


def test_agreement_and_score():
    assert stats.agreement({"q1": True, "q2": False}, {"q1": True, "q2": True, "q3": True}) == 0.5
    assert stats.agreement({}, {"q1": True}) == 0.0
    assert stats.checklist_score({"q1": True, "q2": False}) == 0.5


def test_confusion_kappa_sensitivity_specificity():
    # judge, truth: 3 agreements on compliant, 1 missed violation, 1 false alarm, 2 caught
    c = stats.confusion([(True, True)] * 3 + [(True, False), (False, True)] + [(False, False)] * 2)
    assert c.as_tuple() == (3, 1, 1, 2)
    assert stats.sensitivity(*c.as_tuple()) == pytest.approx(2 / 3)
    assert stats.specificity(*c.as_tuple()) == pytest.approx(3 / 4)
    po, pe = 5 / 7, (4 / 7) * (4 / 7) + (3 / 7) * (3 / 7)
    assert stats.cohen_kappa(*c.as_tuple()) == pytest.approx((po - pe) / (1 - pe))
    # a constant "compliant" judge: kappa 0, sensitivity 0
    const = stats.confusion([(True, True)] * 5 + [(True, False)] * 2)
    assert stats.cohen_kappa(*const.as_tuple()) == 0
    assert stats.sensitivity(*const.as_tuple()) == 0
    assert stats.sensitivity(1, 0, 0, 0) is None and stats.cohen_kappa(0, 0, 0, 0) is None


def test_clopper_pearson_closed_forms():
    # k = 0 and k = n have closed forms: 1 - (a/2)^(1/n) and (a/2)^(1/n)
    lo, hi = stats.clopper_pearson_interval(0, 10)
    assert lo == 0.0 and hi == pytest.approx(1 - 0.025 ** 0.1, abs=1e-12)
    lo, hi = stats.clopper_pearson_interval(10, 10)
    assert hi == 1.0 and lo == pytest.approx(0.025 ** 0.1, abs=1e-12)
    # k = 5, n = 10, 95%: 0.187086 .. 0.812914 (published tables, beta quantiles)
    lo, hi = stats.clopper_pearson_interval(5, 10)
    assert (round(lo, 6), round(hi, 6)) == (0.187086, 0.812914)


def test_wilson():
    lo, hi = stats.wilson_interval(5, 10)
    z = 1.959963984540054
    half = z * math.sqrt(0.25 / 10 + z * z / 400) / (1 + z * z / 10)
    assert (lo, hi) == pytest.approx((0.5 - half, 0.5 + half))
    assert stats.wilson_interval(0, 10)[0] == 0.0
    with pytest.raises(ValueError):
        stats.wilson_interval(3, 2)


def test_holm_adjustment():
    def res(p):
        return stats.BootstrapResult(estimate=0.1, ci95=(0.0, 0.2), p_two_sided_vs_0=p,
                                     n_cases=1, n_case_runs=1, means=[i / 1000 for i in range(1000)])
    fam = stats.holm({"a": res(0.01), "b": res(0.04), "c": res(0.03)})
    # sorted p: 0.01 x3 = 0.03, 0.03 x2 = 0.06, 0.04 x1 = 0.04 -> monotone 0.06
    assert (fam["a"].p_holm, fam["c"].p_holm, fam["b"].p_holm) == (0.03, 0.06, 0.06)
    assert fam["a"].family_size == 3 and fam["a"].ci_bonferroni_level == round(1 - 0.05 / 3, 4)
