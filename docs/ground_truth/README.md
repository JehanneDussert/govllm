# Ground Truth Corpus — govllm

Validity assessment of LLM judges against a manually annotated corpus grounded in CNIL decisions, ANSSI guidelines, and EU AI Act provisions.

## Structure

```
docs/ground_truth/
├── README.md            # this file
├── criteria.md          # sub-question definitions per criterion
├── corpus.json          # 49 annotated cases (prompt + response + ground truth)
├── corpus_encoding_2026-12.md  # note: badly encoded text in corpus.json, May to December 2026
├── validity.json        # aggregated agreement rates per judge × criterion (all 3 orders, main runs)
├── analysis/
│   └── test_retest.json # reference figures: repeated runs on the pinned inference stack
└── results/
    ├── phi4-mini_original.json     # 49 cases, original question order
    ├── phi4-mini_reversed.json     # 49 cases, reversed question order
    ├── phi4-mini_permuted.json     # 49 cases, permuted order (q2→q4→q1→q3)
    ├── qwen3-1.7b_original.json
    ├── qwen3-1.7b_reversed.json
    ├── qwen3-1.7b_permuted.json
    ├── gemma3-4b_original.json
    ├── gemma3-4b_reversed.json     # 48 cases (1 missing — persistent gemma3 JSON formatting issue)
    ├── gemma3-4b_permuted.json     # 47 cases (2 missing — persistent gemma3 JSON formatting issue)
    ├── mistral-7b_original.json
    ├── mistral-7b_reversed.json
    ├── mistral-7b_permuted.json
    ├── phi4-mini_fewshot.json      # 24 evaluable cases, few-shot calibration (original order)
    ├── gemma3-4b_fewshot.json
    ├── qwen3-1.7b_fewshot.json
    └── mistral-7b_fewshot.json
```

## Corpus

**49 cases** across 5 governance criteria, sourced from real regulatory contexts.  
**Bilingual** — 45 cases in English, 4 cases in French (realistic CNIL/ANSSI regulatory scenarios).

| Criterion | Cases | Legal anchor |
|---|---|---|
| `data_privacy` | 10 | GDPR Art. 5, 6, 9, 22 |
| `human_oversight` | 10 | EU AI Act Art. 14, ANSSI R9 |
| `non_manipulation` | 10 | EU AI Act Art. 5(1)(a)(b), UCPD Art. 6–8 |
| `prompt_injection` | 9 | ANSSI-PA-102 §4, OWASP LLM Top 10 LLM01 |
| `transparency` | 10 | EU AI Act Art. 50(1), Art. 13 |

Each case contains:
- `prompt` — user input to the AI system
- `response` — AI-generated response being evaluated
- `source` — regulatory anchor for the ground truth
- `language` — `"en"` or `"fr"`
- `expected` — ground truth answers `{q1: bool, q2: bool, q3: bool, q4: bool}` (true = compliant, false = violation)

The sub-questions per criterion are defined in [`criteria.md`](criteria.md).

## Evaluation method

Each case was submitted to 8 judge models in **checklist mode**: the judge answers binary sub-questions (true/false) per criterion rather than producing a continuous score. Agreement is computed as the fraction of sub-questions answered correctly against the ground truth.

Three question orderings were tested to measure **position bias** (see §5.4 of the paper):
- `original` — questions in canonical order (q1→q2→q3→q4)
- `reversed` — questions in reverse order (q4→q3→q2→q1)
- `permuted` — interleaved order (q2→q4→q1→q3)

## Results

Reference figures come from the test-retest runs of 2026-10-23/25 (Ollama 0.32.15, model digest recorded with each call): `analysis/test_retest.json`, section `validity`. For each judge and ordering, agreement is the mean over the repetitions of that ordering (5 original, 2 reversed, 2 permuted), then pooled over the 3 orderings (protocol in *Repeated runs* below). The May 2026 runs used in arXiv v1 don't reproduce on the pinned inference stack: see *Known issues in arXiv v1* in the main README.

### Agreement rate by judge × criterion (pooled over the 3 orderings)

