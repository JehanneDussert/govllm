# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""aggregate_judges: a miscalibrated judge can be kept out of the aggregates.

Reproduces the artifact seen in production on 2026-12-12 (use case `analysis`): lfm2.5 was
recommended by AUTO routing although every other judge ranks it near the bottom. Cause:
lfm2.5 is also a judge, far harsher than the others (mean ~0.3-0.5 vs ~0.9). Self-judged
results are excluded, so its harsh scores lowered every generator's mean except its own.
Here SEVERE plays lfm2.5 (generator and harsh judge), OTHER a regular generator.
"""

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.asyncio

SEVERE = "ollama/test-generator"  # generator and harsh judge (the lfm2.5 role)
OTHER = "ollama/test-other"
FAIR = "ollama/test-fair-judge"  # a regular judge, not a routable model


async def _insert(model, use_case, score, judge, *, self_judged=False, minutes_ago=0):
    from db.database import get_pool

    pool = await get_pool()
    await pool.execute(
        """INSERT INTO eval_results (trace_id, model, use_case_id, profile_id, composite_score,
                                     criteria_scores, evaluated_at, self_judged, judges)
           VALUES ($1, $2, $3, 'p', $4, $5::jsonb, $6, $7, $8)""",
        str(uuid.uuid4()), model, use_case, score,
        json.dumps([{"criterion_id": "relevance", "score": score, "flag": False, "reason": ""}]),
        datetime.now(timezone.utc) - timedelta(minutes=minutes_ago), self_judged, [judge],
    )


async def _seed(use_case):
    for i in range(6):
        # SEVERE's answers: fair judge 0.85; its harsh self-judgments are excluded anyway
        await _insert(SEVERE, use_case, 0.85, FAIR, minutes_ago=30 - i)
        await _insert(SEVERE, use_case, 0.30, SEVERE, self_judged=True, minutes_ago=30 - i)
        # OTHER's answers: fair judge 0.95, harsh judge 0.30 (counted: not self-judged)
        await _insert(OTHER, use_case, 0.95, FAIR, minutes_ago=30 - i)
        await _insert(OTHER, use_case, 0.30, SEVERE, minutes_ago=30 - i)


async def test_harsh_judge_artifact_and_its_removal():
    from routers.matrix import get_routing
    from services.judge_config import get_judge_config, save_judge_config

    config = await get_judge_config()
    await _seed(config.active_use_case_id)

    # Default (every judge): the artifact. SEVERE 0.85 > OTHER (0.95 + 0.30) / 2 = 0.625
    r = await get_routing()
    by_model = {m["model"]: m for m in r["models"]}
    assert r["recommended"] == SEVERE
    assert by_model[SEVERE]["sample_size"] == 6 and by_model[OTHER]["sample_size"] == 12

    # Harsh judge left out of the aggregates: OTHER 0.95 > SEVERE 0.85
    await save_judge_config(config.model_copy(update={"aggregate_judges": [FAIR]}))
    r = await get_routing()
    by_model = {m["model"]: m for m in r["models"]}
    assert r["recommended"] == OTHER
    assert by_model[OTHER]["avg_score"] == pytest.approx(0.95)
    assert by_model[OTHER]["sample_size"] == 6


async def test_rows_with_unknown_judges_leave_once_a_list_is_set():
    from routers.matrix import _get_scores_for_model
    from services.judge_config import get_judge_config, save_judge_config
    from db.database import get_pool

    config = await get_judge_config()
    uc = config.active_use_case_id
    await _seed(uc)
    pool = await get_pool()
    await pool.execute("UPDATE eval_results SET judges = NULL WHERE model = $1", OTHER)
    assert (await _get_scores_for_model(OTHER, uc))["sample_size"] == 12  # default: all kept
    await save_judge_config(config.model_copy(update={"aggregate_judges": [FAIR, SEVERE]}))
    assert (await _get_scores_for_model(OTHER, uc))["sample_size"] == 0


async def test_new_results_carry_their_judges(simulated_judge):
    """eval_runner stores the judges used with the result."""
    from db.database import get_pool
    from jobs.eval_runner import evaluate_trace
    from services.judge_config import get_judge_config

    config = await get_judge_config()
    await evaluate_trace(str(uuid.uuid4()), OTHER, "question", "answer")
    pool = await get_pool()
    judges = await pool.fetchval("SELECT judges FROM eval_results WHERE model = $1", OTHER)
    assert list(judges) == [config.judge_model]
