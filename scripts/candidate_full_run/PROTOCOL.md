# Full ground-truth run of three candidate judges: protocol

Frozen by the commit that contains this file, before the first night. Any later change is a new protocol. All results are reported, good or bad.

## Models

| Slug | Ollama tag | Manifest |
|---|---|---|
| `qwen3.5-9b` | `qwen3.5:9b` | `56671c2ab938` |
| `granite4.2-8b` | `granite4.2:8b` | `f586c02fdecd` |
| `luciole-8b` | `hf.co/OpenLLM-France/Luciole-8B-Instruct-1.1-GGUF:Q4_K_M` | `58ca55d930d4` |

They passed a technical trial (`../candidate_trial/report.md`), which did not measure agreement.

## Calls

- **Design of the published test-retest** (`back/evaluation/scripts/retest.py`): 49 cases × 9 passes = 441 results per model. Passes, in order: orig 1, rev 1, perm 1, orig 2, rev 2, perm 2, orig 3, orig 4, orig 5. Same case order in every pass, that of the published runs.
- **Text of the cases:** `published_cases.json`, read from the database the published runs used (unchanged since the dump of 2026-10-25). It is *not* `docs/ground_truth/corpus.json`: in that file, 24 of the 49 cases have double-encoded characters (`Ã©` for `é`). Cases and annotations are the same. The technical trial read `corpus.json`, so 4 of its 10 cases had the damaged text.
- **Stack:** Ollama 0.32.15 and LiteLLM 1.82.1 pinned by digest, temperature 0, 10 threads, context 8192. The Ollama version and the model digest are read before every case and recorded with it.
- **Settings:** `quirks_candidates.json`, read with `ModelQuirks.from_file`: `think: false`, no token limit. The packaged `model_quirks.json` is not modified.
- **Suffix removed:** `no_think_models` also appends ` /no_think` to the prompt. The trial did not send it, so `full_run.py` removes it with a subclass (`CandidateQuirks`). The verdicts hold for these settings only.
- **Requests frozen:** `requests.json` holds one hash per model over its 147 request bodies. Every pass checks it, and every call is compared with it.

## Failures

- 600 s per attempt and up to 3 attempts, as in the published runs. A failed call or an answer without JSON is followed by govllm's warm-up request, then by the same request.
- The warm-up does not change the following requests: the bytes Ollama receives are identical (`tests/integration.py`). It does replace the prompt that Ollama keeps in its cache, which can change an answer at temperature 0 (`docs/inference_stack.md`). Each result therefore records the attempt that gave the answer (`answered_by_attempt`), every HTTP call, and whether the previous case was retried.
- An unusable answer is a result: it is stored with its status and never replaced.

## Passes and nights

- One model per night, in the order above. Ollama is restarted before each pass; the published runs only unloaded the model.
- A pass is kept only if it is complete, on the frozen stack, with exactly 10 threads in the Ollama logs. Otherwise the night stops and the pass is set aside, not deleted. An interrupted pass is redone from a cold start.
- Five cases in a row without any answer from the server stop the night: the author decides what follows.
- A night starts after the 22:00 database backup and stops at 06:30 at the latest. The 12 services are then started and checked, database included.
- Until the third model is finished, only progress, errors and durations are shown: no answer, no partial agreement.

## Verdicts

- `build_card` of govllm 0.1.0 (tag `govllm-v0.1.0`), computed once by `cards.py` after the 27 passes. It refuses to run before.
- **Usable** = better than the better of the two constant judges (positive difference and Holm p < 0.05) *and* agreement of at least 75 %. `borderline` when the Bonferroni interval touches or crosses 0.
- Holm families, per model: the 5 criteria; the 2 derived views. No correction across models.
- 10 000 bootstrap resamples, reserve under 95 % of usable answers, 1 annotator.
- **Control before every night:** `cards.py control` must reproduce the 56 published verdicts of the 8 judges (7 entries each) and their 40 agreements per criterion.

## Limits, known in advance

- 9 or 10 cases per criterion, one annotator. Not significant does not mean equivalent. The run does not rank the judges.
- **Contamination.** The corpus and its annotations were committed to the public repository on 2026-05-19 (34 cases) and 2026-05-23 (49 cases).

| Model | Weights published | Could have seen the corpus |
|---|---|---|
| `granite4.2-8b` | 2026-08-07 (release 2026-08-25) | possible |
| `luciole-8b` | 2026-07-08 (this GGUF file) | possible |
| `qwen3.5-9b` | 2026-02-27, unchanged since on Hugging Face | no, as far as could be checked |

For `qwen3.5-9b`, the Ollama file used here was republished around October 2026. Its 11 normalisation tensors that were compared (output and layers 0, 7, 15, 23, 31) equal those of the February weights, up to the constant +1 of the GGUF conversion. The quantised tensors were not compared.

## For govllm 0.2

Provide a setting that turns reasoning off *without* appending ` /no_think`. Until then, a user of govllm 0.1.0 cannot reproduce these verdicts with a settings file alone: the subclass above is needed.

## Automatic nights (`auto.py`)

One agreement of the author, given once (`activate --approved`), covers the three nights. What the judges are asked does not change: each night is `full_run.py night`.

- **Every evening at 22:05**, after the 22:00 backup: the next model starts only if tonight's backup is complete and checked, the PC is on mains power, no Windows restart is pending, there is enough disk space, no other heavy work is running (Underlaid, another container, or a processor above 40 % for 3 minutes) and the 12 services answer. Otherwise the night is postponed to the next evening. No night starts outside 22:00-23:30.
- **Failures:** a postponement is not a failure, nor is a model cut by the clock after 06:30, which goes on the next night. Two failed nights in a row, or a service that does not answer after a night, stop everything.
- **Restart during a night:** a second task brings the services back when the session opens, and the night counts as a failure.
- **End:** after the third model, the verdicts are computed once, with the rules above, and `report.md` is written locally. The tasks turn themselves off then, and on 10 January 2027 at the latest.
- **Hibernation:** off on mains power from the activation, so that the PC is awake for the 22:00 backup and the nights. Back to 15 minutes at the end, on any stop, and on 10 January 2027 at the latest (a third task does it at noon, or as soon as the PC is on again).
- **Notifications (ntfy):** never a result, a model name or a path.