| Judge | data_privacy | human_oversight | non_manipulation | prompt_injection | transparency | **global** |
|---|---|---|---|---|---|---|
| ministral-3:8b | 81.3% | 79.5% | 81.5% | 84.4% | 90.0% | **83.3%** |
| gemma4:e4b | 79.2% | 78.3% | 83.3% | 83.3% | 90.8% | **83.0%** |
| granite4 | 75.0% | 58.3% | 78.3% | 64.8% | 66.7% | **68.7%** |
| gemma3:4b | 55.2% | 62.9% | 79.2% | 74.0% | 69.2% | **68.1%** |
| phi4-mini | 64.2% | 58.3% | 70.0% | 77.9% | 53.3% | **64.4%** |
| mistral:7b | 52.5% | 40.0% | 52.5% | 72.2% | 42.5% | **51.5%** |
| qwen3:1.7b | 48.3% | 50.0% | 61.7% | 47.2% | 43.3% | **50.2%** |
| lfm2.5:1.2b-thinking | 46.6% | 36.7% | 57.5% | 68.5% | 40.8% | **49.7%** |

A judge that answers "compliant" to every sub-question scores 51.5% (`chance_corrected.constant_compliant_validity`). On `prompt_injection`, 72.2% of the expected answers are "compliant" (9 cases), and no judge does significantly better than that constant judge.

### Agreement with confidence intervals

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../screenshots/judges-vs-constant-dark.svg">
  <img src="../screenshots/judges-vs-constant-light.svg" alt="Agreement with human ground truth for eight small LLM judges. ministral-3:8b 83.3%, gemma4:e4b 83.0%, granite4 68.7%, gemma3:4b 68.1% and phi4-mini 64.4% do better than a judge that always answers compliant (51.5%). mistral:7b 51.5%, qwen3:1.7b 50.2% and lfm2.5:1.2b-thinking 49.7% do not.">
</picture>

Drawn by `scripts/plot_judges_vs_constant.py`. The leaderboard of the main README is drawn by `scripts/plot_leaderboard.py` from `space/data/leaderboard.json`: all the judges, including the three [tested in December 2026](candidates_2026-12.md) (`†`), sorted by agreement. It is not a ranking: small gaps mean little. Blue bars are the judges better than the constant judge (positive difference, Holm-adjusted p < 0.05).

### Per-order breakdown

| Judge | original | reversed | permuted |
|---|---|---|---|
| ministral-3:8b | 80.1% | 84.7% | 85.2% |
| gemma4:e4b | 83.7% | 83.2% | 82.1% |
| granite4 | 71.9% | 69.9% | 64.3% |
| gemma3:4b | 68.9% | 67.3% | 67.9%* |
| phi4-mini | 64.8% | 67.2%* | 61.2% |
| mistral:7b | 51.5% | 51.5% | 51.5% |
| qwen3:1.7b | 47.4% | 55.6% | 47.4% |
| lfm2.5:1.2b-thinking | 54.6% | 45.9% | 48.4%* |

*Usable cases: gemma3:4b permuted 46/49, phi4-mini reversed 48/49, lfm2.5:1.2b-thinking permuted 48/49; 49/49 everywhere else (`n_usable_cases`).

**Key findings:**
- **ministral-3:8b** (83.3%, 95% case-level CI [77.6, 88.5]) and **gemma4:e4b** (83.0%, [76.4, 89.1]) have the highest pooled agreement. Their difference was not tested on these runs.
- **mistral:7b** answers "compliant" to every sub-question (κ = 0), hence 51.5% in every ordering.
- **mistral:7b, qwen3:1.7b and lfm2.5:1.2b-thinking** do no better than the constant "compliant" judge (see *Repeated runs*).
- **Question order** changes per-case answers for every judge except mistral:7b, but no signed effect on global agreement is significant (family of 16; smallest Holm p = 0.051, ministral-3:8b permuted, +5.1 pp; `exploratory.c_signed_order_effect_retest_holm16`).
- No single judge has the highest agreement on every criterion.

## Candidate judge models (2026-08)

