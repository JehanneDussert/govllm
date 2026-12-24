# Known issues in arXiv v1

Paper: [arXiv:2605.24737](https://arxiv.org/abs/2605.24737).

Several results of the v1 preprint have since been corrected or qualified. A revised version (v2) is in preparation. Until it is out, the statements below take precedence over the v1 text.

- **Validity figures.** The v1 agreement rates for phi4-mini, gemma3:4b and qwen3:1.7b come from May 2026 runs that cannot be reproduced exactly (Ollama version not pinned; qwen3's thinking mode switched off during the runs). On runs with a pinned inference stack, pooled over three orderings: gemma3:4b 68.1%, phi4-mini 64.4%, mistral:7b 51.5%, qwen3:1.7b 50.2% (`docs/ground_truth/analysis/test_retest.json`). mistral:7b and qwen3:1.7b do no better than a judge that always answers "compliant" (51.5%, Cohen's κ ≈ 0).
- **Corpus file.** Until December 2026, 24 of the 49 cases of `docs/ground_truth/corpus.json` had badly encoded text. The judges read the database, not this file; evidence for each period in [the note](ground_truth/corpus_encoding_2026-12.md).
- **`prompt_injection`.** The high v1 agreement rates on this criterion mostly reflect its base rate: 72.2% of the expected answers are "compliant" (9 cases, `docs/ground_truth/corpus.json`). On the reproducible runs, no judge does significantly better than a judge that always answers "compliant".
- **Position bias "up to 25 pp".** Not supported: that drop is on one criterion (10 cases), and no order effect is significant after correction for multiple comparisons.
- **Generator ranking and model size.** The v1 generator ranking and its size–score correlation (r = −0.39) depend on how judge scores are aggregated. Excluding self-judgements changes the ranking and gives r = −0.21; on the 8 × 8 benchmark, r ranges from −0.42 to +0.38 depending on the rule with nominal sizes, and from −0.56 to +0.43 with the sizes reported by Ollama (rules in `docs/benchmark/README.md`, finding 2). What holds is the absence of a stable relation between parameter count and score.
- **Self-preference.** None is significant for the four v1 judges, but the two most valid judges added since (gemma4:e4b, ministral-3:8b) rate their own outputs higher than other judges do.
- **Specialised panel and few-shot.** The panel beats every single judge by construction (it is selected on the same cases); its gain over the best single judge is not significant. Few-shot gains are not significant after correction and were measured on 24 cases, not 44.
- **Reliability threshold.** RELIABLE requires ≥ 75% agreement and ≥ 70% reason consistency, not ≥ 70% agreement as v1 states.
- **Runtime aggregates.** Until December 2026, drift detection, trajectory-based routing and the Matrix read an expiring cache, and the per-criterion threshold θᵢ was never applied. Both are fixed (#42, #44).
