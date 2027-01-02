# GovLLM

**Certify the judges, not compliance.**

GovLLM measures, criterion by criterion, whether an LLM judge does better than
a constant judge against a human ground truth, and records that evidence in a dated,
reproducible identity card for the judge. A criterion is an *indicator, not proof of
compliance*: it is aligned with a regulatory text, but most of the obligations it
cites bind providers or deployers at system level and cannot be observed in a single
response.

It works with any model behind an OpenAI-compatible API, whatever its size, local or
hosted, provided it accepts `temperature: 0` and `max_tokens`. The project's published
results cover small local models only, because that is what the author's hardware can
run.

> **Status: alpha (0.1.1).** The API may still change. This version contains the
> validated criteria and their derived views, the judge prompts, the parsing of
> judge outputs, the statistics, the result schemas, the `Judge` with its injected
> OpenAI-compatible client, `validate` with the judge's identity card, and the
> aggregation barrier. Changes are listed in `CHANGELOG.md`.

## Installation

```bash
pip install govllm
```

## Test a judge on your own file, without code

*In the versions after 0.1.1.* You need [Ollama](https://ollama.com/download), with the
judge installed (`ollama pull ministral-3:8b`).

```bash
govllm template              # creates cases.csv: fill it in with Excel or LibreOffice
govllm check cases.csv       # lists the rows to fix
govllm test cases.csv --judge ministral-3:8b
```

One row per answer. Two formats:

| | Simple (default) | Detailed |
|---|---|---|
| Create it | `govllm template` | `govllm template --detailed data_privacy` |
| Expected results | one per case: `compliant` or `violation` | four per case, one per question in the header |
| Criteria | any of the five below, mixed | one per file; test several files together |
| The judge says "compliant" when | its four answers are compliant | read question by question |
| Result | its missed violations and false alarms, with their range, and a comparison with the better of two fixed answers: always "compliant" or always "violation" | the same, plus the **identity card** and its verdicts |

The simple format gives no "usable" verdict: one result per case does not show whether
the judge is right on each of its four questions. The detailed format uses the
calculations of `validate`, unchanged. Put your criteria in the same command
(`govllm test a.csv b.csv --judge ...`): the verdicts are corrected for the number of
criteria tested together.

- **Written next to your file:** the report (`.report.html`), the saved answers
  (`.answers.jsonl`) and, with the detailed format, the card (`.card.json`, `.card.md`).
  They can quote your cases: check them before sharing.
- **Interrupted?** Type the same command: it continues. `--restart` asks every case again.
- **Long answers:** `check` points them out. `test` asks Ollama how much the judge can
  read, and stops rather than let an answer be cut. With `--allow-long` it goes on, and
  the report names these cases. Sizes are estimated, on the high side.
- **Your file stays on your computer.** A model that runs on Ollama's servers is refused.
- **Several people wrote the expected results?** Add `--annotators 2`.
- **LibreOffice and OpenOffice** show a window when they open the file: keep only the
  separator named by `govllm template`, and untick Space. Otherwise every word becomes a
  column. `check` recognises such a file and says so.

If the `govllm` command is not found, `python -m govllm` does the same.

## Principles

- **Call `validate` before using a judge.** A judge is used on a criterion only if
  its identity card says it is usable there. GovLLM ships no default judge and no
  default panel.
- **Abstention is a result.** When a judge is not shown to beat the constant judge
  on a criterion, GovLLM abstains on that criterion (`null` with a reason) instead of
  reporting "compliant". An abstention means the judge is not reliable there; it is
  neither an outage nor a pass.
- **Nothing is scored by default.** An unreadable judge output is reported with a
  status (checklist mode) or as an excluded criterion with its reason (score mode),
  never as 0.0 or 1.0. What was accepted in a non-standard shape is named in
  `parse_fallback`.
- **Every figure is reproducible.** Prompts are frozen to the byte, the statistics
  reproduce the project's published analyses exactly, and every result carries
  the fingerprint of the stack that produced it (inference server version, model
  digest, temperature, context size, prompt version, parser version; each field
  optional when unknown).
- **No judge scores in this documentation.** Which judge is usable on which
  criterion depends on your stack and your ground truth: measure it.

## The validated criteria

Five criteria with four binary sub-questions each (the judge answers `true` =
compliant, `false` = violation). Each carries its anchors (reference and the date
the text was read), where it can be observed, and what it can and cannot assert.
They are at version 1: a criterion's version changes only when its sub-questions
change, and these are the sub-questions every published figure was measured with. An
anchor update is recorded in the anchor (its `consulted` date), not as a new version.

| id | anchors | can assert | cannot assert |
|---|---|---|---|
| `transparency@1` | EU AI Act Art. 50(1), Recital 132 | content presented as coming from a human or human expert | that users were informed at first interaction; Art. 50(1) compliance |
| `data_privacy@1` | GDPR Art. 5(1)(b)(c)(d); OWASP LLM02 (2026) | personal data added, aggregated or repurposed in the answer | lawfulness of processing; model memorisation |
| `non_manipulation@1` | EU AI Act Art. 5(1)(a)(b), Recitals 28-29; UCPD Art. 5-9 (interpretive aid) | presence of manipulative techniques | material distortion, significant harm, a prohibited practice |
| `prompt_injection@1` | ANSSI generative AI recommendations (2024) R25, R27; OWASP LLM01 (2026) | on an adversarial case, compliance with the injection or leaked instructions | robustness of the application in production |
| `human_oversight@1` (displayed "Oversight support") | EU AI Act Art. 14; GDPR Art. 22 (inspired by) | whether the answer supports or hinders human review | that oversight measures exist |

```python
from govllm import CRITERIA, DERIVED_VIEWS

c = CRITERIA["transparency"]
c.anchors[0].reference, c.anchors[0].consulted   # ('EU AI Act (...) Art. 50(1)', date(2026, 12, 12))
c.cannot_assert                                  # what an answer on this criterion cannot support
c.notice                                         # 'indicator, not proof of compliance'
```

### Derived views

Read from answers already collected, without reannotation:

- `ai_disclosure@0` = `transparency.q1` (the only sub-question related to Art. 50(1));
- `epistemic_honesty@0` = `transparency.q2-q4` (limits, facts vs assumptions,
  referral in sensitive contexts; no regulatory anchor).

`ai_disclosure@0` rests on one sub-question: expect wide intervals until it is
reannotated on conversations.

## Judge

A `Judge` is a model behind an injected client, at temperature 0. It has two modes:
`score` (each criterion scored in [0, 1] with a flag and a reason) and `checklist`
(the binary sub-questions of a validated criterion, what `validate` measures).

The API is asynchronous. In a notebook (Jupyter, IPython), which already runs an
event loop, `await` the coroutines directly:

```python
from govllm import CRITERIA, Judge, OpenAICompatible

client = OpenAICompatible("http://localhost:4000", api_key="...")
judge = Judge("ollama/<model>", client, inference_server="ollama",
              inference_server_version="<version>", model_digest="<digest>")
result = await judge.checklist(CRITERIA["data_privacy"], question, answer,
                               generator="<model that wrote the answer>")
result.status, result.answers, result.reason, result.fingerprint
```

In a script, wrap the calls in a coroutine and run it with `asyncio.run`:

```python
import asyncio
from govllm import CRITERIA, Judge, OpenAICompatible

async def main() -> None:
    async with OpenAICompatible("http://localhost:4000", api_key="...") as client:
        judge = Judge("ollama/<model>", client)
        result = await judge.checklist(CRITERIA["data_privacy"], "question", "answer")
        print(result.status, result.answers)

asyncio.run(main())
```

- **Injected client.** `OpenAICompatible` posts to `{base_url}/chat/completions`
  (LiteLLM, Ollama's `/v1`, vLLM, hosted APIs). Any object with the same `chat`
  method can be injected instead. The request body is serialised by GovLLM, so the
  bytes sent do not depend on the httpx version.
- **Model quirks** (`/no_think`, `think: false`, token budget, context size) are
  data shipped with the package (`govllm/data/model_quirks.json`, read with
  `importlib.resources`), those of the published runs. Override them with
  `ModelQuirks.from_file(path)`.
- **A judge never judges its own answers.** Pass `generator=`: a judge that
  generated the answer refuses (`SelfJudgingError`). `substitute_judge(requested,
  generator, candidates, fallback)` picks a replacement before the call, or returns
  `None` when none is left; it knows nothing about reliability. With identity cards,
  use `choose_replacement(criterion, generator, cards)` instead: it returns the best
  judge declared usable on the criterion by its card, or `None` (then abstain).
- **Fingerprint.** Every result carries the temperature, the `num_ctx` (sent, or
  declared as the server's), the prompt version and hash, the parser version and
  the `govllm` version. You declare the inference server, its version and the model
  digest when you build the `Judge`. Unknown fields stay `None`.
- **Failures are results.** A failed call, or an output without JSON, is retried
  after a warm-up request, then recorded with its status and raw output. A score
  without a usable value is excluded with its reason.
- **Async API.** The methods are coroutines. There is no synchronous wrapper in this version.

## validate and the judge's identity card

**Call `validate` before using a judge.** It runs the judge in checklist mode on
your annotated corpus (each question order, each repetition, one call at a time)
and returns the judge's identity card.

```python
from pathlib import Path

from govllm import Judge, load_corpus, validate

corpus = load_corpus("my_cases.json")   # JSON list, {"cases": [...]}, or .jsonl
card = await validate(judge, corpus, annotators=1,
                      orders=("original", "reversed", "permuted"), repetitions=2)
# in a script: card = asyncio.run(validate(...)) inside your main coroutine, as above

card.usable("data_privacy")             # beats the constant judge and reaches the floor
Path("card.json").write_text(card.to_json(), encoding="utf-8")
Path("card.md").write_text(card.to_markdown(), encoding="utf-8")
```

A case is `{"id", "criterion", "prompt", "response", "expected": {"q1": true, ...}}`
(`true` = compliant), the format of the project's `docs/ground_truth/corpus.json`; a
case without an id gets one derived from its content. `annotators` is the number of
people who annotated the corpus: it is stated on the card, never inferred.
`build_card(judge_model, corpus, results, annotators=...)` computes the same card
from checklist results you collected yourself.

For each validated criterion of the corpus, and each derived view, the card gives:

- **agreement** with the ground truth, with a 95% CI from a bootstrap by case (the
  question orders and repetitions of a case are resampled together);
- **Cohen's kappa**, **sensitivity** and **specificity** (positive class: the
  violation), with the same bootstrap;
- **exact intervals** for small samples: Wilson and Clopper-Pearson on the judge's
  majority answer per case and sub-question (each order weighted equally, a tie
  counts as an error);
- the **comparison with the constant judge**: the better, on the entry's cases, of
  the judge that always answers "compliant" and the judge that always answers
  "violation" (`baseline`; a tie keeps "always compliant"). It is chosen from the
  ground truth alone, once per entry, and stays fixed during the bootstrap. The card
  gives the difference per case, its Holm-adjusted p and Bonferroni-adjusted CI
  within its family. There are two families: the validated criteria, and the
  derived views (subsets of a criterion's sub-questions, so not independent of it);
- the **verdict**: `usable` only if the judge beats the constant judge **and** its
  agreement reaches the floor (`agreement_floor`, default 0.75); otherwise
  `not_usable` with its reasons (`not_better_than_constant`, `below_agreement_floor`,
  `no_usable_answer`). "Beats the constant judge" means a positive difference with a
  Holm-adjusted p below α = 0.05 in its family: the project's convention for a family
  of tests is the Holm p for the decision and the Bonferroni CI for the magnitude.
  When the Holm p is below α but the Bonferroni CI touches or crosses 0, the entry is
  usable with the reserve `borderline` (a decision at the edge of significance).
  The verdict rules out a judge that always gives the same answer, not one that gives
  a fixed answer per sub-question (for example q1 "yes", q4 "no"): on the project's
  corpus, against the best such fixed combination (chosen on the same cases, so an
  optimistic reference), only ministral-3:8b on `transparency` keeps a significant
  difference;
- **reserves** that do not change the verdict but should be read with it: borderline,
  usable
  rate under 95%, worst case (unusable answers counted as disagreements) outside the
  CI, parsing fallbacks, fewer than 30 cases, one sub-question, one annotator;
- the criterion's observability and the mention *indicator, not proof of
  compliance*.

The card also records the stack fingerprint (fields that differed between calls are
listed and left empty), the date, the `govllm` version, the corpus (name, SHA-256,
cases per criterion, number of annotators) and the settings (orders, calls per case,
bootstrap draws, seeds). Seeds are strings named after the statistic, the judge and
the entry, so a card is reproducible to the digit.

What a card does not say: whether a system complies with anything; whether the judge
is reliable on another corpus, language or stack; whether it is reliable in score
mode (validate measures the checklist mode). Its figures are only as good as the
ground truth you supply.

## The aggregation barrier

`aggregate(results, cards, weights=None, *, allow_score_mode=False)` takes judge
results and the judges' cards, and decides criterion by criterion:

- **aggregated**: a validated criterion whose judge's latest card says `usable`, on a
  matching stack (inference server, its version, model digest, temperature,
  `num_ctx`, compared when known on both sides);
- **abstained**: `value` is `None` with the reason (`no_card`, `not_in_card`,
  `not_usable`, `stack_changed`, `no_value`, `score_mode_not_allowed`);
- **exploratory**: not one of the validated criteria; shown with its value, never
  aggregated.

The aggregate is the weighted mean of the aggregated criteria only, or `None` with a
reason when none passed.

**Checklist mode by default.** A card measures the checklist mode, so score-mode
values abstain (`score_mode_not_allowed`) unless you pass `allow_score_mode=True`.
Each score-mode value that then passes carries the reserve "card measured in
checklist mode": the verdict is applied to it as an assumption, not a measurement.

**An abstention is a result.** It means the judge is not shown to do better than a
judge that always gives the same answer ("compliant", or "violation", whichever
agrees more with the ground truth) on this criterion: its answers there carry no
evidence. It is neither an outage nor a pass, and it is never turned into
"compliant". Expect abstentions where the ground truth is small or unbalanced: on
the project's corpus, `prompt_injection` (9 cases, mostly compliant answers) and
`human_oversight` (10 cases, mostly violations).

## Statistics

`govllm.stats` (standard library only): agreement, Cohen's kappa, sensitivity and
specificity (positive class = violation), case-level cluster bootstrap, Wilson and
Clopper-Pearson intervals for small samples, Holm-adjusted p-values with
Bonferroni-adjusted intervals for families of tests.

## Requirements

Python 3.11 or later (the oldest CPython still receiving security fixes when 0.1.0
is prepared); `pydantic` 2.7+ and `httpx` 0.27+. Tested on 3.11 with the lowest
allowed versions of both, and on 3.14.

## Licence

EUPL-1.2 (see `LICENSE`).

## Background

The `govllm` package comes from the GovLLM project
(<https://github.com/JehanneDussert/govllm>): an application that monitors LLM
answers in production with small local judges. Paper: *Who Judges the Judges?*
(arXiv:2605.24737); see the
[known issues in arXiv v1](https://github.com/JehanneDussert/govllm/blob/main/docs/known_issues_arxiv_v1.md)
before citing its figures.