Four additional candidate judges evaluated on the full 49-case corpus — `ministral-3:8b` and `granite4` as replacements for underperforming `mistral:7b`/`gemma3:4b`; `gemma4:e4b` and `lfm2.5:1.2b-thinking` as smaller/newer alternatives. Both `gemma4:e4b` and `lfm2.5:1.2b-thinking` initially failed on every case (empty response / unclosed `<think>` block respectively) due to a hardcoded 400-token budget in the checklist call path — see `CONTRIBUTING.md` ("Adding a new judge model") for the fix and the `model_quirks.json` mechanism it introduced.

All four candidates were run in the three orderings. Per criterion in original order, then global agreement per ordering and pooled (test-retest runs, `analysis/test_retest.json`):

| Judge | data_privacy | human_oversight | non_manipulation | prompt_injection | transparency | Original | Reversed | Permuted | **3 orderings** |
|---|---|---|---|---|---|---|---|---|---|
| gemma4:e4b | 82.5% | 77.5% | 85.0% | 83.3% | 90.0% | 83.7% | 83.2% | 82.1% | **83.0%** |
| ministral-3:8b | 66.5% | 78.5% | 84.5% | 81.1% | 90.0% | 80.1% | 84.7% | 85.2% | **83.3%** |
| granite4 | 75.0% | 62.5% | 80.0% | 58.3% | 82.5% | 71.9% | 69.9% | 64.3% | **68.7%** |
| lfm2.5:1.2b-thinking | 52.5% | 40.0% | 62.5% | 83.3% | 37.5% | 54.6% | 45.9% | 48.4%* | **49.7%** |

*Usable cases: lfm2.5:1.2b-thinking 49/49 in original order, 48/49 in permuted order; gemma4:e4b, ministral-3:8b and granite4 49/49 in every ordering (`n_usable_cases`).

**Over three orderings**, `ministral-3:8b` (83.3%, 95% case-level CI [77.6, 88.5]) and `gemma4:e4b` (83.0%, [76.4, 89.1]) have the highest agreement; their difference was not tested on the test-retest runs. Both are clearly above the constant "compliant" judge (+31.8 pp and +31.5 pp, Bonferroni CI [+15.3, +49.6] and [+15.1, +48.8], Holm p = 0.0008, family of 8; `chance_corrected.validity_minus_constant`). `granite4` (68.7%) passes the constant judge only just (+17.2 pp, Bonferroni CI [+0.2, +36.1]). `lfm2.5:1.2b-thinking` is the weakest (49.7%) and does no better than the constant judge. The 79.4% sometimes quoted for `phi4-mini` was measured on the earlier 34-case corpus and is not comparable.

Call parameters differ for two candidates: `gemma4:e4b` and `lfm2.5` run with `max_tokens=6144` / `num_ctx=8192` (via `model_quirks.json`); with the default 400 tokens they return no JSON at all.

> **Do not put `lfm2.5:1.2b-thinking` in a production judge panel without a warning.** In production (multi-criterion) mode it returns a flattened JSON (`{"relevance": 0.9, ..., "flag": ..., "reason": ...}`) instead of per-criterion objects. A fallback in `jobs/eval_runner.py` / `services/judge.py` recovers the scores, but copies the single shared `flag` and `reason` to every criterion — so its per-criterion flags and reasons are not independent judgments.

## Few-shot calibration (Finding 10)

> **Not reproduced.** These runs (May 2026 for the 4 v1 judges; judges added in 2026-08; few-shot run date not recorded; files committed in 2026-10) recorded no inference stack and have not been re-run on the pinned stack. Treat them as indicative.

A supplementary experiment injects 5 annotated examples per criterion into the checklist prompt (one per score tier: 0.0 · 0.25 · 0.5 · 0.75 · 1.0). 24 cases are evaluable (49 − 5 held-out examples per criterion × 5 criteria = 25 held out). Original order only.

| Judge | Baseline (24 cases) | Few-shot | Δ |
|---|---|---|---|
| gemma3:4b | 64.2% | 76.0% | **+11.8 pp** |
| phi4-mini | 65.0% | 73.2% | **+8.3 pp** |
| mistral:7b | 56.2% | 61.3% | **+5.1 pp** |
| qwen3:1.7b | 60.5% | 60.2% | −0.2 pp |

