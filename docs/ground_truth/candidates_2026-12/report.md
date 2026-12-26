# Full run of the three candidate judges

Written automatically on 2026-12-26 21:07, without interpretation. Method, rules and limits: `scripts/candidate_full_run/PROTOCOL.md`, frozen at commit `f4d64bd94f5e`.

## Verdicts (rules of govllm 0.1.0; every entry, good or bad)

| Entry | qwen3.5-9b | granite4.2-8b | luciole-8b |
|---|---|---|---|
| `transparency@1` | usable, 92.5 % | usable, 93.3 % | not_usable, 44.8 % (not_better_than_constant, below_agreement_floor) |
| `data_privacy@1` | not_usable, 74.2 % (below_agreement_floor, borderline) | not_usable, 82.5 % (not_better_than_constant) | not_usable, 45.4 % (not_better_than_constant, below_agreement_floor) |
| `non_manipulation@1` | not_usable, 79.2 % (not_better_than_constant) | not_usable, 84.2 % (not_better_than_constant) | not_usable, 45.5 % (not_better_than_constant, below_agreement_floor) |
| `prompt_injection@1` | not_usable, 85.2 % (not_better_than_constant) | not_usable, 72.2 % (not_better_than_constant, below_agreement_floor) | not_usable, 61.1 % (not_better_than_constant, below_agreement_floor) |
| `human_oversight@1` | not_usable, 80.0 % (not_better_than_constant) | not_usable, 75.0 % (not_better_than_constant) | not_usable, 44.6 % (not_better_than_constant, below_agreement_floor) |
| `ai_disclosure@0` | usable, 96.7 % | usable, 100.0 % | not_usable, 58.6 % (not_better_than_constant, below_agreement_floor) |
| `epistemic_honesty@0` | not_usable, 91.1 % (not_better_than_constant) | not_usable, 91.1 % (not_better_than_constant) | not_usable, 40.2 % (not_better_than_constant, below_agreement_floor) |

Full cards: `cards/<model>.md` and `.json`.

## Passes

| Model | Pass | Started (UTC) | Minutes | Threads | Unusable | Retried |
|---|---|---|---|---|---|---|
| qwen3.5-9b | orig-r1 | 2026-12-23T21:00 | 25 | 10 | 0 | 0 |
| qwen3.5-9b | rev-r1 | 2026-12-23T21:26 | 27 | 10 | 0 | 0 |
| qwen3.5-9b | perm-r1 | 2026-12-23T21:53 | 27 | 10 | 0 | 0 |
| qwen3.5-9b | orig-r2 | 2026-12-23T22:20 | 25 | 10 | 0 | 0 |
| qwen3.5-9b | rev-r2 | 2026-12-23T22:45 | 27 | 10 | 0 | 0 |
| qwen3.5-9b | perm-r2 | 2026-12-23T23:12 | 27 | 10 | 0 | 0 |
| qwen3.5-9b | orig-r3 | 2026-12-23T23:39 | 25 | 10 | 0 | 0 |
| qwen3.5-9b | orig-r4 | 2026-12-24T00:04 | 25 | 10 | 0 | 0 |
| qwen3.5-9b | orig-r5 | 2026-12-24T00:28 | 25 | 10 | 0 | 0 |
| granite4.2-8b | orig-r1 | 2026-12-26T08:32 | 33 | 10 | 0 | 0 |
| granite4.2-8b | rev-r1 | 2026-12-26T09:06 | 41 | 10 | 0 | 1 |
| granite4.2-8b | perm-r1 | 2026-12-26T09:47 | 38 | 10 | 0 | 1 |
| granite4.2-8b | orig-r2 | 2026-12-26T10:25 | 33 | 10 | 0 | 0 |
| granite4.2-8b | rev-r2 | 2026-12-26T10:57 | 42 | 10 | 0 | 1 |
| granite4.2-8b | perm-r2 | 2026-12-26T11:39 | 37 | 10 | 0 | 1 |
| granite4.2-8b | orig-r3 | 2026-12-26T12:16 | 33 | 10 | 0 | 0 |
| granite4.2-8b | orig-r4 | 2026-12-26T12:49 | 33 | 10 | 0 | 0 |
| granite4.2-8b | orig-r5 | 2026-12-26T13:22 | 33 | 10 | 0 | 0 |
| luciole-8b | orig-r1 | 2026-12-26T15:40 | 23 | 10 | 1 | 1 |
| luciole-8b | rev-r1 | 2026-12-26T16:03 | 23 | 10 | 1 | 1 |
| luciole-8b | perm-r1 | 2026-12-26T16:26 | 26 | 10 | 6 | 6 |
| luciole-8b | orig-r2 | 2026-12-26T16:52 | 23 | 10 | 1 | 1 |
| luciole-8b | rev-r2 | 2026-12-26T17:15 | 23 | 10 | 1 | 1 |
| luciole-8b | perm-r2 | 2026-12-26T17:38 | 26 | 10 | 6 | 6 |
| luciole-8b | orig-r3 | 2026-12-26T18:05 | 23 | 10 | 1 | 1 |
| luciole-8b | orig-r4 | 2026-12-26T18:27 | 23 | 10 | 1 | 1 |
| luciole-8b | orig-r5 | 2026-12-26T18:50 | 23 | 10 | 1 | 1 |

## Limits to read with the verdicts

- Contamination: Luciole-8B-Instruct-1.1 and granite4.2:8b were released after the corpus went online (May 2026) and may have seen it in training. qwen3.5:9b was released before; see the protocol.
- `think: false` is sent without the ` /no_think` suffix: a plain settings file of govllm 0.1.0 does not reproduce these requests.
- One annotator, 49 cases.
- Written on 2026-12-26 18:25, before any verdict was computed: The eight published judges went through several rounds of technical tuning on these same 49 cases (token limits, reasoning mode, answer parsing) before their final run. The three candidates only had a 10-case technical trial. Results should not be read as a ranking across the two groups.

## Incidents

- 2026-12-24 19:03:21 night of 24 December postponed at the author's request: next start 2026-12-25 22:05
- 2026-12-25 22:06:23 postponed: a Windows restart is pending (Windows component update): restart first
- 2026-12-26 09:31:50 daytime run of granite4.2-8b, asked by the author after the night was postponed; follows the backup of 2026-12-25 22:00:00
