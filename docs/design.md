# Platform design

How the GovLLM platform works. This text comes from the main README, which stays short.

- [What the platform does](#what-the-platform-does)
- [What leaves the infrastructure](#what-leaves-the-infrastructure)
- [Quickstart](#quickstart)
- [Architecture](#architecture)
- [Stack](#stack)
- [Project structure](#project-structure)
- [The GovLLM library (alpha)](#the-govllm-library-alpha)
- [Key design decisions](#key-design-decisions), including the [default judge](#default-judge)
- [Backups](#backups)
- [Development notes](#development-notes)

## Why GovLLM

> How do you justify a model choice six months after go-live?

Self-hosted LLM governance monitoring for regulated environments. Continuous scoring with indicators aligned with the EU AI Act, GDPR and ANSSI (indicators, not proof of compliance) — not a one-shot benchmark.

Built out of a question I couldn't find a good answer to, working on LLM deployment in the French public sector.

- **The library** (`pip install govllm`, alpha): test a judge, get its identity card, abstain when it cannot be trusted.
- **The platform**: self-hosted, continuous monitoring of LLM outputs for regulated environments, with chat gateway, judges, model matrix and routing. See the [Quickstart](#quickstart).

In more detail:

- **The library**: `pip install govllm`. It checks whether an LLM judge can be trusted on a governance criterion, against a human ground truth, writes the judge's identity card, and abstains when the judge cannot be trusted. See [back/govllm-core/README.md](../back/govllm-core/README.md).
- **The platform**: self-hosted continuous monitoring of LLM outputs (chat gateway, judges, Matrix, routing, Arena, lifecycle). See [Quickstart](#quickstart).

## What the platform does

![Who judges the judges? An illustration of how GovLLM treats its own judges](screenshots/govllm-who-judges-the-judges-dark.gif)

*Illustration: how GovLLM treats its own judges.*

GovLLM scores LLM outputs continuously against configurable governance profiles. Each response is evaluated by a local LLM-as-a-judge across criteria mapped to regulatory frameworks. The best-performing model per use case is selected automatically — based on your governance criteria, not raw performance metrics.

```
Request → Governance profile → LLM-as-a-judge scoring → Dynamic routing → Model A / B / C / D
                    ↑                                          |
                    └──────────── metrics refine criteria ─────┘
```

### Model × use case matrix

*Score heatmap per model and use case — auto-routes traffic to best performer per governance profile.*

## What leaves the infrastructure

Prompts, responses and scores stay on your infrastructure: with the default configuration, generation and evaluation run on local models through Ollama. Observable via Grafana and Prometheus.

Internet access is needed to install: container images, packages and model files are downloaded from their public registries. After that, Ollama's cloud features are turned off (`OLLAMA_NO_CLOUD=1`), including its periodic request to ollama.com for a list of recommended models. Downloading another model still needs internet access. The bundled Caddy configuration serves plain HTTP; if you give it a domain name, it contacts a certificate authority (Let's Encrypt by default) to obtain and renew the certificate.

## Quickstart

**Prerequisites:** Docker with Docker Compose, git and make.

```bash
git clone https://github.com/JehanneDussert/govllm
cd govllm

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

### Settings and passwords

On the first start, `make dev` and `make prod` create `infra/.env` with random passwords and keys (`infra/init-env.sh`; `infra/init-env.ps1` does the same on Windows without Git Bash). They never change an existing file. Langfuse creates its project and its API keys by itself at startup.

- **Keep `infra/.env`:** the database only opens with the password of its first start. If the file is missing while the data exists, the script stops instead of creating new passwords. It also stops when Docker is closed or does not answer, because it cannot see existing data then.
- **Sign in to Langfuse** at http://localhost:3000 with `LANGFUSE_INIT_USER_EMAIL` and `LANGFUSE_INIT_USER_PASSWORD`, both in `infra/.env`.
- **Older installations** keep their own file, keys and account. Without `LANGFUSE_INIT_ORG_ID`, Langfuse creates nothing.
- **`scripts/run_fewshot_groundtruth.py`** needs the LiteLLM key of `infra/.env`: set `GOVLLM_LITELLM_KEY`.

### Opening a service to the network

Every port is published on `127.0.0.1`: the stack answers on your machine only. This is deliberate, because most services have no authentication (Redis, Ollama, Prometheus, the three GovLLM APIs, the frontend).

To open one, name it in a file of your own, for example `infra/docker-compose.network.yml`, and leave the others closed:

```yaml
services:
  grafana:
    ports: !override
      - "192.168.1.10:3001:3000"   # this machine's address on the network
```

```bash
docker compose --env-file infra/.env -f infra/docker-compose.yml -f infra/docker-compose.dev.yml \
  -f infra/docker-compose.network.yml up -d --no-deps grafana
```

- **Do not open Redis, PostgreSQL, Ollama or the dev frontend** (Vite's development server is not meant to be exposed). For the platform itself, use `make prod` behind a reverse proxy that handles authentication and HTTPS.
- **The frontend alone is not enough:** the browser calls the three APIs directly. Their addresses are in `VITE_*_URL`, and `ALLOWED_ORIGINS` must list the frontend's address.
- **Change `LITELLM_API_KEY` first** if you open LiteLLM: `sk-dummy` is a public example.
- **With a key of your own**, `scripts/run_fewshot_groundtruth.py` needs it too: set `GOVLLM_LITELLM_KEY` (its default is `sk-dummy`).
- **Windows:** `localhost` tries IPv6 first, which costs a Python script about 2 seconds per connection. Use `127.0.0.1` in scripts.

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
→ See [back/README.md](../back/README.md) for full API reference and service structure.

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

## Project structure

```
govllm/
├── back/                    # three FastAPI microservices + shared layer
│   ├── README.md            # API reference + service structure
│   └── govllm-core/         # the GovLLM library (alpha)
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

## The GovLLM library (alpha)

`back/govllm-core/` is the `govllm` Python library extracted from the evaluation service: *certify the judges, not compliance*. It is in alpha and published to PyPI (`pip install govllm`); for the current version, see [PyPI](https://pypi.org/project/govllm/) or the [CHANGELOG](../back/govllm-core/CHANGELOG.md). The publication workflow is described in [CONTRIBUTING.md](../CONTRIBUTING.md#releasing-the-govllm-library). It holds the five validated criteria (anchors with consultation date, observability, what each can and cannot assert), the derived views `ai_disclosure@0` and `epistemic_honesty@0`, the judge prompts (frozen to the byte), the parsing of judge outputs, the statistics and a `Judge` (score and checklist modes, temperature 0, injected OpenAI-compatible client, model quirks shipped as package data, refusal to judge its own answers, stack fingerprint in every result). It also holds `validate`, which writes the judge's identity card (JSON and Markdown: per criterion and derived view, agreement, κ, sensitivity, specificity, bootstrap and exact intervals, comparison with the constant judge with Holm p, verdict usable / not usable with an agreement floor, stack fingerprint, corpus and number of annotators), and the aggregation barrier: a criterion enters an aggregate only if its judge's card says usable, otherwise the library abstains (`null` with a reason), never "compliant"; score-mode values pass only on explicit opt-in. Golden tests check that it rebuilds the published prompts, sends the published request bodies to the byte, parses stored judge outputs as stored, reproduces `docs/ground_truth/analysis/test_retest.json` exactly, and rebuilds its per-criterion agreement from the stored test-retest answers. The evaluation service uses the library for its judge calls: prompts, parsing, model quirks, client, checklist retries, statistics of the ground truth, and the judge ≠ generator rule (`services/judge.py`, `services/groundtruth.py`, `services/routing.py` are thin adapters; requests unchanged to the byte, checked by the golden tests). The aggregation barrier is not applied to the service's aggregates yet. See [back/govllm-core/README.md](../back/govllm-core/README.md).

## Key design decisions

**Governance from metrics.** Model selection is driven by governance criteria, not performance alone. The score matrix accumulates from real production usage — not synthetic benchmarks.

**Persisted aggregates.** The Matrix, AUTO routing, the SAS and the drift watcher read the evaluation results stored in PostgreSQL (`eval_results`): for each model and use case, the mean over the last `score_window` evaluations (default 100, configurable between 5 and 1,000 in Settings > Routing), self-judged results excluded. The window is a number of evaluations, not an age, so an idle period never empties the aggregates; a larger window gives more stable scores and reacts more slowly to a change in behaviour (the drift watcher uses its own, shorter window of 10). Redis only caches these values and is rebuilt from PostgreSQL on startup and on any cache miss.

**Judges kept in the aggregates.** Each stored result records the judges that produced it (`eval_results.judges`). `aggregate_judges` in the judge configuration (`PUT /config/judge`) lists the judges whose results count in the aggregates; the default (`null`) keeps every judge. When a list is set, a result counts only if all its judges are listed, and results with an unknown judge are left out. Use it to keep a miscalibrated judge out. Because self-judged results are excluded, a judge much harsher than the others lowers every generator's mean except its own. That generator then rises to the top: on 2026-12-12, lfm2.5:1.2b-thinking was recommended in all six use cases for this reason alone. Rows written before the column existed are filled in by `scripts/backfill_eval_judges.py` (dry run by default, `--apply` to write).

**Compliance gate.** AUTO routing first eliminates, then ranks. A model is excluded when it has fewer than `min_evaluations` evaluations for the use case (default 5, Settings > Routing), when its composite score is under the use-case threshold, or when a criterion is under its threshold θᵢ or has fewer than `min_evaluations` scores: a missing score never counts as passing. The routing strategy (best score, progression, stability) only ranks the models that remain; each model in the routing response carries `eligible` and its `exclusion_reasons`. If no model remains, nothing is recommended (`reason: "no_eligible_model"`) and the chat refuses to send in AUTO mode, with the reasons shown: there is no silent fallback.

**Cold start.** On a new installation no model has evaluations, so the gate refuses every model. To build the first evaluations: switch the chat to MANUAL and use a model (each answer is evaluated; a warning shows that the model is not yet eligible) until it has `min_evaluations` evaluations for the use case, after which AUTO routing can recommend it. Qualification through the test zone and the SAS on a fixed prompt set will provide the same path without manual use (lifecycle PR, in progress).

**Local evaluation judge.** Scoring runs on Ollama, on your own infrastructure: no prompt or response is sent to an external API. Once the images and models are downloaded, evaluation itself needs no internet access. A fully air-gapped installation requires transferring them beforehand and has not been tested end to end.

**Profile-driven routing.** Switching a governance profile at runtime updates which criteria are active and their weights. The routing layer reads the active profile from Redis at inference time and recommends the best-scoring model for that profile and use case.

**No self-judging.** A model never evaluates its own answers. Wherever a generator's answers are judged (production evaluation in `jobs/eval_runner.py`, LMSYS SAS in `services/lifecycle.py`), a judge that is the generator is replaced by the first other judge of the effective panel of the profile (`services/routing.py::substitute_judge`); if there is none, by the fallback judge (`fallback_judge_model` in the judge configuration, default `gemma4:e4b`, set in Settings > Judge). Only if the fallback is the generator too is the call refused: in production those criteria are not scored; the LMSYS SAS returns `409` before generating anything. Each substitution or refusal is recorded with the result (`judge_substitutions` in the evaluation result and in `eval_results`, `judge_substitution` and `judge_model` in the LMSYS SAS result and its lifecycle note). The Chat view warns when the current generator (auto-routed or picked manually) is one of the judges of the active profile: a panel member with active criteria, or the global judge for the criteria the panel does not cover. Judges are also tagged in the model scoreboard. Settings flags the same conflict per profile against each use case's preferred model.

<a id="default-judge"></a>
**Default judge: `ministral-3:8b`.** It is versioned in `DEFAULT_JUDGE_MODEL` (`back/evaluation/services/judge_config.py`). Why this model:
- **Tied best on the ground truth**: 83.3% agreement pooled over three question orderings (49 cases, 95% CI [77.6, 88.5]), against 83.0% for `gemma4:e4b` ([76.4, 89.1]); the 0.3 pp gap is far inside both intervals. It does significantly better than a judge that always answers "compliant" (+31.8 pp, Holm-adjusted p < 0.001). Sections `validity` and `chance_corrected` of `docs/ground_truth/analysis/test_retest.json`.
- **Robust to question order**: none of its order effects is significant.
- **Measured self-preference**: it rates its own outputs higher than judges from other families do (score bias +0.053, Bonferroni CI [+0.018, +0.091], Holm-adjusted p < 0.001; `docs/benchmark/analysis/summary_all.json`, section `analysis_7_self_preference_formal`). It must therefore **not also be used as the generator**.

**Judges are excluded from AUTO routing.** `GET /matrix/routing` never recommends an effective judge of the active profile: the global judge, plus panel members that hold active criteria. The same rule as the evaluation dispatch applies (`services/routing.py`, mirrored in `front/src/utils/judges.ts`). With the default config, `ministral-3:8b` therefore stays in the routing pool (`BENCHMARK_MODELS`) but is never auto-selected as the generator. Judges are flagged `is_judge` in the response and tagged in the Chat scoreboard.
- **Manual selection** is kept: you can still pick a judge by hand as the generator; the Chat view warns, and its answers are judged by another judge of the panel, else by the fallback judge (not scored only if the fallback is the generator too).
- **Fallback**: if excluding the judges leaves nothing to recommend for the use case (every model in the pool is a judge, or with the `strict` strategy only judges pass the thresholds), routing keeps its usual choice, returns `judge_exclusion_fallback: true`, and the Chat view shows a warning.

A different `judge_model` saved in Redis (for example left over by a benchmark run) is reported in the evaluation service logs at startup and in Settings → Judge (`GET /config/judge/defaults`). `scripts/run_full_benchmark.py` now restores the judge config it found when it ends, even on error.

**Pinned inference stack.** The Ollama (0.32.15) and LiteLLM (1.82.1) images are pinned by digest in `infra/docker-compose.yml`. Re-running our May 2026 ground-truth evaluations of phi4-mini and gemma3:4b in October, with the same model files and prompts, changed 7 and 17 of 49 verdicts. The Ollama release was newer, but request parameters had changed too (`max_tokens`, `num_ctx`), so the difference is not necessarily due to Ollama alone ([details](inference_stack.md)). Every judge call therefore records the inference server version next to the model digest:
- ground truth: columns `ollama_version` and `model_digest`;
- benchmark and few-shot result files: an `inference_stack` field per entry, read from `GET /config/inference-stack`.

The scripts stop rather than mix two stacks in one file. Pinned versions, model digests, and the backup and restore of the model files: [docs/inference_stack.md](inference_stack.md).

**Arena disagreement.** An Arena session is flagged for human review by one of three rules, chosen in Settings (`disagreement_method`, `services/arena.py::assess_disagreement`):
- `mad`: the scaled median absolute deviation reaches `mad_threshold`, or at least two judges are far from the others;
- `dissent`: at least `dissent_min_judges` judges on each side of the score threshold;
- `sigma` (default): the variance between judges reaches `variance_threshold`. This rule also applies, whatever the setting, when there are too few judges for a majority: fewer than 4, or fewer than twice `dissent_min_judges` with `dissent`.

A judge is far from the others when its mean distance to their median reaches the square root of `variance_threshold` (about 0.32 by default). The session also says whether the panel is split (`split_panel`: look at the case) or whether one judge alone explains the high variance (`single_outlier`, with its name: look at that judge).

**Generation sampling.** Gateway chat calls read `generation_temperature` (default `0.0`, nullable to leave the parameter unset for models that reject `temperature`) and optional `generation_seed` (default `null`) from the governance config in Redis. The values actually used for a call are returned on chat responses (and as `X-Generation-Temperature` / `X-Generation-Seed` streaming headers, using `default` when `null`), stored per entry in benchmark reference files, and recorded in Langfuse trace metadata only when supplied by the caller (explicit `null` for model default, omitted when unknown).

**LLM call tracing.** The gateway records each `POST /chat` call in Langfuse as one trace with one generation: latency, token counts, input and output (`shared/langfuse.py::record_generation`). It runs in the background, so a Langfuse outage never blocks the chat, and it is off when the Langfuse host or keys are empty.
- The trace id is returned as `trace_id`, or in the `X-Trace-Id` header when streaming. `session_id` groups calls and becomes the Langfuse session.
- The Chat view scores an answer under the same trace id.
- The benchmark keeps the id as `generation_trace_id`, because each judge's evaluation has its own trace. `scripts/extract_langfuse.py` uses it to join scores with latency and tokens.

**Shared schema layer.** All three microservices share `back/shared/src/shared/` for Pydantic schemas and config — single source of truth for data contracts.

**Governance context injection.** The gateway reads the active profile and use case from Redis on every chat call and prepends a system message (`"Task type: X. Governance framework: Y."`) before passing messages to the model. The caller can override this by sending its own `system` message.

**Judge traces filtered.** Evaluation calls to LiteLLM are excluded from the traces view so only user interactions appear.

**Dev/prod parity via compose overrides.** `make dev` mounts source volumes with `--reload`. `make prod` builds images and serves the front as a static container (nginx inside, served through Caddy as reverse proxy). Same base compose file, no drift.

## Backups

`scripts/backup_db.sh` makes a daily `pg_dump` of the govllm and Langfuse schemas, with hashes and row counts.
- **Rotation:** 7 daily and 4 weekly copies.
- **Restore test:** every weekly copy is restore-tested in a throwaway PostgreSQL.
- **Off-PC copy:** encrypted, made only when the operator configures it.

`scripts/backup_restore_test.sh` checks any backup. Restore and scheduling: [docs/backups.md](backups.md).

## Development notes

[Claude Code](https://claude.ai/code) was used extensively as a coding assistant (implementation, tests, refactoring, analysis scripts). The architecture, methodology, regulatory mapping, corpus annotation and all decisions are the author's.