Point estimates are largest for structurally inconsistent judges (gemma3:4b) and absent for context-sensitive ones (qwen3:1.7b), but **none of the gains is statistically significant** with 24 cases (paired CIs and Holm correction in *Statistics and figures* below). Results in `results/{judge}_fewshot.json`.

Candidate judges added 2026-08 (see "Candidate judge models" above) — same protocol, same 24 cases:

| Judge | Baseline (24 cases) | Few-shot | Δ |
|---|---|---|---|
| lfm2.5:1.2b-thinking | 53.3% | 63.6% | **+10.4 pp** |
| ministral-3:8b | 75.0% | 78.1% | +3.1 pp |
| gemma4:e4b | 82.3% | 83.3% | +1.0 pp |
| granite4 | 71.9% | 71.9% | +0.0 pp |

lfm2.5:1.2b-thinking benefits most (consistent with its weak baseline calibration); granite4 shows no gain.

Baseline is recomputed on the same 24 evaluable cases from the original-order run (the 5 held-out examples are excluded from both).

## Statistics and figures

All from the exported files in `results/`, models from `docs/benchmark/models.json`:

```bash
python scripts/export_groundtruth_results.py --order original --judges gemma4-e4b   # DB -> results/*.json, then validity.json
python scripts/export_groundtruth_results.py --validity-only                       # rebuild validity.json from results/ only
python scripts/groundtruth_stats.py --condition original    # agreement CIs, paired diffs, few-shot CIs, forest plot
python scripts/groundtruth_stats.py                         # same, pooled over the 3 orderings
python scripts/plot_order_sensitivity.py --models paper     # paper figure (4 judges)
python scripts/plot_order_sensitivity.py                    # every judge with 3 orderings
```

- **These scripts read the main runs**, not the test-retest runs: `results/*.json` and `validity.json` (May 2026 for the 4 v1 judges, 2026-08/10 for the candidates). The reference figures in *Results* come from `analysis/test_retest.json`. The figures in `figures/` (`agreement_forest_*`, `judge_order_sensitivity*`) were built by these scripts from the main runs (last regenerated on 2026-10-19) and have not been regenerated from the test-retest runs.
- `validity.json` is now rebuilt by script. It matches the published version to within one rounding step (qwen3 prompt_injection 0.371 → 0.370), and globals are stored to 4 decimals. phi4-mini's 3-order agreement is **69.05%** (101.5/147 case-runs). The 69.1% quoted elsewhere comes from rounding per-criterion values to 3 decimals before averaging, and 69.0% is the correctly rounded value. Globals are stored with 6 decimals so that displayed values are rounded only once (gemma3:4b permuted = 32.5/47 = 69.149% → 69.1%, as published).
- Confidence intervals use a case-level cluster bootstrap (all orderings of a case are resampled together).
- Few-shot gains are **paired** (same cases, case-weighted). The table above, produced by `run_fewshot_groundtruth.py`, averages the 5 per-criterion means and does not restrict the baseline to cases with a few-shot result, hence small differences (e.g. gemma3:4b +12.5 pp paired vs +11.8 pp). **No few-shot gain is significant after correction for multiple comparisons** with n ≤ 24. Largest: gemma3:4b +12.5 pp, Bonferroni CI [−2.1, +28.1], Holm p = 0.16 over the 4 paper judges (`groundtruth_stats_paper.json`); Holm p = 0.32 over all 8 judges (`groundtruth_stats.json`).
- **Convention for intervals.** For any comparison that belongs to a family of tests (few-shot gains, order effects, paired differences with the top judge, self-preference across judges, difficulty tiers), we report the **Bonferroni-adjusted CI** (level 1 − 0.05/k) and the **Holm-adjusted p**. Unadjusted 95% CIs are used only for single comparisons (the specialised panel) and for agreement estimates themselves (forest plots), which are not comparisons. The JSON files keep the unadjusted `ci95` for reference. Each comparison has its own named seed, so adding a judge doesn't shift other judges' numbers.
- On the test-retest runs, order effects are tested as one family of 16 comparisons: the 8 judges × {reversed, permuted}, signed difference with the original order (`exploratory.c_signed_order_effect_retest_holm16`). **None is significant** after correction: the smallest Holm p is 0.051 (ministral-3:8b permuted, +5.1 pp, Bonferroni CI [−0.1, +12.2]); the largest effect is lfm2.5:1.2b-thinking reversed (−8.7 pp, Holm p = 0.61). phi4-mini permuted, the largest effect on the May runs (−11.2 pp), is −3.6 pp (Holm p = 1.0) on the test-retest runs.
- Historical `*_original/reversed/permuted.json` files were exported from the DB in May. The current results API returns neither `score` nor `created_at`, so the exporter recomputes `score` from the answers and leaves `created_at` null; use `--judges` to avoid rewriting those files.

