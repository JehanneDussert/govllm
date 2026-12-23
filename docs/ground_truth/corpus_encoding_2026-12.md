# Encoding error in `corpus.json` (note of 2026-12-23)

**In short:** from its first commit (2026-05-19) until this fix, 24 of the 49 cases of `docs/ground_truth/corpus.json` had badly encoded text: UTF-8 read as Windows-1252, for example `Ã©` instead of `é`, or `â€”` instead of `—`. The judges were not given this file. Their prompts are built from the PostgreSQL table `groundtruth_cases`, whose text is sound.

## What was damaged

| File | Damage |
|---|---|
| `docs/ground_truth/corpus.json` | 24 cases, all among the 34 of the first version: 5 prompts, 23 responses. With the `source` fields, 39 fields |
| `corpus_clean.json` on Hugging Face (2026-05-26) | the same: byte-identical copy |
| `back/evaluation/tests/golden/fixtures/payloads.json` | test requests built from `corpus.json` |

The annotations (`expected`) were never affected. The probable cause is an export of the database on Windows; it is not proven.

The `govllm` library on PyPI (0.1.0) contains neither file.

## The fix

`prompt`, `response` and `source` were copied again from the database. Re-applying the wrong decoding to every changed field gives back the old text exactly, and every other field is identical: only the encoding changed. A test (`back/evaluation/tests/test_text_encoding.py`) fails if such text comes back, and `make gt-seed` refuses to load it.

## Were the published runs affected?

No sign of it, but the strength of the evidence depends on the period. No log kept the prompts as they were sent.

**For every period:** the 49 rows of `groundtruth_cases` have not been rewritten since they were inserted, just before the first stored results (transaction ids of the rows, 14 and 20 May). The versioned code builds the same prompts from May to October. Uncommitted code at the time of a run cannot be ruled out.

| Runs | Additional evidence | Conclusion |
|---|---|---|
| May 2026 | Replayed on Ollama 0.23.4 with the sound text: gemma3:4b gives identical verdicts and reasons on the 22 cases replayed, qwen3:1.7b on 49 of 49 | Proven for these cases |
| May 2026, phi4-mini and mistral:7b | phi4-mini could not be reproduced; mistral:7b was not replayed | Very likely |
| August 2026 | Same answers and same reasons as in October: gemma4:e4b 49/49, lfm2.5 48/48, granite4 45/49. ministral-3:8b only 9/49, as often on the sound cases (4/25) as on the damaged ones (5/24): the encoding does not explain it, the cause is unknown | Almost certain |
| October 2026 (reference figures) | 43 stored answers of gemma4:e4b and ministral-3:8b quote accents or `€` correctly, none quotes damaged text | Proven for these two judges, almost certain for the others |
