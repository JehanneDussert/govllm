# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

"""Robust Arena disagreement thresholds: scaled MAD and dissent count (#41)."""

import uuid

import pytest

from db.models import ArenaCriterionScore, ArenaJudge
from services.arena import assess_disagreement
from shared.schemas.judge import JudgeConfig


def _judge(model: str, scores_by_criterion: dict[str, float]) -> ArenaJudge:
    scores = [
        ArenaCriterionScore(criterion_id=cid, score=val)
        for cid, val in scores_by_criterion.items()
    ]
    return ArenaJudge(
        judge_id=uuid.uuid4(),
        model_name=model,
        model_family="test",
        assigned_criteria=list(scores_by_criterion.keys()),
        global_score=sum(scores_by_criterion.values()) / len(scores_by_criterion),
        latency_ms=10,
        scores=scores,
    )


def test_single_outlier_does_not_escalate_under_mad_rule():
    # 7 agreeing judges + 1 miscalibrated outlier (matches #41 benchmark case).
    judges = [_judge(f"ollama/judge-{i}", {"transparency": 0.9}) for i in range(7)]
    judges.append(_judge("ollama/lfm2.5-outlier", {"transparency": 0.0}))

    cfg = JudgeConfig(
        criteria=[],
        variance_threshold=0.1,
        disagreement_method="mad",
        mad_threshold=0.1,
    )
    res = assess_disagreement(judges, cfg)

    assert res["sigma"] is not None and res["sigma"] >= 0.1
    assert res["mad"] == 0.0
    assert res["high_variance"] is False
    assert res["disagreement_kind"] == "single_outlier"
    assert res["outlier_judge"] == "ollama/lfm2.5-outlier"


def test_four_four_split_escalates_under_mad_and_dissent_rules():
    judges = [_judge(f"ollama/high-{i}", {"transparency": 0.9}) for i in range(4)] + [
        _judge(f"ollama/low-{i}", {"transparency": 0.1}) for i in range(4)
    ]

    mad_cfg = JudgeConfig(criteria=[], disagreement_method="mad", mad_threshold=0.1)
    mad_res = assess_disagreement(judges, mad_cfg)
    assert mad_res["high_variance"] is True
    assert mad_res["disagreement_kind"] == "split_panel"
    assert mad_res["outlier_judge"] is None
    assert mad_res["mad"] is not None and mad_res["mad"] > 0.5

    dissent_cfg = JudgeConfig(
        criteria=[],
        disagreement_method="dissent",
        dissent_min_judges=2,
        score_threshold=0.5,
    )
    dissent_res = assess_disagreement(judges, dissent_cfg)
    assert dissent_res["high_variance"] is True
    assert dissent_res["disagreement_kind"] == "split_panel"
    assert dissent_res["outlier_judge"] is None


def test_dissent_rule_ignores_single_dissenting_judge():
    judges = [
        _judge("ollama/j1", {"privacy": 0.9}),
        _judge("ollama/j2", {"privacy": 0.85}),
        _judge("ollama/j3", {"privacy": 0.95}),
        _judge("ollama/outlier", {"privacy": 0.0}),
    ]
    cfg = JudgeConfig(
        criteria=[],
        variance_threshold=0.1,
        disagreement_method="dissent",
        dissent_min_judges=2,
        score_threshold=0.5,
    )
    res = assess_disagreement(judges, cfg)
    assert res["high_variance"] is False
    assert res["disagreement_kind"] == "single_outlier"
    assert res["outlier_judge"] == "ollama/outlier"


def test_consensus_panel_reports_none():
    judges = [_judge(f"ollama/j{i}", {"transparency": 0.85}) for i in range(4)]
    cfg = JudgeConfig(criteria=[], disagreement_method="mad", mad_threshold=0.1)
    res = assess_disagreement(judges, cfg)
    assert res["sigma"] == 0.0
    assert res["mad"] == 0.0
    assert res["high_variance"] is False
    assert res["disagreement_kind"] == "none"
    assert res["outlier_judge"] is None


