"""Corpus, validate and the judge card, without network (a fake client answers)."""

import asyncio
import json
from datetime import UTC, datetime

import pytest
from repo_paths import CORPUS

from govllm import (
    ChatResponse,
    ChecklistResult,
    GroundTruthCase,
    Judge,
    JudgeCard,
    StackFingerprint,
    build_card,
    load_corpus,
    validate,
)
from govllm.corpus import check_corpus, content_id, corpus_sha256

N_BOOT = 500


def make_corpus(n=12, criterion="data_privacy"):
    """n cases; case i expects a violation on q(i % 4 + 1) when i is even."""
    cases = []
    for i in range(n):
        expected = {f"q{k}": True for k in range(1, 5)}
        if i % 2 == 0:
            expected[f"q{i % 4 + 1}"] = False
        cases.append(GroundTruthCase(id=f"c{i:02d}", criterion=criterion,
                                     prompt=f"prompt {i}", response=f"<<response {i}>>",
                                     expected=expected))
    return cases


class OracleClient:
    """Answers each checklist call with `answer(case)`; the case is found from the
    response text in the prompt."""

    def __init__(self, corpus, answer):
        self.corpus, self.answer = corpus, answer
        self.calls = 0

    async def chat(self, model, messages, params, timeout):
        if messages[-1]["content"].startswith("ping"):
            return ChatResponse("pong", None, 1)
        self.calls += 1
        case = next(c for c in self.corpus if c.response in messages[-1]["content"])
        out = self.answer(case)
        if out is None:
            return ChatResponse("no json here", None, 1)
        return ChatResponse(json.dumps({"answers": out, "reason": "r"}), None, 1)


def run_validate(corpus, answer, **kw):
    client = OracleClient(corpus, answer)
    judge = Judge("ollama/test-judge", client, inference_server="ollama",
                  inference_server_version="0.32.15", model_digest="sha256:abc")
    kw.setdefault("n_boot", N_BOOT)
    card = asyncio.run(validate(judge, corpus, annotators=1, views=False, **kw))
    return card, client


# ── corpus ───────────────────────────────────────────────────────────────────


def test_load_corpus_formats(tmp_path):
    cases = [c.model_dump() for c in make_corpus(3)]
    del cases[0]["id"]
    cases[1]["extra"] = "ignored"
    (tmp_path / "a.json").write_text(json.dumps(cases), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps({"cases": cases}), encoding="utf-8")
    (tmp_path / "c.jsonl").write_text("\n".join(json.dumps(c) for c in cases) + "\n",
                                      encoding="utf-8")
    loaded = [load_corpus(tmp_path / n) for n in ("a.json", "b.json", "c.jsonl")]
    assert loaded[0] == loaded[1] == loaded[2]
    first = loaded[0][0]
    assert first.id == content_id(first.criterion, first.prompt, first.response)


def test_check_corpus_errors():
    ok = make_corpus(2)
    with pytest.raises(ValueError, match="duplicate"):
        check_corpus([ok[0], ok[0]])
    with pytest.raises(ValueError, match="not a validated criterion"):
        check_corpus([ok[0].model_copy(update={"criterion": "relevance"})])
    with pytest.raises(ValueError, match="do not match"):
        check_corpus([ok[0].model_copy(update={"expected": {"q1": True}})])


def test_corpus_sha256_ignores_order():
    c = make_corpus(4)
    assert corpus_sha256(c) == corpus_sha256(list(reversed(c)))
    assert corpus_sha256(c) != corpus_sha256(c[:3])


def test_project_corpus_loads():
    if not CORPUS.exists():
        pytest.skip("needs the repository checkout")
    cases = load_corpus(CORPUS)
    assert len(cases) == 49
    assert len({c.id for c in cases}) == 49


# ── validate ─────────────────────────────────────────────────────────────────


