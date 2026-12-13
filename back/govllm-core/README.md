# govllm

**Certify the judges, not compliance.**

govllm measures, criterion by criterion, whether a local LLM judge does better than
a constant judge against a human ground truth, and records that evidence in a dated,
reproducible identity card for the judge. A criterion is an *indicator, not proof of
compliance*: it is aligned with a regulatory text, but most of the obligations it
cites bind providers or deployers at system level and cannot be observed in a single
response.

> **Status: 0.1.0 in development, not published.** This version contains the pure
> layer: the validated criteria and their derived views, the judge prompts, the
> parsing of judge outputs, the statistics and the result schemas. The `Judge` (an
> injected OpenAI-compatible client) and `validate` (with the judge's identity card)
> come next. Nothing here calls a model yet.

## Principles

- **Call `validate` before using a judge.** A judge is used on a criterion only if
  its identity card says it is usable there. govllm ships no default judge and no
  default panel.
- **Abstention is a result.** When a judge is not shown to beat the constant judge
  on a criterion, govllm abstains on that criterion (`null` with a reason) instead of
  reporting "compliant". An abstention means the judge is not reliable there; it is
  neither an outage nor a pass.
- **Nothing is scored by default.** An unreadable judge output is reported with a
  status (checklist mode) or as an excluded criterion with its reason (score mode),
  never as 0.0 or 1.0. What was accepted in a non-standard shape is named in
  `parse_fallback`.
- **Every figure is reproducible.** Prompts are frozen to the byte, the statistics
  reproduce the project's published analyses exactly, and every result will carry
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

`ai_disclosure@0` rests on one sub-question: expect wide intervals and abstentions
until it is reannotated on conversations.

## Statistics

`govllm.stats` (standard library only): agreement, Cohen's kappa, sensitivity and
specificity (positive class = violation), case-level cluster bootstrap, Wilson and
Clopper-Pearson intervals for small samples, Holm-adjusted p-values with
Bonferroni-adjusted intervals for families of tests.

## Requirements

Python 3.11 or later (the oldest CPython still receiving security fixes when 0.1.0
is prepared); `pydantic` 2. Tested on 3.11 with the lowest allowed dependency
versions and on 3.14.

## Licence

EUPL-1.2 (see `LICENSE`).

## Background

govllm comes from the govllm project (<https://github.com/JehanneDussert/govllm>):
an application that monitors LLM answers in production with small local judges.
Paper: *Who Judges the Judges?* (arXiv:2605.24737); see the "Known issues in arXiv
v1" section of the project README before citing its figures.
