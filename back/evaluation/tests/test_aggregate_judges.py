# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""aggregate_judges: which evaluations count in the aggregates (services/scores.retained)."""

from services.scores import retained
from shared.schemas.judge import JudgeConfig

E = [
    {"score": 0.9, "ts": "t1", "judges": ["ollama/a"]},
    {"score": 0.3, "ts": "t2", "judges": ["ollama/severe"]},
    {"score": 0.8, "ts": "t3", "judges": ["ollama/a", "ollama/b"]},  # panel: two judges
    {"score": 0.7, "ts": "t4", "judges": None},  # unknown judge
    {"score": 0.6, "ts": "t5"},  # cache entry written before the field existed
]


def test_none_keeps_every_entry():
    assert retained(E, None) == E


def test_list_keeps_entries_whose_judges_are_all_listed():
    assert [e["ts"] for e in retained(E, ["ollama/a", "ollama/b"])] == ["t1", "t3"]


def test_a_panel_entry_with_one_unlisted_judge_is_left_out():
    assert [e["ts"] for e in retained(E, ["ollama/a"])] == ["t1"]


def test_unknown_judges_are_left_out_once_a_list_is_set():
    assert all(e.get("judges") for e in retained(E, ["ollama/a", "ollama/b", "ollama/severe"]))


def test_empty_list_keeps_nothing():
    assert retained(E, []) == []


def test_default_is_every_judge():
    assert JudgeConfig.model_fields["aggregate_judges"].default is None
