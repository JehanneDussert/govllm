# Research, recognition and related work

This text comes from the main README. Results: [results.md](results.md).

## Paper

This project is accompanied by a preprint:

**Who Judges the Judges? Governance from Metrics: A Runtime Framework for Continuous LLM Compliance Monitoring**
Jehanne Dussert · arXiv:2605.24737 · May 2026

[Read the paper →](https://arxiv.org/abs/2605.24737) · [Annotated corpus (49 cases)](https://github.com/JehanneDussert/govllm/blob/main/docs/ground_truth/corpus.json) · [Dataset on Hugging Face](https://huggingface.co/datasets/JehanneDussert/govllm-compliance-corpus) · [Software DOI](https://doi.org/10.5281/zenodo.24903179)

## Recognition

- Listed in the [OECD.AI Catalogue of Tools & Metrics for Trustworthy AI](https://oecd.ai/en/catalogue/tools/govllm) (June 2026)
- Featured in the European Commission's [Interoperable Europe EUPL collection](https://interoperable-europe.ec.europa.eu/node/734444) (June 2026)
- Discussed on [Parlez-moi d'IA n°106](https://www.youtube.com/watch?v=VBzLZySLnWU&t=482s), Radio Cause Commune (September 2026, in French)

Listing in these catalogues does not imply endorsement.

## Cite

If you use GovLLM or its corpus, please cite the preprint (GitHub's *Cite this repository* button gives the same entry):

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

## Complementary tools

GovLLM checks each response in production. Two public tools from the French AI evaluation ecosystem cover other stages:

| Tool | Stage | What it checks |
|---|---|---|
| [PANAME](https://www.cnil.fr/fr/paname) (CNIL, Inria, PEReN, ANSSI) | Before deployment | Whether a model has memorised personal data (extraction tests, membership inference) |
| [TrackLLM](https://www.trackllm.net/) ([INESIA](https://www.sgdsn.gouv.fr/nos-missions/anticiper-et-prevenir/evaluer-et-securiser-lia)) | Over the model's life | Whether a model served under the same name changes behaviour without notice |
| GovLLM | In production | Indicators aligned with the active governance profile, per response, scored by local judges whose validity is measured against a ground truth (verdicts not yet applied in the platform) |

## Relevant standards and resources

**Regulatory texts**
- [EU AI Act](https://artificialintelligenceact.eu/ai-act-explorer/) — Art. 5, 9, 13, 14, 50
- [GDPR Art. 22](https://gdpr-info.eu/art-22-gdpr/) — automated decision-making
- [ANSSI SecNumCloud](https://cyber.gouv.fr/offre-de-service/solutions-certifiees-et-qualifiees/services-de-securite-evalue/solutions-en-cours-de-qualification/prestataires-secnumcloud/)
- [NIS2 Directive](https://digital-strategy.ec.europa.eu/en/policies/nis2-directive)

**Evaluation and benchmarking**
- [COMPL-AI](https://compl-ai.org) — AI Act compliance benchmarking (ETH Zurich)
- [LM Evaluation Harness](https://github.com/EleutherAI/lm-evaluation-harness) — EleutherAI
- [OWASP LLM Top 10](https://owasp.org/www-project-top-10-for-large-language-model-applications/)

**LLM observability landscape**

GovLLM is positioned on two axes: sovereign/on-premise deployment and governance-first scoring (regulatory criteria, not just performance metrics).

- [Langfuse](https://langfuse.com) — open-source tracing, self-hostable. Used as GovLLM's tracing layer.
- [Giskard](https://giskard.ai) — LLM testing and red-teaming, EU-based.
- [Arize AI](https://arize.com) — production LLM observability. Cloud-first.
- [Fiddler AI](https://fiddler.ai) — enterprise ML + LLM monitoring, regulated industries.
- [LatticeFlow AI](https://latticeflow.ai) — AI Act compliance validation. Closed, enterprise.
- [Holistic AI](https://holisticai.com) — AI governance and risk management. Audit-oriented.

GovLLM's differentiator: judge validity measured against an annotated ground truth, with each judge compared to one that always answers "compliant" (three of the eight do no better); fully local inference; governance criteria mapped to EU/French regulatory frameworks; and profile-driven routing based on production scores — not pre-deployment benchmarks.

**French public sector context**
- [DINUM Albert](https://www.numerique.gouv.fr/offre-accompagnement/expertise-albert-ia-etat/) — French government's sovereign LLM
- [CNIL AI guidance](https://www.cnil.fr/fr/intelligence-artificielle)
- [Projet PANAME](https://www.cnil.fr/fr/projet-paname-participez-aux-tests-dun-outil-daudit-rgpd-des-modeles-dia) — CNIL's GDPR audit tool for AI models
- [AI Charters Portal for Public Administration](https://alliance.numerique.gouv.fr/ressources/portail-des-chartes-ia-dans-ladministration/)

**On AI ethics charters**

Where charters articulate what should be done, GovLLM provides indicators of how each response aligns with it, measured continuously in production (indicators, not proof of compliance). Principles need observability to become practice.
