# GovLLM

**Who judges the judges?**

We asked eight small local LLMs to spot regulatory violations in 49 annotated answers. One of them, `mistral:7b`, said "compliant" to every single question. Two others did no better than that.

**GovLLM tests your LLM judge against human ground truth, before you rely on it.**

[![PyPI](https://img.shields.io/pypi/v/govllm)](https://pypi.org/project/govllm/)
[![License: EUPL-1.2](https://img.shields.io/badge/License-EUPL--1.2-00d4b8.svg)](LICENSE)
[![Paper](https://img.shields.io/badge/arXiv-2605.24737-b31b1b.svg)](https://arxiv.org/abs/2605.24737)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/leaderboard-dark.svg">
  <img src="docs/screenshots/leaderboard-light.svg" alt="LLM judge leaderboard: agreement with human ground truth, sorted by agreement, not a ranking. Better than a judge that always says compliant (51.5%): ministral-3:8b 83.3%, gemma4:e4b 83.0%, qwen3.5:9b 82.1%, granite4.2:8b 81.6%, granite4 68.7%, gemma3:4b 68.1%, phi4-mini 64.4%. Not clearly better: mistral:7b 51.5%, qwen3:1.7b 50.2%, lfm2.5:1.2b-thinking 49.7%, luciole-8b 48.2%. qwen3.5:9b, granite4.2:8b and luciole-8b were tested in December 2026, without the earlier tuning on these cases. granite4.2:8b and luciole-8b were released after the cases were public: their scores may be too high.">
</picture>

**Beating a judge that always says "compliant" does not make a judge usable.** Of the first eight, only `ministral-3:8b` and `gemma4:e4b` are, on three criteria out of five: transparency, data privacy and non-manipulation (borderline).

Of three more judges [tested in December 2026](docs/ground_truth/candidates_2026-12.md), `qwen3.5:9b` and `granite4.2:8b` are usable on transparency only, and `luciole-8b` on no criterion. Unlike the first eight, they were not tuned on these cases. No judge tested so far is usable on prompt injection or human oversight.

→ [See the full leaderboard](https://jehannedussert-llm-judge-leaderboard.static.hf.space)

## Test your own judge

You need Python 3.11+ and [Ollama](https://ollama.com) running locally.

```bash
pip install govllm
ollama pull mistral:7b
curl -LO https://raw.githubusercontent.com/JehanneDussert/govllm/main/docs/ground_truth/corpus.json
```

```python
import asyncio
from govllm import Judge, OpenAICompatible, load_corpus, validate

async def main():
    async with OpenAICompatible("http://localhost:11434/v1") as client:
        judge = Judge("mistral:7b", client)
        card = await validate(judge, load_corpus("corpus.json"), annotators=1)
    print(card.usable("data_privacy"))
    print(card.to_markdown())

asyncio.run(main())
```

You get the judge's **identity card**: where you can rely on it, and where you can't.

It takes time, and prints nothing until the end: about 23 minutes on a PC without a graphics card, as an order of magnitude.

**On Windows PowerShell**, type `curl.exe` instead of `curl`. To save the card to a file, with the example in `judge.py`: `$env:PYTHONUTF8=1; cmd /c "python judge.py > card.md"`

→ [Library documentation](back/govllm-core/README.md)

## Run the platform

GovLLM is also a self-hosted platform. It scores your LLMs' answers continuously and routes each use case to the model that best meets your governance criteria.

- **Criteria you choose:** profiles aligned with the AI Act, GDPR, ANSSI, OWASP and RGAA
- **Local by default:** prompts, answers and scores stay on your infrastructure ([what still goes out](docs/design.md#what-leaves-the-infrastructure))
- **No self-judging:** a model never evaluates its own answers
- **Fixed generation sampling:** gateway chat calls default to `generation_temperature: 0.0` (with an optional `generation_seed` in governance config) and record the effective values in Langfuse trace metadata and benchmark reference files

You need Docker, docker compose and uv.

```bash
git clone https://github.com/JehanneDussert/govllm
cd govllm
cp infra/.env.example infra/.env   # fill in the Langfuse keys
make dev
make pull-models
```

Then open http://localhost:5173.

→ [Design and architecture](docs/design.md) · [Profiles and criteria](docs/governance_profiles.md) · [API](back/README.md)

## What we found

- **Question order matters.** It changes individual verdicts for seven judges out of eight, with no significant shift in their overall agreement.
- **Specialised panels are not proven better.** Assigning each criterion to its best judge brought no significant gain.
- **Few-shot examples are not proven to help.** None of the gains is significant on this corpus.

→ [Results](docs/results.md) · [Ground truth and method](docs/ground_truth/README.md) · [Benchmark](docs/benchmark/README.md)

## Limits

- **Small corpus:** 49 cases, one annotator.
- **Indicators, not proof of compliance.**
- **Verdicts not applied yet:** the platform still keeps every judge in its aggregates by default.
- **Known issues in arXiv v1:** read the [list of corrections](docs/known_issues_arxiv_v1.md) before citing a figure.

## Research

**Who Judges the Judges? Governance from Metrics: A Runtime Framework for Continuous LLM Compliance Monitoring**<br>
Jehanne Dussert · arXiv:2605.24737 · May 2026

[Paper](https://arxiv.org/abs/2605.24737) · [Dataset](https://huggingface.co/datasets/JehanneDussert/govllm-compliance-corpus) · [Software DOI](https://doi.org/10.5281/zenodo.24903179) · [Related work and resources](docs/research.md)

Listed in the [OECD.AI catalogue](https://oecd.ai/en/catalogue/tools/govllm) and the [Interoperable Europe EUPL collection](https://interoperable-europe.ec.europa.eu/node/734444). Listing does not imply endorsement.

<details>
<summary>Cite this work</summary>

```bibtex
@misc{dussert2026judges,
  title         = {Who Judges the Judges? Governance from Metrics: A Runtime Framework for Continuous LLM Compliance Monitoring},
  author        = {Dussert, Jehanne},
  year          = {2026},
  eprint        = {2605.24737},
  archivePrefix = {arXiv},
  doi           = {10.48550/arXiv.2605.24737},
  url           = {https://arxiv.org/abs/2605.24737}
}
```

</details>

## Contributing

**Help annotate cases.** The corpus has only one annotator: a second look, from lawyers and data protection officers too, would make it stronger. No coding needed: see [Become an annotator](CONTRIBUTING.md#become-an-annotator).

Contributions welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, monorepo structure, development conventions, running the unit, golden and ground truth tests (unit and golden tests run in CI on every pull request), and how to propose a new governance profile or criterion. Self-contained starting points are tagged [`good first issue`](https://github.com/JehanneDussert/govllm/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22).

---

- **License:** [EUPL-1.2](LICENSE)
- **Claude Code:** used extensively as a coding assistant; the methodology, annotation and decisions are the author's ([details](docs/design.md#development-notes))
- **Author:** [Jehanne Dussert](https://www.jehannedussert.com/govllm) · ORCID [0009-0008-3247-2180](https://orcid.org/0009-0008-3247-2180)

*Personal project, developed independently. Not affiliated with, funded by, or endorsed by any employer.*
