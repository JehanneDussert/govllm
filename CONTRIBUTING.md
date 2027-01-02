# Contributing to govllm

Thanks for considering a contribution. This is a solo research project that grew into something usable beyond its original scope — contributions are welcome, but a few conventions keep the codebase (and the accompanying paper's reproducibility) intact.

---

## Become an annotator

The ground truth corpus has only one annotator. You can help make it stronger, and you do not need to code.

- **Who:** lawyers, data protection officers, and people who work on compliance or AI.
- **The task:** read short exchanges with an AI and answer yes/no questions, on your own and without seeing the other annotators' answers.
- **The pilot:** 20 short cases, in French and English, with a guide in French. It takes 2 to 3 hours.
- **To volunteer:** [open an issue titled "Annotator"](https://github.com/JehanneDussert/govllm/issues/new?title=Annotator), without any personal data (issues are public), or write to me through [my website](https://www.jehannedussert.com).

**The cases are not public before the annotation.** Please do not publish them or discuss them in an issue.

---

## Setup

**Prerequisites:** Docker, Docker Compose, [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com) models pulled locally.

```bash
git clone https://github.com/JehanneDussert/govllm
cd govllm

cp infra/.env.example infra/.env
# fill in Langfuse keys

make dev            # hot reload — back/evaluation, back/shared, back/llm-gateway,
                     # back/observability are bind-mounted, code changes apply immediately
make pull-models     # pulls the 4 default generators (phi4-mini, mistral:7b, gemma3:4b, qwen3:1.7b) + the default judge (ministral-3:8b)
```

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| Gateway | http://localhost:8001/docs |
| Observability | http://localhost:8002/docs |
| Evaluation | http://localhost:8003/docs |

`make down` stops the stack, `make logs` / `make ps` for status, `make reset` for a clean rebuild.

**Note on hot reload:** with `make dev`, editing any `.py` file under `back/evaluation/` or `back/shared/` triggers uvicorn's `--reload`, which gracefully restarts the service — including waiting for any in-flight request to complete first. If a long-running job (e.g. a ground truth run hitting Ollama) is active against that service when you save a file, the whole service will stall until that request finishes. Avoid editing backend Python files while a ground truth run or benchmark is in progress; frontend and documentation changes are unaffected.

**Note for Windows hosts — `SSLKEYLOGFILE`:** the services run in Linux containers, so a local `back/.venv` is only needed for editors and host-side scripts. If the `SSLKEYLOGFILE` environment variable is set (some network-monitoring / TLS-inspection tools set it, often to a device or named pipe; for example, the HTTPS inspection of **Norton 360**, and of the **Avast / AVG** suites that share its engine, injects a hook DLL into some processes and sets it to `\\.\nllMonFltProxy\…` or `\\.\aswMonFltProxy\…`, so it may only appear in shells started from certain apps, such as an IDE extension, and not in your own terminal), Python builds that lack OpenSSL's `applink` shim crash on the first TLS context with `OPENSSL_Uplink … no OPENSSL_Applink`. That includes the "standalone" CPython that `uv` downloads by default. In practice it shows up as any HTTPS-capable client (`httpx`, `urllib`) failing in the host venv. Fix: build the venv on a python.org or Microsoft Store Python 3.12, which ships `applink`, then sync from the lock:
```bash
uv venv --python <path-to-python.org-or-Store-python3.12> back/.venv
cd back && uv sync --frozen --all-packages
```
Alternatively, unset `SSLKEYLOGFILE` for your shell. Running containers are not affected; building the images can be (next section).


### Building images behind a TLS-inspecting antivirus

Some antivirus suites (Norton 360, and Avast / AVG, which share its engine) and corporate proxies inspect HTTPS by re-signing it with their own root certificate. Your host trusts that root; a Linux container does not. Symptom: building a backend image fails at `uv sync` with `Failed to download …` / `client error (Connect)`, and in any container `urllib` reports `CERTIFICATE_VERIFY_FAILED … unable to get local issuer certificate`.

The three backend Dockerfiles accept an optional build argument, `EXTRA_CA_CERT`: the PEM text of one extra root certificate. It is empty by default. When it is set, the certificate is trusted only by the `uv sync` step that downloads the dependencies. It is never added to the image's trust store at runtime. The value is visible in the image history (`docker history`), so pass the **public** root certificate only, never a private key.

1. Export the root certificate (PowerShell; the subject depends on the product, here Norton):
   ```powershell
   $c = Get-ChildItem Cert:\LocalMachine\Root | Where-Object Subject -match 'Norton Web/Mail Shield Root'
   "-----BEGIN CERTIFICATE-----`n$([Convert]::ToBase64String($c.RawData, 'InsertLineBreaks'))`n-----END CERTIFICATE-----" | Out-File -Encoding ascii extra-ca.pem
   ```
   Keep `extra-ca.pem` outside the repository.
2. Build with it (Git Bash), then start the stack as usual:
   ```bash
   docker compose --env-file infra/.env -f infra/docker-compose.yml build --build-arg EXTRA_CA_CERT="$(tr -d '\r' < extra-ca.pem)" evaluation llm-gateway observability
   make dev
   ```
   A single image: `docker build --build-arg EXTRA_CA_CERT="$(tr -d '\r' < extra-ca.pem)" -f back/evaluation/Dockerfile back`.

Without the argument, the images build exactly as before; CI builds them that way (job `images`). The frontend image is not covered.

---

## Monorepo structure

Three independent FastAPI microservices sharing one Pydantic/config layer, managed as a [uv workspace](https://docs.astral.sh/uv/concepts/workspaces/) (`back/pyproject.toml` lists the members):

```
back/
├── shared/          # Pydantic schemas + config — single source of truth for data contracts
├── llm-gateway/      # :8001 — chat, streaming, governance system-prompt injection
├── observability/    # :8002 — metrics, traces (read-only)
└── evaluation/        # :8003 — judge, benchmark, matrix, arena, lifecycle, ground truth
```

`back/shared/src/shared/` is imported by all three services as a workspace package (`shared = { workspace = true }` in each service's `pyproject.toml`). Any logic shared across microservices belongs there — never duplicated.

Frontend is a single Vue 3 + TypeScript app under `front/`, calling all three services directly (`front/src/api/client.ts`).

---

## Development conventions

These are enforced in code review. CI (`.github/workflows/ci.yml`, on every pull request and every push to `main`) runs ruff, the unit, golden and integration tests of the evaluation service, the library tests against its installed wheel and the backend image builds; it does not check these conventions:

- **One concern per change, diff before writing.** Don't bundle unrelated fixes into one PR.
- **`shared/` is the source of truth** for anything used by more than one microservice — never duplicate a schema or config helper across services.
- **No `print()` in backend code** — use the standard `logging` module. (Standalone scripts under `back/evaluation/scripts/` and top-level `scripts/` are the exception — they're operational tools, not library code, and use `print()` freely.)
- **Strict Pydantic schemas** — avoid free-form `dict` payloads where a typed schema is possible.
- **`make lint` / `make format`** before submitting — runs `ruff` on `back/` and `eslint`/prettier-equivalent on `front/`.
- **Keep the docs in sync** with any new endpoint, view, or feature added in the same change: `back/README.md`, `front/README.md`, `docs/design.md` (platform, architecture, design decisions), `docs/governance_profiles.md` (profiles and criteria) and `docs/results.md` (figures). The root `README.md` stays short: change it only if what it says is no longer true, and put the detail in `docs/`.

---

## Running the evaluation service tests

Unit and golden tests need no service and no environment variable (`back/evaluation/tests/conftest.py` sets placeholders for the settings). From a checkout, with the workspace installed (`cd back && uv sync --package evaluation`):

```bash
cd back/evaluation && ../.venv/bin/python -m pytest tests -q --ignore=tests/integration
```

CI runs the same command on every pull request (`.github/workflows/ci.yml`), plus a ruff check. Inside the evaluation container (`docker exec -w /app evaluation python -m pytest tests -q`), the golden tests that need `docs/` or `scripts/` are skipped.

The golden tests (`back/evaluation/tests/golden/`) freeze what the judges are sent and how their answers are read: the exact request bodies of the three judge call paths, the parsing of stored judge outputs (including the deviant formats of lfm2.5), and the reference analyses of `docs/ground_truth/analysis/`. A failing golden test means a behaviour change. If the change is intended, regenerate the fixture with `tests/golden/make_fixtures.py` in its own commit and say why.

The integration tests in `back/evaluation/tests/integration/` use a real PostgreSQL and a real Redis with a simulated judge (no LLM call). **They never run against the deployment's database**, only against dedicated throwaway instances, and are skipped anywhere else. Run everything with:

```bash
sh back/evaluation/tests/integration/run.sh
```

See [back/evaluation/tests/integration/README.md](back/evaluation/tests/integration/README.md) for what it starts, the guards, and how to prove that the real database received no write.

## Running the ground truth tests

The ground truth corpus (49 annotated cases across 5 regulatory criteria) is the closest thing this project has to a validity test suite — it measures whether judge models actually detect the violations they're supposed to, not just whether they're internally consistent.

```bash
make gt-seed          # (re)creates the corpus tables and seeds all 49 cases from docs/ground_truth/corpus.json
                      # regenerates case ids; refuses if results exist or if the corpus text is badly
                      # encoded. To delete the results: make gt-seed ARGS="--erase-results"
make gt-run           # runs the corpus against the configured judges, original question order
make gt-log           # tails the run log
make gt-status         # lists active runs
make gt-summary        # prints the aggregate summary block from the last run
```

See [docs/ground_truth/README.md](docs/ground_truth/README.md) for the full corpus format, the checklist sub-question methodology, and reproducibility details for the three question orderings (original / reversed / permuted) used in the paper.

**Ollama is single-threaded** — a full run against all 49 cases takes on the order of tens of minutes per judge model. Don't run `gt-run` and expect an instant result; check `make gt-status` before starting a second one.

---

## Adding a new judge model

Two separate steps — skipping the first is a documented silent-failure trap:

1. **Register the model with LiteLLM.** `ollama pull` alone is not enough — LiteLLM only knows about models explicitly listed in `infra/litellm_config.yaml` (`model_name` + `litellm_params.model: ollama/<tag>`, `api_base: http://ollama:11434`). Without this entry, calls through the judge pipeline fail even though `ollama run <model>` works fine directly. Restart the `litellm` container after editing.
2. **Check whether the model needs a call-quirk override.** Some models — particularly "thinking" models with a hidden or unmanaged chain-of-thought — exhaust the default token budget (2048 for production judging, 400-500 for ground truth/few-shot) before ever reaching their JSON answer, producing an empty or truncated response that looks like a parsing bug but isn't. Symptom: `raw` in the logs is either empty or an unclosed `<think>...` block on every attempt, all retries, every case — not a transient failure.

   All model-specific call quirks (extended token budgets, thinking-mode toggles, extended context windows) live in **one file**, shipped with the govllm library: `back/govllm-core/src/govllm/data/model_quirks.json`. It's read by `govllm.ModelQuirks` (used by every judge call of the service through `services/judge.py`: score mode, checklist mode, warm-up) and by `scripts/run_fewshot_groundtruth.py` (few-shot calibration, its own LiteLLM request), so a model added to `extended_token_models` there gets the same treatment everywhere automatically. Don't hardcode a model-specific `max_tokens`/`num_ctx` value inline — add it to `model_quirks.json` instead. Checklist mode deliberately applies only `no_think_models` and `extended_token_models`: see `_checklist_mode` in the file (#57).

   To diagnose: test the model directly against LiteLLM (bypassing the app) with a realistic-length prompt and a generous `max_tokens` (4000+). If `finish_reason: "stop"` and valid JSON come back where the default budget failed, add the model to `extended_token_models` in `model_quirks.json` — don't guess at a fix without reproducing the failure first.

Once its test-retest runs are published, add its release date to `docs/benchmark/models.json` and rebuild the leaderboard page: see the top of `scripts/build_leaderboard.py`.

## Proposing a new governance profile or criterion

1. Pick the regulatory anchor(s) the criterion maps to (AI Act article, GDPR article, ANSSI guideline, NIS2 article, etc.) — every criterion in this project traces back to a specific text, not a vague principle.
2. Write it as a `JudgeCriterion` in `back/evaluation/services/judge_config.py` (`ALL_CRITERIA` list) — `id`, `label`, `description`, `weight`, `tags`. Follow the existing entries for tone and format.
3. If it belongs to a new governance profile, add a `GovernanceProfile` to `BUILT_IN_PROFILES` in the same file, with a `criteria_config` mapping each included criterion to its weight.
4. If the criterion should be validated against ground truth (recommended for anything non-trivial), write 3-4 binary sub-questions in the same style as the existing criteria — see [docs/ground_truth/criteria.md](docs/ground_truth/criteria.md) for the exact format (each sub-question states whether a "yes" means compliant or violation), and add annotated cases to `docs/ground_truth/corpus.json`.
5. New criteria should default to `enabled=False` in `ALL_CRITERIA` — they only activate through a profile that explicitly turns them on.

---

## Releasing the govllm library

The library (`back/govllm-core`) is published by `.github/workflows/publish.yml`, with PyPI trusted publishing (no token stored anywhere). Only a tag `govllm-v<version>` starts it; the application's tags (`v1.0.0`, ...) do not.

1. Set the version in `back/govllm-core/src/govllm/_version.py` (the only place it is defined) and add its entry to `back/govllm-core/CHANGELOG.md`, in a pull request to `main` (`main` is protected: pull request required, squash merge only).
2. Once it is merged, tag the squashed commit on `main`: `git tag -a govllm-v0.1.0rc1 -m "govllm 0.1.0rc1" <commit>` then `git push origin govllm-v0.1.0rc1`. A pre-release (`a`, `b`, `rc`) goes to TestPyPI (environment `testpypi`), a final release to PyPI (environment `pypi`). `.dev` and `.post` versions are refused.
3. The workflow fails before any upload if the tag and the version differ, if the tagged commit is not on `main`, or if the tests fail against the built wheel (Python 3.11 with the lowest allowed pydantic and httpx, and 3.14).
4. The upload waits for a maintainer's approval of the deployment (required reviewer on both environments). It sends the wheel and the sdist that were tested, with their attestations.

**Tags cannot be moved or deleted** (`v*` and `govllm-v*` are protected), and an index never accepts the same version twice. A run that failed on a transient error (network, index outage) can be re-run from the Actions tab on the same tag. A wrong tag, or a failure that needs a change to the code or the version, is not corrected: fix the cause in a new pull request, move to the next number (`0.1.0rc1` → `0.1.0rc2`) and tag again.

**No GitHub release for the library.** Do not create one for a `govllm-v*` tag: the repository's Zenodo integration archives GitHub releases and would mint a DOI.

---

## Publishing the platform images

The four images of the platform (`govllm-evaluation`, `govllm-llm-gateway`, `govllm-observability`, `govllm-front`) are published to GitHub Container Registry by `.github/workflows/images.yml`, for PCs (amd64) and recent Macs (arm64). A pull request that touches them builds and tests them, and rehearses the publication in a throwaway registry. Only a tag `v<version>` publishes.

**Once, before the first tag:** in the repository settings, create the environment `ghcr` with a required reviewer, limited to tags `v*`, without administrator bypass. The workflow refuses to publish without a required reviewer.

1. Tag a commit of `main`: `git tag -a v1.1.0 -m "GovLLM platform 1.1.0" <commit>`, then `git push origin v1.1.0`. For a trial, use `v1.1.0-rc1`.
2. Approve the deployment when the builds and tests have passed.
3. **First publication only:** GitHub creates the packages as private. Make each of the four public in its settings, or nobody else can download it.

- **No `latest` tag.** An installation names the exact version it was made for, and a published version is never replaced: to correct one, use the next number.
- **No GitHub release.** The repository's Zenodo integration archives releases and would mint a DOI. A tag alone does not create a release, and GitHub offers its zip file at `https://github.com/JehanneDussert/govllm/archive/refs/tags/v<version>.zip`.

---

## Research context

This project is accompanied by a preprint: **"Who Judges the Judges? Governance from Metrics: A Runtime Framework for Continuous LLM Compliance Monitoring"** — [arXiv:2605.24737](https://arxiv.org/abs/2605.24737). The ground truth corpus and the empirical findings (position bias, panel specialization, family bias) referenced throughout the codebase's comments come from that paper. If you're proposing a change to the evaluation methodology itself (scoring logic, checklist format, panel dispatch), it's worth reading the paper first — some design choices that look arbitrary in the code are direct consequences of findings documented there.

---

## License

EUPL-1.2 — see [LICENSE](LICENSE).
