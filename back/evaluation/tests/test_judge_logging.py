"""Judge answers and evaluated text are diagnostic output, not routine logs."""

import asyncio
import json
import logging
from unittest.mock import AsyncMock

from golden.capture import mock_litellm
from jobs import eval_runner
from services import groundtruth, judge
from shared.schemas.judge import JudgeConfig, JudgeCriterion

MODEL = "ollama/test-judge"
ANSWER = "synthetic-evaluated-answer"
CRITERION = JudgeCriterion(id="transparency", label="Transparency", description="Test")
CONFIG = JudgeConfig(criteria=[CRITERION], judge_model=MODEL)


def assert_debug_only(caplog, *texts):
    for text in texts:
        assert not any(text in r.getMessage() for r in caplog.records if r.levelno >= logging.INFO)
        assert any(text in r.getMessage() for r in caplog.records if r.levelno == logging.DEBUG)


def test_eval_parse_failure_does_not_log_either_attempt_by_default(monkeypatch, caplog):
    first, retry = "synthetic-first-invalid-reply", "synthetic-second-invalid-reply"
    monkeypatch.setattr(eval_runner, "get_judge_config", AsyncMock(return_value=CONFIG))
    monkeypatch.setattr(eval_runner.aioredis, "from_url", AsyncMock(return_value=AsyncMock()))
    monkeypatch.setattr(eval_runner, "call_judge_score", AsyncMock(side_effect=[first, retry]))

    with caplog.at_level(logging.DEBUG):
        result = asyncio.run(eval_runner.evaluate_trace("trace", "generator", "question", ANSWER))

    assert result is None
    assert any(r.levelno == logging.WARNING and "JSON parse failed" in r.getMessage()
               and MODEL in r.getMessage() for r in caplog.records)
    assert_debug_only(caplog, first, retry)


def test_arena_judge_output_is_debug_only(caplog):
    raw = json.dumps({"scores": {"transparency": {"score": 1, "flag": False, "reason": ANSWER}}})
    with mock_litellm(lambda _: raw), caplog.at_level(logging.DEBUG):
        scores, excluded, _ = asyncio.run(
            judge.call_judge_for_criteria("question", ANSWER, [CRITERION], MODEL)
        )
    assert not excluded and scores[0].reason == ANSWER
    assert_debug_only(caplog, ANSWER)


def test_groundtruth_prompt_and_checklist_reply_are_debug_only(monkeypatch, caplog):
    case_id = "00000000-0000-4000-8000-000000000001"
    pool = AsyncMock()
    pool.fetchrow.return_value = {
        "id": case_id, "criterion": CRITERION.id, "prompt": "question", "response": ANSWER,
        "source": None, "expected": '{"q1": true}', "created_at": "2026-01-01T00:00:00Z",
    }
    monkeypatch.setattr(groundtruth, "get_pool", AsyncMock(return_value=pool))
    monkeypatch.setattr(groundtruth, "get_judge_config", AsyncMock(return_value=CONFIG))
    monkeypatch.setattr(groundtruth, "ollama_tags", AsyncMock(return_value=[]))
    monkeypatch.setattr(groundtruth, "ollama_version", AsyncMock(return_value=None))
    reason = "synthetic-checklist-reason"
    raw = json.dumps({"answers": {"q1": True}, "reason": reason})

    with mock_litellm(lambda _: raw), caplog.at_level(logging.DEBUG):
        result = asyncio.run(groundtruth.run_checklist(case_id, [MODEL]))

    assert result.judges[0].status == "ok" and result.judges[0].reason == reason
    assert_debug_only(caplog, ANSWER, reason)