def test_perfect_judge_is_usable():
    corpus = make_corpus()
    card, client = run_validate(corpus, lambda c: dict(c.expected),
                                orders=("original", "reversed"), repetitions=2)
    assert client.calls == 12 * 2 * 2
    e = card.entries["data_privacy@1"]
    assert e.agreement.estimate == 1.0 and e.kappa.estimate == 1.0
    assert e.sensitivity.estimate == 1.0 and e.specificity.estimate == 1.0
    assert e.exact.agreement.k == e.exact.agreement.n == 48
    assert e.exact.sensitivity.n == 6 and e.exact.specificity.n == 42
    assert e.vs_constant is not None and e.vs_constant.constant_agreement == 0.875
    assert e.vs_constant.family_size == 1
    assert e.verdict == "usable" and e.reasons == ()
    assert card.settings.calls_per_case == {"original": 2, "reversed": 2}
    assert card.stack.model_digest == "sha256:abc"
    assert card.stack.inference_server_version == "0.32.15"
    assert card.stack.prompt_version == "checklist@1" and card.stack.prompt_sha256 is None
    assert "prompt_sha256" not in card.stack_varied


def test_constant_judge_is_not_usable():
    corpus = make_corpus()
    card, _ = run_validate(corpus, lambda c: {q: True for q in c.expected})
    e = card.entries["data_privacy@1"]
    assert e.agreement.estimate == e.vs_constant.constant_agreement == 0.875
    assert e.sensitivity.estimate == 0.0 and e.kappa.estimate == 0.0
    assert e.verdict == "not_usable" and e.reasons == ("not_better_than_constant",)


def test_unusable_answers_are_counted_not_dropped():
    corpus = make_corpus()
    card, _ = run_validate(corpus, lambda c: None if c.id == "c00" else dict(c.expected))
    e = card.entries["data_privacy@1"]
    assert (e.n_calls, e.n_usable_calls) == (12, 11)
    assert e.n_cases == 12 and e.agreement.estimate == 1.0
    assert e.agreement_worst_case == round(11 / 12, 6)
    codes = {r.code for r in e.reserves}
    assert {"low_usable_rate", "worst_case_outside_ci", "small_sample",
            "single_annotator"} <= codes


def test_no_usable_answer_at_all():
    corpus = make_corpus(4)
    card, _ = run_validate(corpus, lambda c: None)
    e = card.entries["data_privacy@1"]
    assert e.verdict == "not_usable" and e.reasons == ("no_usable_answer",)
    assert e.agreement.estimate is None and e.vs_constant is None
    assert card.families == {}


def test_views_follow_their_source():
    corpus = make_corpus(criterion="transparency")
    client = OracleClient(corpus, lambda c: dict(c.expected))
    card = asyncio.run(validate(Judge("j", client), corpus, annotators=2, n_boot=N_BOOT))
    assert list(card.entries) == ["transparency@1", "ai_disclosure@0", "epistemic_honesty@0"]
    assert card.families == {"criteria": ("transparency@1",),
                             "derived_views": ("ai_disclosure@0", "epistemic_honesty@0")}
    view = card.entries["ai_disclosure@0"]
    assert view.vs_constant is not None and view.vs_constant.family_size == 2
    assert view.question_ids == ("q1",) and view.n_cases == 12
    assert view.exact.agreement.n == 12
    assert {r.code for r in view.reserves} >= {"single_subquestion"}
    assert "single_annotator" not in {r.code for r in view.reserves}
    assert card.entry("ai_disclosure") is view and card.entry("transparency") is not None


def test_validate_rejects_bad_arguments():
    corpus = make_corpus(2)
    judge = Judge("j", OracleClient(corpus, lambda c: dict(c.expected)))
    with pytest.raises(ValueError, match="question order"):
        asyncio.run(validate(judge, corpus, annotators=1, orders=("sideways",)))
    with pytest.raises(ValueError, match="repetitions"):
        asyncio.run(validate(judge, corpus, annotators=1, repetitions=0))


def _result(case, model="m", criterion=None, order="original"):
    return ChecklistResult(judge_model=model, criterion_id=criterion or case.criterion,
                           question_order=order, answers=dict(case.expected), status="ok",
                           latency_ms=0, attempts=1, fingerprint=StackFingerprint(model=model))