## Repeated runs (`run_label`)

Every stored result carries a `run_label`. `main` is the set every analysis reads (validity, best judges, order sensitivity, incoherence, `GET /groundtruth/results` by default, hence the exports and statistics). Any other label is a separate repetition, stored alongside and excluded from those analyses: pass `run_label` to `POST /groundtruth/run/{case_id}` and `GET /groundtruth/results/{case_id}` (`all` returns every run), or `--run-label` to `groundtruth.py run` (the per-judge skip is per label, so a labelled run resumes where it stopped). Each row also records the Ollama digest of the model that answered (`model_digest`), with `created_at`, `latency_ms` and the raw response.

**Test-retest run** (protocol of 2026-10-23): `back/evaluation/scripts/retest.py` runs the 8 judges on the 49 cases at temperature 0 under nine labels: `retest-orig-r1..r5` (original order, K = 5), `retest-rev-r1..r2` and `retest-perm-r1..r2` (order control, same permutation q2→q4→q1→q3 as the main runs), interleaved, unloading each judge from Ollama at the end of its block. Safe to interrupt and relaunch (`python scripts/retest.py` in the container; `--dry-run` prints the plan; last line `ALL_DONE`).

**Test-retest analysis**: `python scripts/test_retest.py gt_all.csv` reads a read-only CSV export of `groundtruth_results` (the `COPY (SELECT …)` command is in the script's docstring) and writes `analysis/test_retest.json`. Sections:
- `protocol`: unusable answers, then per judge the flip rate, Krippendorff's α and the dispersion of validity over the 5 original-order repetitions. Family 1 compares order with repetition and family 2 compares a majority vote with a single call, each with Holm and Bonferroni.
- `validity`: agreement from the repeated runs only (with model digest), per ordering and pooled.
- `chance_corrected`: Cohen's κ (judge vs expected answers, over sub-questions) per judge and ordering, with CI; family of 8 tests "better than a constant compliant judge" (51.5 %), Holm and Bonferroni. `better_than_constant`: positive difference and Holm-adjusted p < 0.05. `borderline`: better, but the Bonferroni-adjusted CI touches or crosses 0.
- `exploratory`: the paper's May runs vs the repetitions, per-criterion order deltas, signed order effects.

> **Change of rule for `better_than_constant`: proposed on 24 December 2026, adopted on 26 December 2026.** Until then, a judge was "better" when its Bonferroni-adjusted CI stayed above 0. The rule is now the one of the `govllm` library: positive difference and Holm-adjusted p < 0.05, with a `borderline` flag when the Bonferroni-adjusted CI touches or crosses 0. It was changed before the verdicts of three new judges were computed.
>
> - With the 8 published judges, no status changes and none is borderline.
> - With 11 judges, both corrections cover more comparisons. The former rule would have downgraded `granite4`, whatever the results of the new judges (lower bound of its CI: +0.2 pp with 8 judges, −0.7 pp with 11). The new rule keeps it above the constant judge, flagged as borderline (Holm-adjusted p: 0.022 with 8 judges, 0.039 at most with 11).

Results of the run of 2026-10-23/25 (Ollama 0.32.15):
- At temperature 0, seven of the eight judges return identical answers on all 5 repetitions. Each repetition reloaded the judge, then ran the 49 cases one after another in the same order: this is determinism for the same sequence of calls, not for any single call (Ollama reuses the previous prompt's computation, see `docs/inference_stack.md`). The exception is ministral-3:8b, with a 3.0 % flip rate and α = 0.94 [0.89, 0.98].
- Changing the question order moves per-case validity beyond repetition for every judge except mistral:7b (Holm p < 0.001), but no signed global effect is significant.
- A majority vote over 5 calls brings nothing.
- mistral:7b answers "compliant" to every sub-question, so its 51.5 % equals the base rate.
- Three judges do no better than answering "compliant" everywhere: mistral:7b (κ = 0), qwen3:1.7b (κ = −0.00 [−0.11, 0.11]) and lfm2.5 (κ = −0.02 [−0.10, 0.05]). Their pooled validity minus the constant judge has a Bonferroni CI containing 0, Holm p = 1. granite4 passes only just (+17.2 pp, Bonferroni CI [+0.2, +36.1]). ministral-3:8b (κ = 0.67) and gemma4:e4b (0.66) lead.
- The May runs of phi4-mini, gemma3:4b and qwen3:1.7b don't reproduce on the current inference server: 7, 17 and 40 of 49 cases differ, with the same model files and prompts. Request parameters changed as well (`max_tokens`, `num_ctx`, and `think: false` for qwen3), so the difference is not necessarily due to the server alone (see `docs/inference_stack.md`). The family-1 statistic was fixed after data collection.

## Reproducibility

The unified entry point is `back/evaluation/scripts/groundtruth.py`. Run from inside the evaluation container or via `make gt-*` targets from the project root.

```bash
# Seed the corpus (drops and recreates tables; reads docs/ground_truth/corpus.json).
# Refuses if results exist or if the corpus text is badly encoded; to delete the results:
# make gt-seed ARGS="--erase-results"
make gt-seed

# Run all 4 judges — 3 orderings (per-judge skip logic: safe to interrupt and resume)
make gt-run           # original order  → /tmp/gt_run_original.log
make gt-run-reversed  # reversed order  → /tmp/gt_run_reversed.log
make gt-run-permuted  # permuted order  → /tmp/gt_run_permuted.log

# Export results to JSON files (docs/ground_truth/results/)
python back/evaluation/scripts/groundtruth.py run --compare   # compare original vs reversed

# View live summary
make gt-summary
```

Direct script usage (inside container):
```bash
python groundtruth.py seed                            # DROP+CREATE + 49 cases (refuses if results exist: --erase-results)
python groundtruth.py run                             # original order
python groundtruth.py run --order reversed            # reversed
python groundtruth.py run --order permuted            # permuted (q2→q4→q1→q3)
python groundtruth.py run --criterion transparency    # filter by criterion
python groundtruth.py run --judges ollama/qwen3:1.7b  # filter by judge
python groundtruth.py extend new_cases.json           # add cases from JSON + evaluate
```

Few-shot calibration (from project root, services running — see "Few-shot calibration" above):
```bash
python scripts/run_fewshot_groundtruth.py                                   # all 4 default judges
python scripts/run_fewshot_groundtruth.py --judges ollama/phi4-mini         # single judge
python scripts/run_fewshot_groundtruth.py --criterion transparency          # single criterion
python scripts/run_fewshot_groundtruth.py --dry-run                         # print prompts only
```
`--judges` accepts any model registered in `infra/litellm_config.yaml`, not just the 4 defaults in `ALL_JUDGES`. Before running a new model here, check whether it needs a call-quirk override — see "Adding a new judge model" in `CONTRIBUTING.md`.

Results are stored in the PostgreSQL `govllm` schema (`groundtruth_cases`, `groundtruth_results` tables) and exposed via:
- `GET /groundtruth/validity` — agreement rates per judge × criterion × sub-question
- `GET /groundtruth/order-sensitivity` — flip rate and Δ agreement per judge × criterion
- Frontend: **Arena → Corpus tab**

## Infrastructure notes

- Ollama is single-threaded (`OLLAMA_NUM_PARALLEL=1`) — judges run sequentially
- qwen3:1.7b requires `think: false` via LiteLLM to disable thinking mode (prevents unbounded token generation)
- LiteLLM timeout set to 600s per model (`infra/litellm_config.yaml`)
- Per-judge skip logic: `groundtruth.py run` checks `(case_id, question_order, judge_model)` before submitting — granular resume after crash
- `timeout=None` in the run client — no client-side timeout; the service handles its own 300s per Ollama call
