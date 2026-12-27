---
title: LLM judge leaderboard
emoji: ⚖️
colorFrom: blue
colorTo: gray
sdk: static
app_file: index.html
pinned: false
license: eupl-1.2
short_description: Small LLM judges tested against human ground truth
---

# LLM judge leaderboard

Static page of the [GovLLM](https://github.com/JehanneDussert/govllm) leaderboard: no build step, no library, no request to another site.

**This folder is generated and maintained in the GovLLM repository (`space/`).** Do not edit it on Hugging Face.

All the figures come from `data/leaderboard.json`, written by `scripts/build_leaderboard.py` from the results of the repository. The judges are in one list sorted by agreement, which is not a ranking. `†` marks those tested in December 2026, which were not tuned on the cases like the others. To add a judge, follow the steps at the top of that script, then run it again.

To see the page locally, from the root of the repository:

```bash
python -m http.server 8000 --directory space
```

An indicator, not proof of compliance.
