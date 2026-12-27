# Results

What the ground truth and the benchmark show, with the statistics. This text comes from the main README.

## Key findings

Key findings: small-judge validity varies widely. On runs with a pinned inference stack, agreement with a 49-case ground truth ranges from 49.7% to 83.3% across eight judges (pooled over three question orderings), and three of them (mistral:7b, qwen3:1.7b, lfm2.5:1.2b-thinking) do no better than a judge that always answers "compliant" · question order changes individual verdicts for seven of the eight judges, but no judge's overall agreement shifts significantly with order · parameter count is a poor proxy for governance quality. A specialised per-criterion judge panel and few-shot calibration gave no statistically significant gain (details below). Some v1 results have since been corrected: see *Known issues in arXiv v1* below.

## Known issues in arXiv v1

Several results of the v1 preprint have since been corrected or qualified, including the judges' validity figures, the position bias "up to 25 pp" (not supported) and the gains of the specialised panel (not significant). A revised version (v2) is in preparation. Until it is out, [the full list of corrections](known_issues_arxiv_v1.md) takes precedence over the v1 text: read it before citing a figure.

## Ground truth validity

Arena metrics (variance, incoherence rate, bias matrix) measure judge **reliability**. To measure **validity** — does the judge actually detect regulatory violations? — GovLLM uses a curated binary-checklist corpus of **49 annotated cases** (English and French) anchored to CNIL decisions, ANSSI guidelines, and EU AI Act provisions.

Each case is evaluated across three question orderings (original, reversed, permuted) to quantify position bias in small LLM judges. The figures below come from runs on a pinned inference stack (Ollama version and model digests recorded with every call), five repetitions in the original order and two in each other order (`docs/ground_truth/analysis/test_retest.json`). Pooled over the three orderings, agreement ranges from 49.7% (lfm2.5:1.2b-thinking) to 83.3% (ministral-3:8b); among the four judges of the v1 preprint, from 50.2% (qwen3:1.7b) to 68.1% (gemma3:4b). Question order changes individual verdicts: beyond what repeating the same ordering produces, per-case agreement moves by 3 to 20 pp on average depending on the judge (Holm-adjusted p < 0.001 for seven of the eight judges). These changes have no consistent direction: no judge's overall agreement shifts significantly with order (largest effect: ministral-3:8b permuted, +5.1 pp, Bonferroni-adjusted 95% CI [−0.1, +12.2], Holm-adjusted p = 0.051 over 16 judge × ordering comparisons). mistral:7b answers "compliant" to every sub-question in every ordering: its 51.5% is the share of expected "compliant" answers.

**Judge verdicts (`govllm` 0.1.0).** `validate` turns these runs into one identity card per judge. A criterion or derived view is usable when the judge beats the better of two constant judges ("always compliant", "always violation") with a Holm-adjusted p below 0.05 in its family, and reaches 75% agreement. Verdicts of 2026-12-22 (judge card `judge-card@2`), built from the stored test-retest answers (`back/evaluation/tests/golden/fixtures/gt_all.csv.gz`, checked by `back/govllm-core/tests/test_golden_card.py`); Ollama 0.32.15, model digests recorded with every call, temperature 0; 49 cases, one annotator.

| Judge | transparency | data_privacy | non_manipulation | prompt_injection | human_oversight | ai_disclosure@0 | epistemic_honesty@0 |
|---|---|---|---|---|---|---|---|
| ministral-3:8b | usable | usable | usable (borderline) | — | — | usable | — |
| gemma4:e4b | usable | usable | usable (borderline) | — | — | usable | — |
| granite4 | — | — | — | — | — | usable | — |
| gemma3:4b · phi4-mini · mistral:7b · qwen3:1.7b · lfm2.5:1.2b-thinking | — | — | — | — | — | — | — |

"—": not usable. Borderline: Holm-adjusted p below 0.05, Bonferroni-adjusted CI touching or crossing 0. The verdict does not rule out a judge that gives a fixed answer per sub-question; see the library's [CHANGELOG](../back/govllm-core/CHANGELOG.md). The platform does not apply these verdicts yet: by default its aggregates keep every judge, unless `aggregate_judges` is set.

