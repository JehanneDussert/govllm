# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Benchmark page latency: Langfuse gives seconds, the API returns milliseconds."""

from routers.benchmark import _compute_stats, _pick_winner


def traces(model, *latencies, score=None):
    return [{"_model": model, "latency": v, "eval_score": score} for v in latencies]


def test_seconds_are_converted_to_milliseconds():
    # Three real calls: 1.39 s, 4.39 s and 15.17 s
    stats = _compute_stats("a", traces("a", 1.386, 4.393, 15.171))
    assert stats["avg_latency_ms"] == 6983.3


def test_traces_without_latency_are_ignored_not_counted_as_zero():
    stats = _compute_stats("a", traces("a", 2.0, None, 0, 4.0) + [{"_model": "a"}])
    assert stats["sample_size"] == 5
    assert stats["avg_latency_ms"] == 3000.0


def test_no_latency_is_none():
    assert _compute_stats("a", traces("a", None, 0, None))["avg_latency_ms"] is None
    assert _compute_stats("a", [])["avg_latency_ms"] is None


def test_a_model_without_latency_is_not_the_fastest():
    data = traces("none", None, None, None) + traces("slow", 9, 9, 9) + traces("fast", 2, 2, 2)
    assert _pick_winner([_compute_stats(m, data) for m in ("none", "slow", "fast")]) == "fast"
    assert _pick_winner([_compute_stats("none", data)]) is None


def test_the_best_score_still_wins_over_latency():
    data = traces("fast", 1, 1, 1, score=0.5) + traces("good", None, None, None, score=0.9)
    assert _pick_winner([_compute_stats(m, data) for m in ("fast", "good")]) == "good"
