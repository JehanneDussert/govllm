"""A model never judges its own answers (#36).

substitute_judge (services/routing.py) picks another judge of the effective panel,
else the fallback judge (JudgeConfig.fallback_judge_model), and refuses only when the
fallback is the generator too;
plan_dispatch (jobs/eval_runner.py) and sas_judge (services/lifecycle.py) apply it
at the two points where a generator's answers are judged. Pure functions, no I/O.
"""

import pytest

from jobs.eval_runner import plan_dispatch
from services.lifecycle import SelfJudgingRefused, sas_judge
from services.routing import substitute_judge
from test_routing import _config, _panel


def _active(cfg):
    return [c for c in cfg.criteria if c.enabled]


def _plan(cfg, generator, uc_prompt="UC"):
    plan, subs = plan_dispatch(cfg, _active(cfg), generator, uc_prompt)
    return [([c.id for c in crits], j, sp) for crits, j, sp in plan], subs


# ── substitute_judge ─────────────────────────────────────────────────────────

def test_requested_judge_kept_when_not_the_generator():
    assert substitute_judge("ollama/G", "ollama/M", ["ollama/G"]) == "ollama/G"


def test_first_other_candidate_when_judge_is_generator():
    assert substitute_judge("ollama/M", "M", ["ollama/M", "ollama/X", "ollama/Y"]) == "ollama/X"


def test_fallback_when_no_other_panel_judge():
    assert substitute_judge("ollama/M", "ollama/M", ["OLLAMA/m"], "ollama/F") == "ollama/F"


def test_panel_judge_preferred_over_fallback():
    assert substitute_judge("ollama/M", "M", ["ollama/M", "ollama/X"], "ollama/F") == "ollama/X"


def test_none_when_fallback_is_the_generator_too():
    assert substitute_judge("ollama/M", "ollama/M", ["OLLAMA/m"], "m") is None
    assert substitute_judge("ollama/M", "ollama/M", ["OLLAMA/m"]) is None


def test_default_fallback_is_gemma4():
    assert _config().fallback_judge_model == "ollama/gemma4:e4b"


# ── plan_dispatch (production runner) ────────────────────────────────────────

def test_no_panel_no_conflict():
    plan, subs = _plan(_config(), "M")
    assert plan == [(["a", "b"], "G", "UC")] and subs == []


def test_no_panel_generator_is_global_judge_fallback_used():
    plan, subs = _plan(_config(), "G")
    assert plan == [(["a", "b"], "ollama/gemma4:e4b", "UC")]
    assert len(subs) == 1
    assert subs[0].criteria == ["a", "b"] and subs[0].requested_judge == "G"
    assert subs[0].used_judge == "ollama/gemma4:e4b" and "fallback judge used" in subs[0].reason


def test_no_panel_generator_is_global_and_fallback_judge_refused():
    cfg = _config().model_copy(update={"fallback_judge_model": "G"})
    plan, subs = _plan(cfg, "G")
    assert plan == []
    assert len(subs) == 1 and subs[0].used_judge is None
    assert "fallback judge is the generator too" in subs[0].reason


def test_panel_member_is_generator_replaced_by_other_member():
    cfg = _config([_panel("p1", ("X", "a"), ("Y", "b"))])
    plan, subs = _plan(cfg, "X")
    assert plan == [(["a"], "Y", "UC"), (["b"], "Y", "UC")]
    assert [(s.criteria, s.requested_judge, s.used_judge) for s in subs] == [(["a"], "X", "Y")]
    assert "another judge of the effective panel" in subs[0].reason


def test_global_fallback_is_generator_replaced_by_member():
    cfg = _config([_panel("p1", ("X", "a"))])
    plan, subs = _plan(cfg, "G")
    assert plan == [(["a"], "X", "UC"), (["b"], "X", "UC")]
    assert [(s.criteria, s.requested_judge, s.used_judge) for s in subs] == [(["b"], "G", "X")]


def test_persona_prompt_kept_on_substitution():
    cfg = _config([_panel("p1", ("X", "a"), ("Y", "b"))])
    cfg.panels[0].judges[0].persona_prompt = "persona-X"
    plan, _ = _plan(cfg, "X")
    assert plan[0] == (["a"], "Y", "UC\npersona-X")


# ── sas_judge (LMSYS SAS) ────────────────────────────────────────────────────

def test_sas_judge_unchanged_when_model_is_not_the_judge():
    assert sas_judge(_config(), "M", "p1") == ("G", None)


def test_sas_judge_substituted_from_effective_panel():
    cfg = _config([_panel("p1", ("X", "a"))])
    judge, sub = sas_judge(cfg, "G", "p1")
    assert judge == "X"
    assert sub.requested_judge == "G" and sub.used_judge == "X" and sub.criteria == ["a", "b"]


def test_sas_judge_fallback_when_no_other_judge():
    judge, sub = sas_judge(_config(), "G", "p1")
    assert judge == "ollama/gemma4:e4b" and sub.used_judge == judge
    assert "fallback judge used" in sub.reason


def test_sas_judge_refused_when_fallback_is_the_model_too():
    cfg = _config().model_copy(update={"fallback_judge_model": "G"})
    with pytest.raises(SelfJudgingRefused, match="cannot judge its own answers"):
        sas_judge(cfg, "G", "p1")