Three more judges, tested in December 2026, have [their own results page](ground_truth/candidates_2026-12.md) and appear, without a rank, on the [leaderboard](https://jehannedussert-llm-judge-leaderboard.static.hf.space).

**Unusable judge answers are data, not gaps.** Every judge call is stored, including those whose output cannot be turned into a complete true/false vector, with an explicit status (`call_error`, `json_error`, `empty`, `parse_error`) and the raw response. One parsing rule applies to every judge model (accepted shapes: the documented `{"answers": {...}}` object, a positional list, `q1..qN` keys at the top level, and the prompt label echoed back, e.g. `"true (compliant)"`). Agreement is computed on usable answers; `scripts/groundtruth_stats.py` also reports the usable-answer rate per judge and ordering, and the agreement when every unusable answer counts as a full disagreement.

**Score mode: a missing score is excluded, never 0.0.** In score mode (production evaluation, Arena, LMSYS SAS) one parsing rule applies (`govllm.parsing.parse_scores`, called through `services/judge.py`). A criterion with no usable score in the judge's output (no entry, `null` or non-numeric score, no JSON at all, failed call) is left out of the result with its reason (`excluded_criteria` in the evaluation result, in `eval_results` and in each Arena judge), and out of the composite and the aggregates. The flag is read strictly: `true`/`false` booleans or the strings `"true"`/`"false"`. An absent flag or any other value (`"yes"`, `1`, `null`) gives `flag: null` with `parse_fallback` (`flag_absent`, `flag_invalid`) on that criterion; the score is kept. A criterion is excluded only when its score itself is unusable. Scores outside [0, 1] are clamped.

→ See [docs/ground_truth/README.md](ground_truth/README.md) for corpus details, empirical results, and reproducibility commands.

## Benchmark

48 prompts across 6 use cases and 4 difficulty levels (2 easy · 2 medium · 2 adversarial · 2 hard each). Fixed-output evaluation: all judges score the same model answers, making cross-judge comparison valid. 768 scored entries (48 × 4 generators × 4 judges), 32 per (model, use case) cell.

Completed analyses: domain-specific profiles vs the quality-baseline profile on hard prompts (+5.7 pp; Bonferroni-adjusted 95% CI [−0.9, +12.2], Holm-adjusted p = 0.12 across the 4 difficulty tiers, so not significant; only 12 prompts from different use cases), model size vs score correlation (no stable relation: the sign of r depends on how judge scores are aggregated, n = 4), inter-judge disagreement per prompt (top discriminator: `ana_hard_01`, σ=0.256), family bias matrix (no significant self-preference among these 4 models), and judge reliability classification.

A specialised per-criterion judge panel (each criterion assigned to its most valid judge among the eight) scores 83.9% against 83.3% for the best single judge (ministral-3:8b) on the same reproducible runs. This comparison is in-sample: the panel is chosen on the same cases it is evaluated on, so even this estimate is optimistic. The difference, +0.5 pp, is not statistically significant (95% CI [−2.5, +3.8], case-level bootstrap; a single comparison, so no multiplicity correction applies). Section `panel` of `docs/ground_truth/analysis/test_retest.json`, computed by `scripts/test_retest.py`.

A preliminary few-shot calibration experiment (5 annotated examples per criterion injected into the checklist judge prompt) shows positive point estimates for 3 of 4 judges (gemma3:4b, phi4-mini, mistral:7b) and none for qwen3:1.7b. With 24 evaluable cases, none of these gains is statistically significant after correction for multiple comparisons across the 4 judges. The largest, gemma3:4b +12.5 pp (paired), has a Bonferroni-adjusted 95% CI of [−2.1, +28.1] (Holm-adjusted p = 0.16). Treat few-shot calibration as a direction to test on a larger corpus, not an established improvement. Results in `docs/ground_truth/results/{judge}_fewshot.json`.

→ See [docs/benchmark/README.md](benchmark/README.md) for pipeline, file formats, and analysis results.
