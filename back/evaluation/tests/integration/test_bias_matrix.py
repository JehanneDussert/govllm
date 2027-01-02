# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Issue #150: the bias matrix works with no filter, with either filter, and with both."""

import pytest

pytestmark = pytest.mark.asyncio


async def _insert(profile, criterion, score):
    from db.database import get_pool

    pool = await get_pool()
    session = await pool.fetchval(
        "INSERT INTO arena_sessions (prompt, profile_id) VALUES ('p', $1) RETURNING session_id", profile
    )
    judge = await pool.fetchval(
        """INSERT INTO arena_judges (session_id, model_name, model_family, assigned_criteria)
           VALUES ($1, 'ollama/test-generator', 'test', $2) RETURNING id""",
        session, [criterion],
    )
    await pool.execute(
        "INSERT INTO arena_criterion_scores (session_id, judge_id, criterion_id, score) VALUES ($1, $2, $3, $4)",
        session, judge, criterion, score,
    )


async def test_bias_matrix_and_its_export_accept_every_combination_of_filters():
    from routers.arena import bias_matrix, export_bias_matrix

    await _insert("legal", "transparency", 0.1)
    await _insert("legal", "fairness", 0.3)
    await _insert("health", "transparency", 0.8)

    for profile, criterion, mean, size in [
        (None, None, 0.4, 3),
        ("legal", None, 0.2, 2),
        (None, "transparency", 0.45, 2),
        ("legal", "transparency", 0.1, 1),
    ]:
        matrix = await bias_matrix(profile_id=profile, criterion_id=criterion)
        assert [(c.mean_score, c.sample_size) for c in matrix.cells] == [(mean, size)], (profile, criterion)

        export = await export_bias_matrix(profile_id=profile, criterion_id=criterion)
        text = "".join([part async for part in export.body_iterator])
        assert text.splitlines()[1:] == [f"test,ollama/test-generator,{mean},{size},True"], (profile, criterion)
