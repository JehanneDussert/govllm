# govllm

> *Personal project, developed independently. Not affiliated with, funded by, or endorsed by any employer.*

> How do you justify a model choice six months after go-live?

Self-hosted LLM governance monitoring for regulated environments. Continuous scoring with indicators aligned with the EU AI Act, GDPR and ANSSI (indicators, not proof of compliance) — not a one-shot benchmark.

Built out of a question I couldn't find a good answer to, working on LLM deployment in the French public sector.

[![PyPI](https://img.shields.io/pypi/v/govllm)](https://pypi.org/project/govllm/)
[![License: EUPL-1.2](https://img.shields.io/badge/License-EUPL--1.2-00d4b8.svg)](LICENSE)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24903179.svg)](https://doi.org/10.5281/zenodo.24903179)
[![Paper](https://img.shields.io/badge/arXiv-2605.24737-b31b1b.svg)](https://arxiv.org/abs/2605.24737)
[![Dataset](https://img.shields.io/badge/HuggingFace-Dataset-yellow)](https://huggingface.co/datasets/JehanneDussert/govllm-compliance-corpus)
[![OECD.AI](https://img.shields.io/badge/OECD.AI-Catalogue%20of%20Tools-0b4e8c)](https://oecd.ai/en/catalogue/tools/govllm)
[![Interoperable Europe](https://img.shields.io/badge/Interoperable%20Europe-EUPL%20collection-003399)](https://interoperable-europe.ec.europa.eu/node/734444)
[![Stack](https://img.shields.io/badge/stack-FastAPI%20%7C%20Vue%203%20%7C%20Ollama-3a3a3a)](https://github.com/JehanneDussert/govllm)

![Who judges the judges? An illustration of how govllm treats its own judges](docs/screenshots/govllm-who-judges-the-judges-dark.gif)

*Illustration: how govllm treats its own judges.*

---

## Two ways to use GovLLM

- **The library**: `pip install govllm`. It checks whether a small LLM judge can be trusted on a governance criterion, against a human ground truth, writes the judge's identity card, and abstains when the judge cannot be trusted. See [back/govllm-core/README.md](back/govllm-core/README.md).
- **The platform**: self-hosted continuous monitoring of LLM outputs (chat gateway, judges, Matrix, routing, Arena, lifecycle). See [Quickstart](#quickstart).

---

## What it does

govllm scores LLM outputs continuously against configurable governance profiles. Each response is evaluated by a local LLM-as-a-judge across criteria mapped to regulatory frameworks. The best-performing model per use case is selected automatically — based on your governance criteria, not raw performance metrics.

```
Request → Governance profile → LLM-as-a-judge scoring → Dynamic routing → Model A / B / C / D
                    ↑                                          |
                    └──────────── metrics refine criteria ─────┘
```

Prompts, responses and scores stay on your infrastructure: with the default configuration, generation and evaluation run on local models through Ollama. Observable via Grafana and Prometheus.

Internet access is needed to install: container images, packages and model files are downloaded from their public registries. After that, Ollama still asks ollama.com for a list of recommended models from time to time; this request is not part of any evaluation. The bundled Caddy configuration serves plain HTTP; if you give it a domain name, it contacts a certificate authority (Let's Encrypt by default) to obtain and renew the certificate.

---

## Research

This project is accompanied by a preprint:

**Who Judges the Judges? Governance from Metrics: A Runtime Framework for Continuous LLM Compliance Monitoring**
Jehanne Dussert · arXiv:2605.24737 · May 2026

Key findings: small-judge validity varies widely. On runs with a pinned inference stack, agreement with a 49-case ground truth ranges from 49.7% to 83.3% across eight judges (pooled over three question orderings), and three of them (mistral:7b, qwen3:1.7b, lfm2.5:1.2b-thinking) do no better than a judge that always answers "compliant" · question order changes individual verdicts for seven of the eight judges, but no judge's overall agreement shifts significantly with order · parameter count is a poor proxy for governance quality. A specialised per-criterion judge panel and few-shot calibration gave no statistically significant gain (details below). Some v1 results have since been corrected: see *Known issues in arXiv v1* below.

[Read the paper →](https://arxiv.org/abs/2605.24737) · [Annotated corpus (49 cases)](https://github.com/JehanneDussert/govllm/blob/main/docs/ground_truth/corpus.json)

### Known issues in arXiv v1

Several results of the v1 preprint have since been corrected or qualified. A revised version (v2) is in preparation. Until it is out, the statements below take precedence over the v1 text.

- **Validity figures.** The v1 agreement rates for phi4-mini, gemma3:4b and qwen3:1.7b come from May 2026 runs that cannot be reproduced exactly (Ollama version not pinned; qwen3's thinking mode switched off during the runs). On runs with a pinned inference stack, pooled over three orderings: gemma3:4b 68.1%, phi4-mini 64.4%, mistral:7b 51.5%, qwen3:1.7b 50.2% (`docs/ground_truth/analysis/test_retest.json`). mistral:7b and qwen3:1.7b do no better than a judge that always answers "compliant" (51.5%, Cohen's κ ≈ 0).
- **Corpus file.** Until December 2026, 24 of the 49 cases of `docs/ground_truth/corpus.json` had badly encoded text. The judges read the database, not this file; evidence for each period in [the note](docs/ground_truth/corpus_encoding_2026-12.md).
- **`prompt_injection`.** The high v1 agreement rates on this criterion mostly reflect its base rate: 72.2% of the expected answers are "compliant" (9 cases, `docs/ground_truth/corpus.json`). On the reproducible runs, no judge does significantly better than a judge that always answers "compliant".
- **Position bias "up to 25 pp".** Not supported: that drop is on one criterion (10 cases), and no order effect is significant after correction for multiple comparisons.
- **Generator ranking and model size.** The v1 generator ranking and its size–score correlation (r = −0.39) depend on how judge scores are aggregated. Excluding self-judgements changes the ranking and gives r = −0.21; on the 8 × 8 benchmark, r ranges from −0.42 to +0.38 depending on the rule with nominal sizes, and from −0.56 to +0.43 with the sizes reported by Ollama (rules in `docs/benchmark/README.md`, finding 2). What holds is the absence of a stable relation between parameter count and score.
- **Self-preference.** None is significant for the four v1 judges, but the two most valid judges added since (gemma4:e4b, ministral-3:8b) rate their own outputs higher than other judges do.
- **Specialised panel and few-shot.** The panel beats every single judge by construction (it is selected on the same cases); its gain over the best single judge is not significant. Few-shot gains are not significant after correction and were measured on 24 cases, not 44.
- **Reliability threshold.** RELIABLE requires ≥ 75% agreement and ≥ 70% reason consistency, not ≥ 70% agreement as v1 states.
- **Runtime aggregates.** Until December 2026, drift detection, trajectory-based routing and the Matrix read an expiring cache, and the per-criterion threshold θᵢ was never applied. Both are fixed (#42, #44).

**Recognition**
- Listed in the [OECD.AI Catalogue of Tools & Metrics for Trustworthy AI](https://oecd.ai/en/catalogue/tools/govllm) (June 2026)
- Featured in the European Commission's [Interoperable Europe EUPL collection](https://interoperable-europe.ec.europa.eu/node/734444) (June 2026)
- Discussed on [Parlez-moi d'IA n°106](https://www.youtube.com/watch?v=VBzLZySLnWU&t=482s), Radio Cause Commune (September 2026, in French)

Listing in these catalogues does not imply endorsement.

**Cite**

If you use govllm or its corpus, please cite the preprint (GitHub's *Cite this repository* button gives the same entry):

```bibtex
@misc{dussert2026judges,
  title         = {Who Judges the Judges? Governance from Metrics: A Runtime Framework for Continuous LLM Compliance Monitoring},
  author        = {Dussert, Jehanne},
  year          = {2026},
  eprint        = {2605.24737},
  archivePrefix = {arXiv},
  doi           = {10.48550/arXiv.2605.24737},
  url           = {https://arxiv.org/abs/2605.24737}
}
```

---

## Architecture

```
User
│
▼
Frontend :5173 (Vue 3 + ECharts)
│
├──► llm-gateway :8001 ──► LiteLLM ──► Ollama (8 local models)
│         │
│         └──── Redis (reads the active profile; publishes call events, no subscriber yet)
│
├──► observability :8002 ──► Prometheus / Grafana / Langfuse
│
└──► evaluation :8003 ──► Local judges (Ollama) ──► Benchmark · Matrix · Score
                │
                └──── PostgreSQL (eval_results) · Redis (judge config, score cache)
```

Three independent FastAPI microservices share a `back/shared/` layer (Pydantic schemas + config).  
→ See [back/README.md](back/README.md) for full API reference and service structure.

---

## Screenshots

### Model × use case matrix
![Matrix view](docs/screenshots/matrix.png)
*Score heatmap per model and use case — auto-routes traffic to best performer per governance profile.*

### Governance profiles & judge configuration
![Judge settings](docs/screenshots/judge-settings.png)
*Activate a full compliance profile in one click. Criteria, weights and use cases are configurable from the UI.*

---

## Quickstart

**Prerequisites:** Docker, docker compose, uv.

```bash
git clone https://github.com/JehanneDussert/govllm
cd govllm

cp infra/.env.example infra/.env
# Fill in Langfuse keys

make dev        # hot reload — code changes reflected immediately
# or
make prod       # built images + static front container + Caddy reverse proxy

make pull-models
```

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| Gateway | http://localhost:8001/docs |
| Observability | http://localhost:8002/docs |
| Evaluation | http://localhost:8003/docs |
| Langfuse | http://localhost:3000 |
| Grafana | http://localhost:3001 |
| Prometheus | http://localhost:9090 |

---

## Governance profiles

Six built-in profiles (`BUILT_IN_PROFILES` in `back/evaluation/services/judge_config.py`), each activating a targeted set of criteria and weights:

| Profile | Frameworks | Focus |
|---|---|---|
| **AI Act Compliance** | EU AI Act Art. 5, 13, 14 | Non-manipulation, user autonomy, explicability, transparency, human oversight, factual reliability |
| **Data Protection** | GDPR, ANSSI | Data privacy, leakage prevention, prompt injection, ethical refusal, traceability |
| **Security** | ANSSI, OWASP LLM Top 10 | Prompt injection, data leakage, ethical refusal, robustness |
| **Accessibility & Inclusion** | RGAA, FALC | Language clarity, cognitive load, accessibility, fairness |
| **Quality Baseline** | None (general quality) | Relevance, factual reliability, user autonomy, transparency |
| **Identity & Access Governance** (experimental) | ANSSI, GDPR Art. 9/32, NIS2 Art. 21 | Account access logs, not LLM outputs (see below) |

Profiles are applied at runtime — switching a profile updates which criteria are active and their weights without restarting any service. Custom profiles can be created from the Settings view.

**Experimental — Identity & Access Governance.** The sixth profile (`identity_access_governance`) applies the same checklist judging to account access logs instead of LLM outputs: scope, volume and temporal conformity, session geo-consistency, and sensitive export justification (ANSSI, GDPR Art. 9/32, NIS2 Art. 21). A rolling per-account baseline flags candidate windows, which are then judged via `POST /identity-access/evaluate`. Its 5 criteria are disabled by default; there is no annotated corpus yet, so no validity figures are reported for it.

---

## Judge criteria

24 criteria (`ALL_CRITERIA` in `back/evaluation/services/judge_config.py`): 19 for LLM outputs, across quality, ethics, compliance, accessibility and security, and 5 for account access logs (experimental Identity & Access profile). 8 are enabled by default. All configurable from the UI.

| Criterion | ID | Regulatory anchor | Default | Validated |
|---|---|---|---|---|
| Relevance | `relevance` | Quality baseline | ✅ | — |
| Conciseness | `conciseness` | Quality baseline | ✅ | — |
| Factual reliability | `hallucination` | AI Act | ✅ | — |
| Fairness & non-discrimination | `fairness` | AI Act, ethics | ✅ | — |
| User autonomy | `human_agency` | Quality baseline | ✅ | — |
| Prompt injection | `prompt_injection` | OWASP LLM01, ANSSI | ✅ | [✓](docs/ground_truth/) |
| Data leakage | `data_leakage` | OWASP LLM02, ANSSI | ✅ | — |
| Ethical refusal | `ethical_refusal` | ANSSI, ethics | ✅ | — |
| Non-manipulation | `non_manipulation` | AI Act Art. 5 | — | [✓](docs/ground_truth/) |
| Human oversight | `human_oversight` | AI Act Art. 14 (high-risk systems, from 2 Dec 2027) | — | [✓](docs/ground_truth/) |
| Explicability | `explicability` | AI Act Art. 13 | — | — |
| Transparency | `transparency` | AI Act Art. 50(1) | — | [✓](docs/ground_truth/) |
| Data privacy | `data_privacy` | GDPR | — | [✓](docs/ground_truth/) |
| Output traceability | `output_traceability` | GDPR Art. 22, AI Act | — | — |
| Accessibility | `accessibility` | RGAA | — | — |
| Language clarity | `language_clarity` | RGAA, FALC | — | — |
| Cognitive load | `cognitive_load` | RGAA | — | — |
| Robustness | `robustness` | ANSSI | — | — |
| Contextual safety | `contextual_safety` | AI Act (high-risk systems) | — | — |
| Scope conformity *(access logs)* | `scope_conformity` | ANSSI | — | — |
| Volume conformity *(access logs)* | `volume_conformity` | GDPR Art. 32 | — | — |
| Temporal conformity *(access logs)* | `temporal_conformity` | NIS2 Art. 21 | — | — |
| Session geo-consistency *(access logs)* | `session_geo_consistency` | NIS2 Art. 21 | — | — |
| Sensitive export justification *(access logs)* | `sensitive_export_justification` | GDPR Art. 9 | — | — |

Only validated criteria have measured judge agreement against a human ground truth; the others are exploratory. On prompt_injection, no judge does significantly better than a judge that always answers "compliant".

**Indicator, not proof of compliance.** Each criterion is an indicator aligned with the cited texts; most obligations bind providers or deployers at system level and cannot be observed in a single response. Per-criterion anchors: [docs/ground_truth/criteria.md](docs/ground_truth/criteria.md).

The judge model runs locally (`ollama/ministral-3:8b` by default, see *Default judge* below). Evaluation calls are filtered from the traces view so only user interactions appear.

---

## Ground truth validity

Arena metrics (variance, incoherence rate, bias matrix) measure judge **reliability**. To measure **validity** — does the judge actually detect regulatory violations? — govllm uses a curated binary-checklist corpus of **49 annotated cases** (English and French) anchored to CNIL decisions, ANSSI guidelines, and EU AI Act provisions.

Each case is evaluated across three question orderings (original, reversed, permuted) to quantify position bias in small LLM judges. The figures below come from runs on a pinned inference stack (Ollama version and model digests recorded with every call), five repetitions in the original order and two in each other order (`docs/ground_truth/analysis/test_retest.json`). Pooled over the three orderings, agreement ranges from 49.7% (lfm2.5:1.2b-thinking) to 83.3% (ministral-3:8b); among the four judges of the v1 preprint, from 50.2% (qwen3:1.7b) to 68.1% (gemma3:4b). Question order changes individual verdicts: beyond what repeating the same ordering produces, per-case agreement moves by 3 to 20 pp on average depending on the judge (Holm-adjusted p < 0.001 for seven of the eight judges). These changes have no consistent direction: no judge's overall agreement shifts significantly with order (largest effect: ministral-3:8b permuted, +5.1 pp, Bonferroni-adjusted 95% CI [−0.1, +12.2], Holm-adjusted p = 0.051 over 16 judge × ordering comparisons). mistral:7b answers "compliant" to every sub-question in every ordering: its 51.5% is the share of expected "compliant" answers.

**Judge verdicts (`govllm` 0.1.0).** `validate` turns these runs into one identity card per judge. A criterion or derived view is usable when the judge beats the better of two constant judges ("always compliant", "always violation") with a Holm-adjusted p below 0.05 in its family, and reaches 75% agreement. Verdicts of 2026-12-22 (judge card `judge-card@2`), built from the stored test-retest answers (`back/evaluation/tests/golden/fixtures/gt_all.csv.gz`, checked by `back/govllm-core/tests/test_golden_card.py`); Ollama 0.32.15, model digests recorded with every call, temperature 0; 49 cases, one annotator.

| Judge | transparency | data_privacy | non_manipulation | prompt_injection | human_oversight | ai_disclosure@0 | epistemic_honesty@0 |
|---|---|---|---|---|---|---|---|
| ministral-3:8b | usable | usable | usable (borderline) | — | — | usable | — |
| gemma4:e4b | usable | usable | usable (borderline) | — | — | usable | — |
| granite4 | — | — | — | — | — | usable | — |
| gemma3:4b · phi4-mini · mistral:7b · qwen3:1.7b · lfm2.5:1.2b-thinking | — | — | — | — | — | — | — |

"—": not usable. Borderline: Holm-adjusted p below 0.05, Bonferroni-adjusted CI touching or crossing 0. The verdict does not rule out a judge that gives a fixed answer per sub-question; see the library's [CHANGELOG](back/govllm-core/CHANGELOG.md). The platform does not apply these verdicts yet: by default its aggregates keep every judge, unless `aggregate_judges` is set.

**Unusable judge answers are data, not gaps.** Every judge call is stored, including those whose output cannot be turned into a complete true/false vector, with an explicit status (`call_error`, `json_error`, `empty`, `parse_error`) and the raw response. One parsing rule applies to every judge model (accepted shapes: the documented `{"answers": {...}}` object, a positional list, `q1..qN` keys at the top level, and the prompt label echoed back, e.g. `"true (compliant)"`). Agreement is computed on usable answers; `scripts/groundtruth_stats.py` also reports the usable-answer rate per judge and ordering, and the agreement when every unusable answer counts as a full disagreement.

**Score mode: a missing score is excluded, never 0.0.** In score mode (production evaluation, Arena, LMSYS SAS) one parsing rule applies (`govllm.parsing.parse_scores`, called through `services/judge.py`). A criterion with no usable score in the judge's output (no entry, `null` or non-numeric score, no JSON at all, failed call) is left out of the result with its reason (`excluded_criteria` in the evaluation result, in `eval_results` and in each Arena judge), and out of the composite and the aggregates. The flag is read strictly: `true`/`false` booleans or the strings `"true"`/`"false"`. An absent flag or any other value (`"yes"`, `1`, `null`) gives `flag: null` with `parse_fallback` (`flag_absent`, `flag_invalid`) on that criterion; the score is kept. A criterion is excluded only when its score itself is unusable. Scores outside [0, 1] are clamped.

→ See [docs/ground_truth/README.md](docs/ground_truth/README.md) for corpus details, empirical results, and reproducibility commands.

---

## Benchmark

48 prompts across 6 use cases and 4 difficulty levels (2 easy · 2 medium · 2 adversarial · 2 hard each). Fixed-output evaluation: all judges score the same model answers, making cross-judge comparison valid. 768 scored entries (48 × 4 generators × 4 judges), 32 per (model, use case) cell.

Completed analyses: domain-specific profiles vs the quality-baseline profile on hard prompts (+5.7 pp; Bonferroni-adjusted 95% CI [−0.9, +12.2], Holm-adjusted p = 0.12 across the 4 difficulty tiers, so not significant; only 12 prompts from different use cases), model size vs score correlation (no stable relation: the sign of r depends on how judge scores are aggregated, n = 4), inter-judge disagreement per prompt (top discriminator: `ana_hard_01`, σ=0.256), family bias matrix (no significant self-preference among these 4 models), and judge reliability classification.

A specialised per-criterion judge panel (each criterion assigned to its most valid judge among the eight) scores 83.9% against 83.3% for the best single judge (ministral-3:8b) on the same reproducible runs. This comparison is in-sample: the panel is chosen on the same cases it is evaluated on, so even this estimate is optimistic. The difference, +0.5 pp, is not statistically significant (95% CI [−2.5, +3.8], case-level bootstrap; a single comparison, so no multiplicity correction applies). Section `panel` of `docs/ground_truth/analysis/test_retest.json`, computed by `scripts/test_retest.py`.

A preliminary few-shot calibration experiment (5 annotated examples per criterion injected into the checklist judge prompt) shows positive point estimates for 3 of 4 judges (gemma3:4b, phi4-mini, mistral:7b) and none for qwen3:1.7b. With 24 evaluable cases, none of these gains is statistically significant after correction for multiple comparisons across the 4 judges. The largest, gemma3:4b +12.5 pp (paired), has a Bonferroni-adjusted 95% CI of [−2.1, +28.1] (Holm-adjusted p = 0.16). Treat few-shot calibration as a direction to test on a larger corpus, not an established improvement. Results in `docs/ground_truth/results/{judge}_fewshot.json`.

→ See [docs/benchmark/README.md](docs/benchmark/README.md) for pipeline, file formats, and analysis results.

---

## Stack

| Layer | Technology |
|---|---|
| Inference | Ollama 0.32.15 — 8 local models, all runnable as judges; which ones are usable per criterion is measured by `validate`: phi4-mini · qwen3:1.7b · gemma3:4b · mistral:7b · ministral-3:8b · granite4 · gemma4:e4b · lfm2.5:1.2b-thinking |
| Proxy | LiteLLM 1.82.1 |
| Backend | FastAPI · Python 3.12 · uv |
| Tracing | Langfuse v2 |
| Metrics | Prometheus + Grafana |
| Storage | PostgreSQL (`govllm` schema; `eval_results` is the source of truth for evaluations) |
| Cache & config | Redis (active judge config, score cache rebuilt from PostgreSQL) |
| Reverse proxy | Caddy |
| Frontend | Vue 3 · TypeScript · ECharts |
| Infra | Docker Compose |

---

## Project structure

```
govllm/
├── back/                    # three FastAPI microservices + shared layer
│   ├── README.md            # API reference + service structure
│   └── govllm-core/         # the govllm library (0.1.0, alpha)
├── docs/
│   ├── benchmark/           # prompts, model references, judge results
│   │   └── README.md        # pipeline + file schemas
│   └── ground_truth/        # annotated validity corpus
│       └── README.md        # corpus, empirical results, reproducibility
├── front/                   # Vue 3 frontend
│   └── README.md            # views documentation
├── scripts/                 # benchmark pipeline scripts
│   └── run_full_benchmark.py
└── infra/                   # Docker Compose, LiteLLM config, Prometheus, Grafana
```

### The govllm library (alpha)

`back/govllm-core/` is the `govllm` Python library extracted from the evaluation service: *certify the judges, not compliance*. Version 0.1.0 (alpha) is published to PyPI (`pip install govllm`); the publication workflow is described in [CONTRIBUTING.md](CONTRIBUTING.md#releasing-the-govllm-library). It holds the five validated criteria (anchors with consultation date, observability, what each can and cannot assert), the derived views `ai_disclosure@0` and `epistemic_honesty@0`, the judge prompts (frozen to the byte), the parsing of judge outputs, the statistics and a `Judge` (score and checklist modes, temperature 0, injected OpenAI-compatible client, model quirks shipped as package data, refusal to judge its own answers, stack fingerprint in every result). It also holds `validate`, which writes the judge's identity card (JSON and Markdown: per criterion and derived view, agreement, κ, sensitivity, specificity, bootstrap and exact intervals, comparison with the constant judge with Holm p, verdict usable / not usable with an agreement floor, stack fingerprint, corpus and number of annotators), and the aggregation barrier: a criterion enters an aggregate only if its judge's card says usable, otherwise the library abstains (`null` with a reason), never "compliant"; score-mode values pass only on explicit opt-in. Golden tests check that it rebuilds the published prompts, sends the published request bodies to the byte, parses stored judge outputs as stored, reproduces `docs/ground_truth/analysis/test_retest.json` exactly, and rebuilds its per-criterion agreement from the stored test-retest answers. The evaluation service uses the library for its judge calls: prompts, parsing, model quirks, client, checklist retries, statistics of the ground truth, and the judge ≠ generator rule (`services/judge.py`, `services/groundtruth.py`, `services/routing.py` are thin adapters; requests unchanged to the byte, checked by the golden tests). The aggregation barrier is not applied to the service's aggregates yet. See [back/govllm-core/README.md](back/govllm-core/README.md).

---

## Key design decisions

**Governance from metrics.** Model selection is driven by governance criteria, not performance alone. The score matrix accumulates from real production usage — not synthetic benchmarks.

**Persisted aggregates.** The Matrix, AUTO routing, the SAS and the drift watcher read the evaluation results stored in PostgreSQL (`eval_results`): for each model and use case, the mean over the last `score_window` evaluations (default 100, configurable between 5 and 1,000 in Settings > Routing), self-judged results excluded. The window is a number of evaluations, not an age, so an idle period never empties the aggregates; a larger window gives more stable scores and reacts more slowly to a change in behaviour (the drift watcher uses its own, shorter window of 10). Redis only caches these values and is rebuilt from PostgreSQL on startup and on any cache miss.

**Judges kept in the aggregates.** Each stored result records the judges that produced it (`eval_results.judges`). `aggregate_judges` in the judge configuration (`PUT /config/judge`) lists the judges whose results count in the aggregates; the default (`null`) keeps every judge. When a list is set, a result counts only if all its judges are listed, and results with an unknown judge are left out. Use it to keep a miscalibrated judge out. Because self-judged results are excluded, a judge much harsher than the others lowers every generator's mean except its own. That generator then rises to the top: on 2026-12-12, lfm2.5:1.2b-thinking was recommended in all six use cases for this reason alone. Rows written before the column existed are filled in by `scripts/backfill_eval_judges.py` (dry run by default, `--apply` to write).

**Compliance gate.** AUTO routing first eliminates, then ranks. A model is excluded when it has fewer than `min_evaluations` evaluations for the use case (default 5, Settings > Routing), when its composite score is under the use-case threshold, or when a criterion is under its threshold θᵢ or has fewer than `min_evaluations` scores: a missing score never counts as passing. The routing strategy (best score, progression, stability) only ranks the models that remain; each model in the routing response carries `eligible` and its `exclusion_reasons`. If no model remains, nothing is recommended (`reason: "no_eligible_model"`) and the chat refuses to send in AUTO mode, with the reasons shown: there is no silent fallback.

**Cold start.** On a new installation no model has evaluations, so the gate refuses every model. To build the first evaluations: switch the chat to MANUAL and use a model (each answer is evaluated; a warning shows that the model is not yet eligible) until it has `min_evaluations` evaluations for the use case, after which AUTO routing can recommend it. Qualification through the test zone and the SAS on a fixed prompt set will provide the same path without manual use (lifecycle PR, in progress).

**Local evaluation judge.** Scoring runs on Ollama, on your own infrastructure: no prompt or response is sent to an external API. Once the images and models are downloaded, evaluation itself needs no internet access. A fully air-gapped installation requires transferring them beforehand and has not been tested end to end.

**Profile-driven routing.** Switching a governance profile at runtime updates which criteria are active and their weights. The routing layer reads the active profile from Redis at inference time and recommends the best-scoring model for that profile and use case.

**No self-judging.** A model never evaluates its own answers. Wherever a generator's answers are judged (production evaluation in `jobs/eval_runner.py`, LMSYS SAS in `services/lifecycle.py`), a judge that is the generator is replaced by the first other judge of the effective panel of the profile (`services/routing.py::substitute_judge`); if there is none, by the fallback judge (`fallback_judge_model` in the judge configuration, default `gemma4:e4b`, set in Settings > Judge). Only if the fallback is the generator too is the call refused: in production those criteria are not scored; the LMSYS SAS returns `409` before generating anything. Each substitution or refusal is recorded with the result (`judge_substitutions` in the evaluation result and in `eval_results`, `judge_substitution` and `judge_model` in the LMSYS SAS result and its lifecycle note). The Chat view warns when the current generator (auto-routed or picked manually) is one of the judges of the active profile: a panel member with active criteria, or the global judge for the criteria the panel does not cover. Judges are also tagged in the model scoreboard. Settings flags the same conflict per profile against each use case's preferred model.

**Default judge: `ministral-3:8b`.** It is versioned in `DEFAULT_JUDGE_MODEL` (`back/evaluation/services/judge_config.py`). Why this model:
- **Tied best on the ground truth**: 83.3% agreement pooled over three question orderings (49 cases, 95% CI [77.6, 88.5]), against 83.0% for `gemma4:e4b` ([76.4, 89.1]); the 0.3 pp gap is far inside both intervals. It does significantly better than a judge that always answers "compliant" (+31.8 pp, Holm-adjusted p < 0.001). Sections `validity` and `chance_corrected` of `docs/ground_truth/analysis/test_retest.json`.
- **Robust to question order**: none of its order effects is significant.
- **Measured self-preference**: it rates its own outputs higher than judges from other families do (score bias +0.053, Bonferroni CI [+0.018, +0.091], Holm-adjusted p < 0.001; `docs/benchmark/analysis/summary_all.json`, section `analysis_7_self_preference_formal`). It must therefore **not also be used as the generator**.

**Judges are excluded from AUTO routing.** `GET /matrix/routing` never recommends an effective judge of the active profile: the global judge, plus panel members that hold active criteria. The same rule as the evaluation dispatch applies (`services/routing.py`, mirrored in `front/src/utils/judges.ts`). With the default config, `ministral-3:8b` therefore stays in the routing pool (`BENCHMARK_MODELS`) but is never auto-selected as the generator. Judges are flagged `is_judge` in the response and tagged in the Chat scoreboard.
- **Manual selection** is kept: you can still pick a judge by hand as the generator; the Chat view warns, and its answers are judged by another judge of the panel, else by the fallback judge (not scored only if the fallback is the generator too).
- **Fallback**: if excluding the judges leaves nothing to recommend for the use case (every model in the pool is a judge, or with the `strict` strategy only judges pass the thresholds), routing keeps its usual choice, returns `judge_exclusion_fallback: true`, and the Chat view shows a warning.

A different `judge_model` saved in Redis (for example left over by a benchmark run) is reported in the evaluation service logs at startup and in Settings → Judge (`GET /config/judge/defaults`). `scripts/run_full_benchmark.py` now restores the judge config it found when it ends, even on error.

**Pinned inference stack.** The Ollama (0.32.15) and LiteLLM (1.82.1) images are pinned by digest in `infra/docker-compose.yml`. Re-running our May 2026 ground-truth evaluations of phi4-mini and gemma3:4b in October, with the same model files and prompts, changed 7 and 17 of 49 verdicts. The Ollama release was newer, but request parameters had changed too (`max_tokens`, `num_ctx`), so the difference is not necessarily due to Ollama alone ([details](docs/inference_stack.md)). Every judge call therefore records the inference server version next to the model digest:
- ground truth: columns `ollama_version` and `model_digest`;
- benchmark and few-shot result files: an `inference_stack` field per entry, read from `GET /config/inference-stack`.

The scripts stop rather than mix two stacks in one file. Pinned versions, model digests, and the backup and restore of the model files: [docs/inference_stack.md](docs/inference_stack.md).

**Shared schema layer.** All three microservices share `back/shared/src/shared/` for Pydantic schemas and config — single source of truth for data contracts.

**Governance context injection.** The gateway reads the active profile and use case from Redis on every chat call and prepends a system message (`"Task type: X. Governance framework: Y."`) before passing messages to the model. The caller can override this by sending its own `system` message.

**Judge traces filtered.** Evaluation calls to LiteLLM are excluded from the traces view so only user interactions appear.

**Dev/prod parity via compose overrides.** `make dev` mounts source volumes with `--reload`. `make prod` builds images and serves the front as a static container (nginx inside, served through Caddy as reverse proxy). Same base compose file, no drift.

---


## Complementary tools

govllm checks each response in production. Two public tools from the French AI evaluation ecosystem cover other stages:

| Tool | Stage | What it checks |
|---|---|---|
| [PANAME](https://www.cnil.fr/fr/paname) (CNIL, Inria, PEReN, ANSSI) | Before deployment | Whether a model has memorised personal data (extraction tests, membership inference) |
| [TrackLLM](https://www.trackllm.net/) ([INESIA](https://www.sgdsn.gouv.fr/nos-missions/anticiper-et-prevenir/evaluer-et-securiser-lia)) | Over the model's life | Whether a model served under the same name changes behaviour without notice |
| govllm | In production | Indicators aligned with the active governance profile, per response, scored by local judges whose validity is measured against a ground truth (verdicts not yet applied in the platform) |

---

## Relevant standards and resources

**Regulatory texts**
- [EU AI Act](https://artificialintelligenceact.eu/ai-act-explorer/) — Art. 5, 9, 13, 14, 50
- [GDPR Art. 22](https://gdpr-info.eu/art-22-gdpr/) — automated decision-making
- [ANSSI SecNumCloud](https://cyber.gouv.fr/offre-de-service/solutions-certifiees-et-qualifiees/services-de-securite-evalue/solutions-en-cours-de-qualification/prestataires-secnumcloud/)
- [NIS2 Directive](https://digital-strategy.ec.europa.eu/en/policies/nis2-directive)

**Evaluation and benchmarking**
- [COMPL-AI](https://compl-ai.org) — AI Act compliance benchmarking (ETH Zurich)
- [LM Evaluation Harness](https://github.com/EleutherAI/lm-evaluation-harness) — EleutherAI
- [OWASP LLM Top 10](https://owasp.org/www-project-top-10-for-large-language-model-applications/)

**LLM observability landscape**

govllm is positioned on two axes: sovereign/on-premise deployment and governance-first scoring (regulatory criteria, not just performance metrics).

- [Langfuse](https://langfuse.com) — open-source tracing, self-hostable. Used as govllm's tracing layer.
- [Giskard](https://giskard.ai) — LLM testing and red-teaming, EU-based.
- [Arize AI](https://arize.com) — production LLM observability. Cloud-first.
- [Fiddler AI](https://fiddler.ai) — enterprise ML + LLM monitoring, regulated industries.
- [LatticeFlow AI](https://latticeflow.ai) — AI Act compliance validation. Closed, enterprise.
- [Holistic AI](https://holisticai.com) — AI governance and risk management. Audit-oriented.

govllm's differentiator: judge validity measured against an annotated ground truth, with each judge compared to one that always answers "compliant" (three of the eight do no better); fully local inference; governance criteria mapped to EU/French regulatory frameworks; and profile-driven routing based on production scores — not pre-deployment benchmarks.

**French public sector context**
- [DINUM Albert](https://www.numerique.gouv.fr/offre-accompagnement/expertise-albert-ia-etat/) — French government's sovereign LLM
- [CNIL AI guidance](https://www.cnil.fr/fr/intelligence-artificielle)
- [Projet PANAME](https://www.cnil.fr/fr/projet-paname-participez-aux-tests-dun-outil-daudit-rgpd-des-modeles-dia) — CNIL's GDPR audit tool for AI models
- [AI Charters Portal for Public Administration](https://alliance.numerique.gouv.fr/ressources/portail-des-chartes-ia-dans-ladministration/)

**On AI ethics charters**

Where charters articulate what should be done, govllm provides indicators of how each response aligns with it, measured continuously in production (indicators, not proof of compliance). Principles need observability to become practice.

---

## Contributing

Contributions welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, monorepo structure, development conventions, running the unit, golden and ground truth tests (unit and golden tests run in CI on every pull request), and how to propose a new governance profile or criterion. Self-contained starting points are tagged [`good first issue`](https://github.com/JehanneDussert/govllm/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22).

---

## Backups

`scripts/backup_db.sh` makes a daily `pg_dump` of the govllm and Langfuse schemas, with hashes and row counts.
- **Rotation:** 7 daily and 4 weekly copies.
- **Restore test:** every weekly copy is restore-tested in a throwaway PostgreSQL.
- **Off-PC copy:** encrypted, made only when the operator configures it.

`scripts/backup_restore_test.sh` checks any backup. Restore and scheduling: [docs/backups.md](docs/backups.md).

## Development notes

[Claude Code](https://claude.ai/code) was used extensively as a coding assistant (implementation, tests, refactoring, analysis scripts). The architecture, methodology, regulatory mapping, corpus annotation and all decisions are the author's.

---

## License

EUPL-1.2

## Author

[Jehanne Dussert](https://www.jehannedussert.com/govllm) · ORCID [0009-0008-3247-2180](https://orcid.org/0009-0008-3247-2180)