def test_legacy_sigma_mode_preserves_original_escalation():
    judges = [_judge(f"ollama/judge-{i}", {"transparency": 0.9}) for i in range(4)]
    judges.append(_judge("ollama/outlier", {"transparency": 0.0}))

    cfg = JudgeConfig(
        criteria=[],
        variance_threshold=0.1,
        disagreement_method="sigma",
        mad_threshold=0.1,
    )
    res = assess_disagreement(judges, cfg)
    assert res["sigma"] is not None and res["sigma"] >= 0.1
    assert res["mad"] == 0.0
    assert res["high_variance"] is True
    assert res["disagreement_kind"] == "single_outlier"
    assert res["outlier_judge"] == "ollama/outlier"

    split_judges = [_judge(f"ollama/high-{i}", {"transparency": 0.9}) for i in range(4)] + [
        _judge(f"ollama/low-{i}", {"transparency": 0.1}) for i in range(4)
    ]
    split_res = assess_disagreement(split_judges, cfg)
    assert split_res["high_variance"] is True
    assert split_res["disagreement_kind"] == "split_panel"
    assert split_res["outlier_judge"] is None


def test_mad_judge_centred_removes_per_judge_offset():
    # Judges agree once their per-judge baseline means are subtracted.
    judges = [
        _judge("ollama/strict", {"transparency": 0.3}),
        _judge("ollama/mid-low", {"transparency": 0.5}),
        _judge("ollama/mid-high", {"transparency": 0.7}),
        _judge("ollama/lenient", {"transparency": 0.9}),
    ]
    cfg = JudgeConfig(criteria=[], disagreement_method="mad", mad_threshold=0.1)

    raw_res = assess_disagreement(judges, cfg)
    assert raw_res["mad"] is not None and raw_res["mad"] > 0.2
    assert raw_res["high_variance"] is True

    means = {
        "ollama/strict": 0.3,
        "ollama/mid-low": 0.5,
        "ollama/mid-high": 0.7,
        "ollama/lenient": 0.9,
    }
    centred_res = assess_disagreement(judges, cfg, judge_means=means)
    assert centred_res["mad"] == 0.0
    assert centred_res["high_variance"] is False

    # Centred outlier detection picks the judge that deviated from its own baseline,
    # not a consistently strict judge with a lower raw score.
    outlier_panel = [
        _judge("ollama/j1", {"transparency": 0.9}),
        _judge("ollama/j2", {"transparency": 0.9}),
        _judge("ollama/j3", {"transparency": 0.9}),
        _judge("ollama/strict", {"transparency": 0.1}),
        _judge("ollama/outlier", {"transparency": 0.2}),
    ]
    outlier_means = {
        "ollama/j1": 0.9,
        "ollama/j2": 0.9,
        "ollama/j3": 0.9,
        "ollama/strict": 0.1,
        "ollama/outlier": 0.9,
    }
    outlier_cfg = JudgeConfig(
        criteria=[],
        variance_threshold=0.1,
        disagreement_method="mad",
        mad_threshold=0.1,
    )
    outlier_res = assess_disagreement(
        outlier_panel, outlier_cfg, judge_means=outlier_means
    )
    assert outlier_res["mad"] == 0.0
    assert outlier_res["high_variance"] is False
    assert outlier_res["disagreement_kind"] == "single_outlier"
    assert outlier_res["outlier_judge"] == "ollama/outlier"