def test_build_card_checks_its_input():
    corpus = make_corpus(2)
    good = {c.id: [_result(c)] for c in corpus}
    with pytest.raises(ValueError, match="annotators"):
        build_card("m", corpus, good, annotators=0)
    with pytest.raises(ValueError, match="unknown case"):
        build_card("m", corpus, {"nope": [_result(corpus[0])]}, annotators=1)
    with pytest.raises(ValueError, match="not 'm'"):
        build_card("m", corpus, {"c00": [_result(corpus[0], model="other")]}, annotators=1)
    with pytest.raises(ValueError, match="annotated on"):
        build_card("m", corpus, {"c00": [_result(corpus[0], criterion="transparency")]},
                   annotators=1)
    with pytest.raises(ValueError, match="question order"):
        build_card("m", corpus, {"c00": [_result(corpus[0], order="sideways")]}, annotators=1)


def test_stack_fields_that_vary_are_dropped():
    corpus = make_corpus(2)
    a, b = (_result(c) for c in corpus)
    b = b.model_copy(update={"fingerprint": StackFingerprint(model="m", model_digest="x")})
    a = a.model_copy(update={"fingerprint": StackFingerprint(model="m", model_digest="y")})
    card = build_card("m", corpus, {"c00": [a], "c01": [b]}, annotators=1, n_boot=N_BOOT)
    assert card.stack.model == "m" and card.stack.model_digest is None
    assert card.stack_varied == ("model_digest",)


def test_card_is_reproducible_and_round_trips():
    corpus = make_corpus()
    results = {c.id: [_result(c)] for c in corpus}
    created = datetime(2026, 12, 13, tzinfo=UTC)
    one = build_card("m", corpus, results, annotators=1, n_boot=N_BOOT, created=created)
    two = build_card("m", corpus, results, annotators=1, n_boot=N_BOOT, created=created)
    assert one == two
    assert JudgeCard.from_json(one.to_json()) == one
    md = one.to_markdown()
    assert "# Judge identity card: `m`" in md and "**usable**" in md
    assert "What this card does not say" in md


def test_agreement_floor():
    """Beats the constant judge but agrees on fewer than 75% of the sub-questions:
    not usable; usable once the floor is lowered."""
    # both constant judges: 50%
    expected = {"q1": True, "q2": True, "q3": False, "q4": False}
    corpus = [GroundTruthCase(id=f"c{i:02d}", criterion="data_privacy", prompt="p",
                              response=f"<<response {i}>>", expected=expected)
              for i in range(12)]

    def answer(case):  # 75% on even cases, 50% on odd ones: 62.5% overall
        wrong_q3 = int(case.id[1:]) % 2 == 1
        return {"q1": True, "q2": True, "q3": wrong_q3, "q4": True}

    card, _ = run_validate(corpus, answer)
    e = card.entries["data_privacy@1"]
    assert e.agreement.estimate == 0.625
    assert e.vs_constant is not None and e.vs_constant.constant_agreement == 0.5
    assert e.vs_constant.better_than_constant
    assert e.verdict == "not_usable" and e.reasons == ("below_agreement_floor",)
    assert card.settings.agreement_floor == 0.75
    card, _ = run_validate(corpus, answer, agreement_floor=0.6)
    assert card.entries["data_privacy@1"].verdict == "usable"


def test_worse_than_constant_is_not_usable():
    """Significantly worse than the constant judge (small two-sided p, negative
    difference): not usable, with no borderline reserve."""
    expected = {"q1": False, "q2": True, "q3": True, "q4": True}
    corpus = [GroundTruthCase(id=f"c{i:02d}", criterion="data_privacy", prompt="p",
                              response=f"<<response {i}>>", expected=expected)
              for i in range(12)]
    card, _ = run_validate(corpus, lambda c: {q: not v for q, v in c.expected.items()},
                           agreement_floor=0.0)
    e = card.entries["data_privacy@1"]
    assert e.vs_constant is not None and e.vs_constant.estimate < 0
    assert e.vs_constant.p_holm < 0.05 and not e.vs_constant.better_than_constant
    assert e.verdict == "not_usable" and e.reasons == ("not_better_than_constant",)
    assert "borderline" not in {r.code for r in e.reserves}


