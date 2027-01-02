# Changelog

All notable changes to the `govllm` package are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[PEP 440](https://peps.python.org/pep-0440/). Release candidates (`rcN`) go to
TestPyPI, final releases to PyPI. A tag `govllm-v<version>` marks each release.

## [Unreleased]

### Added

- **The `govllm` command** (#158), to test a judge on your own file without writing code:
  `govllm template` (simple, or `--detailed CRITERION`), `govllm check` and `govllm test`.
  It reads CSV files saved by Excel or LibreOffice, whatever their separator, runs the
  judge through Ollama, resumes after an interruption and writes an HTML report. The
  identity card is given with the detailed format only. `validate`, `build_card`, the
  prompts and the verdict rules are unchanged.

## [0.1.1] - 2026-12-27

Documentation only: the package behaves exactly as 0.1.0. Same API, prompts, request
bodies, parsing, statistics and verdict rules.

### Documentation

- The package description, the README and the package docstring no longer suggest that
  GovLLM only evaluates small or local models. It works with any model behind an
  OpenAI-compatible API, whatever its size, local or hosted, provided it accepts
  `temperature: 0` and `max_tokens`. The project's published results cover small local
  models only, because of the author's hardware.
- The README links directly to the known issues in arXiv v1, which moved out of the
  project README.

### Tests (in the sdist, not in the wheel)

- New golden test: the published identity cards of three candidate judges are rebuilt
  from their published answers (`test_golden_candidates.py`).
- The golden test of the statistics follows the project's reference analysis, whose
  "better than constant" flag now uses the rule the library already applied: the
  Holm-adjusted p decides, and a Bonferroni CI that touches or crosses 0 adds the
  `borderline` reserve.

## [0.1.0] - 2026-12-23

First release of GovLLM as a Python package. Alpha: the API may still change.
Same content as 0.1.0rc1, published to TestPyPI on 2026-12-22.

### Added

- **Validated criteria**: `transparency@1`, `data_privacy@1`, `non_manipulation@1`,
  `prompt_injection@1` and `human_oversight@1`, four binary sub-questions each, with
  their regulatory anchors (reference and the date the text was read), where they can
  be observed, what they can and cannot assert, and the notice *indicator, not proof
  of compliance* (`CRITERIA`, `get_criterion`).
- **Derived views**, read from answers already collected: `ai_disclosure@0`
  (`transparency.q1`) and `epistemic_honesty@0` (`transparency.q2-q4`)
  (`DERIVED_VIEWS`).
- **Judge prompts**: score mode (`score@1`) and checklist mode (`checklist@1`), with
  three question orders (original, reversed, permuted).
- **Parsing of judge outputs** (`parse@1`): a status for every checklist call (`ok`,
  `call_error`, `json_error`, `empty`, `parse_error`), the non-standard shapes that
  were accepted named in `parse_fallback`, and unusable scores excluded with their
  reason, never turned into 0.0 or 1.0.
- **`Judge`**: score and checklist modes at temperature 0, on an injected
  OpenAI-compatible client (`OpenAICompatible`, or any object with the same `chat`
  method), model quirks shipped as package data (`ModelQuirks`), and a stack
  fingerprint in every result (`StackFingerprint`).
- **A judge never judges its own answers**: `SelfJudgingError`, `same_model`,
  `substitute_judge`, and `choose_replacement`, which only picks a judge that its
  identity card declares usable on the criterion.
- **`validate` and the judge's identity card** (`JudgeCard`, `judge-card@2`, JSON and
  Markdown): agreement, Cohen's kappa, sensitivity and specificity with case-level
  bootstrap intervals, Wilson and Clopper-Pearson intervals, the comparison with the
  constant judge (Holm-adjusted p and Bonferroni-adjusted CI, two families: the
  validated criteria and the derived views), a verdict (`usable` or `not_usable`,
  agreement floor 0.75 by default, `borderline` reserve) and its reserves.
  `build_card` computes the same card from results collected elsewhere;
  `load_corpus` reads an annotated corpus.
- **Aggregation barrier** (`aggregate`, `usable_judges`): a criterion is aggregated
  only if its judge's latest card says `usable` on a matching stack; otherwise the
  result abstains (`None` with a reason), and criteria that are not validated are
  shown as exploratory and never aggregated. Score-mode values pass only with
  `allow_score_mode=True`, with a reserve.
- **`govllm.stats`**, standard library only: agreement, kappa, sensitivity,
  specificity, cluster bootstrap, Wilson and Clopper-Pearson intervals, Holm and
  Bonferroni adjustments.
- Type hints for the whole public API (`py.typed`, checked with `mypy --strict`).

### Changed (before the first tag)

- **The constant judge is the better of two.** `validate` compared a judge only with
  the judge that always answers "compliant". On a corpus where most expected answers
  are violations, a judge that always answers "violation" was then declared usable
  (for example, 80% violations: agreement 0.80, kappa 0). Each entry is now compared
  with the better, on its cases, of "always compliant" and "always violation",
  chosen from the ground truth alone and fixed during the bootstrap; a tie keeps
  "always compliant". `ConstantComparison` gains `baseline`,
  `always_compliant_agreement` and `always_violation_agreement`; the card format is
  `judge-card@2`. On the project's corpus, "always violation" is the better constant
  judge on `transparency`, `human_oversight` and `epistemic_honesty@0`, and some
  verdicts there become `not_usable`. Where "always compliant" is the better one,
  differences and intervals are unchanged; Holm-adjusted p can still move, since they
  are adjusted within the family. The project's published analyses
  (`docs/ground_truth/analysis/test_retest.json`) compare with "always compliant" and
  are unchanged.

### Reproducibility

What this release guarantees, each point checked by a golden test in the
repository (`back/govllm-core/tests/test_golden_*.py`, run in CI against the
installed wheel):

- **Prompts**: the checklist and score prompts are rebuilt byte for byte from the
  request bodies of the project's published runs.
- **Requests**: a `Judge` sends the same request bodies, byte for byte, as the
  published runs (path, method, per-request timeout, authorization, body). The body
  is serialised by GovLLM, so it does not depend on the `httpx` version.
- **Parsing**: stored judge outputs of the published runs are parsed into the
  answers, status, `parse_fallback` and reason that were stored at run time.
- **Statistics**: `govllm.stats` reproduces the project's reference analysis
  (`docs/ground_truth/analysis/test_retest.json`, sections `validity` and
  `chance_corrected`) exactly, with the same seeds and 10 000 bootstrap draws.
- **Identity card**: built from the stored test-retest answers, its per-criterion
  agreement equals the published figures to six decimals. Seeds are strings named
  after the statistic, the judge and the entry, so a card is reproducible to the
  digit from the same inputs.
- **Fingerprint**: every result records the temperature, `num_ctx`, prompt version
  and hash, parser version and `govllm` version, plus the inference server, its
  version and the model digest when you declare them. Unknown fields stay `None`;
  the fields exist from this release so that filling them later does not change the
  result schema.

What it does not guarantee:

- **Judge outputs.** A judge at temperature 0 is not deterministic across inference
  servers, versions, model digests or hardware, and may not be on the same stack.
  On Ollama 0.32.15, prompt caching cannot be disabled and a prompt sent again right
  away can get a different answer; the project restarts Ollama before each run.
  Compare results only when their fingerprints match.
- **Your corpus.** A card is only as good as the ground truth it is computed on.
  Validity measured on one corpus, language or stack does not transfer to another:
  run `validate` on yours.
- **Outside a repository checkout**, for example from the sdist, the golden tests
  are skipped (they read fixtures and the corpus from the repository); the unit
  tests still run.

### Known limitations

- Asynchronous API only; no synchronous wrapper.
- No default judge and no default panel: call `validate` before using a judge.
- `validate` measures the checklist mode only. Applying a card to score-mode values
  is an assumption, which is why it needs `allow_score_mode=True`.
- Expect abstentions where the ground truth is small or unbalanced: on the
  project's corpus, `prompt_injection` (9 cases, mostly compliant answers) and
  `human_oversight` (10 cases, mostly violations).
- The verdict rules out a judge that always gives the same answer, not one that
  gives a fixed answer per sub-question (for example q1 "yes", q4 "no"). On the
  project's corpus, against the best such fixed combination (chosen on the same
  cases, so an optimistic reference), only ministral-3:8b on `transparency` keeps a
  significant difference.

### Requirements

Python 3.11 or later, `pydantic` 2.7+ and `httpx` 0.27+. Tested on Python 3.11 with
the lowest allowed versions of both, and on Python 3.14.

### Licence

EUPL-1.2.

[0.1.1]: https://github.com/JehanneDussert/govllm/tree/govllm-v0.1.1/back/govllm-core
[0.1.0]: https://github.com/JehanneDussert/govllm/tree/govllm-v0.1.0/back/govllm-core