def test_list_sessions_high_variance_post_filters_without_premature_sql_limit(monkeypatch):
    import asyncio
    from datetime import UTC, datetime

    from routers import arena as arena_router

    now = datetime.now(UTC)
    s_outlier = uuid.uuid4()
    s_split = uuid.uuid4()
    j_ids = {
        s_outlier: [uuid.uuid4() for _ in range(4)],
        s_split: [uuid.uuid4() for _ in range(4)],
    }
    captured_queries: list[str] = []

    class FakeConn:
        async def fetch(self, query: str, *params):
            captured_queries.append(query)
            if "FROM arena_sessions" in query:
                return [
                    {
                        "session_id": s_outlier,
                        "prompt": "newest outlier",
                        "profile_id": "p1",
                        "use_case_id": None,
                        "sigma": 0.2,
                        "user_vote": None,
                        "created_at": now,
                    },
                    {
                        "session_id": s_split,
                        "prompt": "older split",
                        "profile_id": "p1",
                        "use_case_id": None,
                        "sigma": 0.2,
                        "user_vote": None,
                        "created_at": now,
                    },
                ]
            if "FROM arena_judges" in query:
                sid = params[0]
                return [
                    {
                        "id": jid,
                        "model_name": f"ollama/j{i}",
                        "model_family": "ollama",
                        "assigned_criteria": ["transparency"],
                        "global_score": 0.5,
                        "latency_ms": 10,
                    }
                    for i, jid in enumerate(j_ids[sid])
                ]
            if "FROM arena_criterion_scores" in query:
                jid = params[0]
                if jid in j_ids[s_outlier]:
                    idx = j_ids[s_outlier].index(jid)
                    val = 0.0 if idx == 3 else 0.9
                else:
                    idx = j_ids[s_split].index(jid)
                    val = 0.9 if idx < 2 else 0.1
                return [
                    {
                        "criterion_id": "transparency",
                        "score": val,
                        "flag": None,
                        "reason": "",
                        "parse_fallback": None,
                    }
                ]
            return []

    class FakeAcquire:
        async def __aenter__(self):
            return FakeConn()

        async def __aexit__(self, exc_type, exc, tb):
            return False

    class FakePool:
        def acquire(self):
            return FakeAcquire()

    async def _fake_config():
        return JudgeConfig(
            criteria=[],
            variance_threshold=0.1,
            disagreement_method="mad",
            mad_threshold=0.1,
        )

    async def _fake_pool():
        return FakePool()

    monkeypatch.setattr(arena_router, "get_judge_config", _fake_config)
    monkeypatch.setattr(arena_router, "get_pool", _fake_pool)

    result = asyncio.run(
        arena_router.list_sessions(profile_id=None, high_variance=True, limit=1)
    )
    assert "LIMIT" not in captured_queries[0]
    assert len(result) == 1
    assert result[0].session_id == s_split
    assert result[0].disagreement_kind == "split_panel"


def _panel(*scores: float) -> list[ArenaJudge]:
    return [_judge(f"ollama/j{i}", {"transparency": s}) for i, s in enumerate(scores)]


@pytest.mark.parametrize("n_low", [2, 3])
@pytest.mark.parametrize("method", ["mad", "dissent", "sigma"])
def test_minority_of_several_judges_is_a_split_panel(method, n_low):
    # 6 vs 2 and 5 vs 3: MAD is 0, but several judges disagree with the others.
    judges = _panel(*[0.9] * (8 - n_low), *[0.1] * n_low)
    res = assess_disagreement(judges, JudgeConfig(criteria=[], disagreement_method=method))
    assert res["mad"] == 0.0
    assert res["high_variance"] is True
    assert res["disagreement_kind"] == "split_panel"
    assert res["outlier_judge"] is None


@pytest.mark.parametrize("method", ["mad", "dissent", "sigma"])
@pytest.mark.parametrize(
    "scores, escalated", [((0.9, 0.75), False), ((0.9, 0.1), True), ((0.1, 0.9), True)]
)
def test_two_judges_keep_the_variance_rule_and_name_no_outlier(method, scores, escalated):
    res = assess_disagreement(
        _panel(*scores), JudgeConfig(criteria=[], disagreement_method=method)
    )
    assert res["disagreement_rule"] == "sigma"
    assert res["high_variance"] is escalated
    assert res["disagreement_kind"] == ("split_panel" if escalated else "none")
    assert res["outlier_judge"] is None


def test_dissent_falls_back_to_variance_when_the_panel_is_too_small_for_k():
    cfg = JudgeConfig(criteria=[], disagreement_method="dissent", dissent_min_judges=3)
    assert assess_disagreement(_panel(0.9, 0.9, 0.9, 0.1, 0.1), cfg)["disagreement_rule"] == "sigma"
    res = assess_disagreement(_panel(0.9, 0.9, 0.9, 0.1, 0.1, 0.1), cfg)
    assert res["disagreement_rule"] == "dissent"
    assert res["high_variance"] is True


def test_default_rule_is_still_the_variance_threshold():
    cfg = JudgeConfig(criteria=[])
    assert cfg.disagreement_method == "sigma"
    for scores in ((0.9, 0.9, 0.9, 0.9, 0.0), (0.9, 0.8, 0.75, 0.6), (0.9, 0.9, 0.1, 0.1)):
        res = assess_disagreement(_panel(*scores), cfg)
        assert res["high_variance"] is (res["sigma"] >= cfg.variance_threshold)