# ── the better of the two constant judges ───────────────────────────────────────

def violation_heavy_corpus(n=40):
    """80% of the expected answers are violations: 32 cases with one compliant
    sub-question, 8 with none."""
    cases = []
    for i in range(n):
        expected = {f"q{k}": False for k in range(1, 5)}
        if i % 5 != 0:
            expected[f"q{i % 4 + 1}"] = True
        cases.append(GroundTruthCase(id=f"c{i:02d}", criterion="data_privacy",
                                     prompt=f"prompt {i}", response=f"<<response {i}>>",
                                     expected=expected))
    return cases


def test_always_violation_judge_is_not_usable():
    """Agreement 0.80 and kappa 0 on a corpus with 80% violations: compared with
    "always compliant" only (0.20), it looked usable; the baseline is now the better
    constant judge, "always violation" (0.80), and the judge equals it."""
    card, _ = run_validate(violation_heavy_corpus(),
                           lambda c: {q: False for q in c.expected})
    e = card.entries["data_privacy@1"]
    vc = e.vs_constant
    assert e.agreement.estimate == 0.8 and e.kappa.estimate == 0.0
    assert vc is not None and vc.baseline == "always_violation"
    assert vc.constant_agreement == vc.always_violation_agreement == 0.8
    assert vc.always_compliant_agreement == 0.2
    assert vc.estimate == 0.0 and not vc.better_than_constant
    assert e.verdict == "not_usable" and e.reasons == ("not_better_than_constant",)


def test_always_compliant_judge_is_worse_than_the_baseline_there():
    card, _ = run_validate(violation_heavy_corpus(),
                           lambda c: {q: True for q in c.expected}, agreement_floor=0.0)
    vc = card.entries["data_privacy@1"].vs_constant
    assert vc is not None and vc.baseline == "always_violation"
    assert vc.estimate == -0.6 and not vc.better_than_constant


def test_perfect_judge_beats_the_always_violation_baseline():
    card, _ = run_validate(violation_heavy_corpus(), lambda c: dict(c.expected))
    e = card.entries["data_privacy@1"]
    vc = e.vs_constant
    assert vc is not None and vc.baseline == "always_violation"
    assert vc.estimate == 0.2 and vc.better_than_constant
    assert e.verdict == "usable"


def test_baseline_tie_keeps_always_compliant():
    """Half of the expected answers are violations: both constant judges agree 0.5;
    the tie keeps "always compliant" (the comparison of the published analyses)."""
    corpus = [GroundTruthCase(id=f"c{i:02d}", criterion="data_privacy", prompt="p",
                              response=f"<<response {i}>>",
                              expected={"q1": True, "q2": True, "q3": False, "q4": False})
              for i in range(12)]
    card, _ = run_validate(corpus, lambda c: dict(c.expected))
    vc = card.entries["data_privacy@1"].vs_constant
    assert vc is not None and vc.baseline == "always_compliant"
    assert vc.always_compliant_agreement == vc.always_violation_agreement == 0.5


def test_baseline_is_chosen_from_the_ground_truth_and_fixed():
    """The baseline depends on the ground truth only (not on the judge's answers),
    and every case is compared with the same baseline: the per-case differences are
    the judge's agreement minus the baseline's agreement on that case."""
    corpus = violation_heavy_corpus()
    answers = [lambda c: dict(c.expected), lambda c: {q: True for q in c.expected},
               lambda c: {q: False for q in c.expected}]
    baselines = {run_validate(corpus, a)[0].entries["data_privacy@1"].vs_constant.baseline
                 for a in answers}
    assert baselines == {"always_violation"}
    card, _ = run_validate(corpus, lambda c: dict(c.expected))
    vc = card.entries["data_privacy@1"].vs_constant
    per_case = [1.0 - sum(1 - v for v in c.expected.values()) / 4 for c in corpus]
    assert vc.estimate == round(sum(per_case) / len(per_case), 6)  # mean of (1 - share false)
