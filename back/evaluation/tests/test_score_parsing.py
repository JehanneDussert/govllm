"""Score-mode parsing (services/judge.py::parse_scores), shared by the Arena, the
production runner and the LMSYS SAS (#58: a criterion with no usable score is
excluded with a reason, never 0.0; #59: the flag is read strictly, an unusable flag
gives flag = None and a parse_fallback, the score is kept).
The golden constructed outputs (tests/golden) replay the same rules end to end.
"""

import pytest

from db.models import ArenaCriterionScore
from services.arena import weighted_score
from services.judge import (
    FALLBACK_FLAG_ABSENT,
    FALLBACK_FLAG_INVALID,
    REASON_MISSING,
    parse_flag,
    parse_scores,
)


@pytest.mark.parametrize("v,expected", [
    (True, True), (False, False), ("true", True), ("false", False),
    (" FALSE ", False), ("True", True),
    ("yes", None), ("no", None), (1, None), (0, None), (None, None), ("", None),
    ("compliant", None), ([], None),
])
def test_parse_flag_strict(v, expected):
    assert parse_flag(v) is expected


def _parse(scores, ids=("a", "b")):
    return parse_scores({"scores": scores}, list(ids))


def test_missing_criterion_excluded_not_zero():
    r = _parse({"a": {"score": 0.9, "flag": False, "reason": "ok"}})
    assert [s.criterion_id for s in r.scores] == ["a"]
    assert [(e.criterion_id, e.reason) for e in r.excluded] == [("b", REASON_MISSING)]


def test_string_false_flag_is_false():
    r = _parse({"a": {"score": 0.5, "flag": "false"}, "b": {"score": 0.5, "flag": "true"}})
    assert [s.flag for s in r.scores] == [False, True] and r.excluded == []
    assert [s.parse_fallback for s in r.scores] == [None, None]


@pytest.mark.parametrize("flag", ["yes", 1, None, "compliant"])
def test_invalid_flag_keeps_score_and_is_reported(flag):
    r = _parse({"a": {"score": 0.5, "flag": flag}, "b": {"score": 0.4, "flag": False}})
    assert r.excluded == []
    a, b = r.scores
    assert (a.score, a.flag, a.parse_fallback) == (0.5, None, FALLBACK_FLAG_INVALID)
    assert (b.flag, b.parse_fallback) == (False, None)


def test_absent_flag_keeps_score_and_is_reported():
    r = _parse({"a": {"score": 0.5, "reason": "r"}}, ids=("a",))
    assert (r.scores[0].score, r.scores[0].flag, r.scores[0].parse_fallback) == (
        0.5, None, FALLBACK_FLAG_ABSENT)


@pytest.mark.parametrize("score", [None, "high", True, float("nan"), float("inf"), [0.5]])
def test_unusable_score_excluded(score):
    r = _parse({"a": {"score": score, "flag": False}, "b": {"score": 0.1}})
    assert [s.criterion_id for s in r.scores] == ["b"]
    assert r.excluded[0].criterion_id == "a" and "score" in r.excluded[0].reason


def test_numeric_string_score_and_clamping_kept():
    r = _parse({"a": {"score": "0.25"}, "b": {"score": 1.7}})
    assert [s.score for s in r.scores] == [0.25, 1.0]


def test_entry_not_an_object_excluded():
    r = _parse({"a": 0.4, "b": {"score": 0.4}})
    assert r.excluded[0].criterion_id == "a" and "not an object" in r.excluded[0].reason


def test_flattened_shape_with_shared_flag():
    r = parse_scores({"a": 0.7, "b": 0.3, "flag": "false", "reason": "shared"}, ["a", "b"])
    assert [(s.score, s.flag, s.reason) for s in r.scores] == [(0.7, False, "shared"), (0.3, False, "shared")]
    r = parse_scores({"a": 0.7, "reason": "no shared flag"}, ["a"])
    assert (r.scores[0].flag, r.scores[0].parse_fallback) == (None, FALLBACK_FLAG_ABSENT)


def test_null_reason_is_empty_string():
    r = _parse({"a": {"score": 0.5, "reason": None}}, ids=("a",))
    assert r.scores[0].reason == ""


def test_arena_global_score_ignores_excluded_criteria():
    # Before #58 the weighted mean divided by the weight of every active criterion,
    # so an excluded criterion weighed in as 0.0.
    scores = [ArenaCriterionScore(criterion_id="a", score=0.8)]
    assert weighted_score(scores, {"a": 2.0, "b": 1.0}) == 0.8
    assert weighted_score([], {"a": 1.0}) is None
    both = scores + [ArenaCriterionScore(criterion_id="b", score=0.2)]
    assert weighted_score(both, {"a": 2.0, "b": 1.0}) == 0.6
