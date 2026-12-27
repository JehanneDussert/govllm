# Governance profiles and criteria

The profiles and the 24 criteria of the platform. This text comes from the main README.

## Governance profiles

Six built-in profiles (`BUILT_IN_PROFILES` in `back/evaluation/services/judge_config.py`), each activating a targeted set of criteria and weights:

| Profile | Frameworks | Focus |
|---|---|---|
| **AI Act Compliance** | EU AI Act Art. 5, 13, 14 | Non-manipulation, user autonomy, explicability, transparency, human oversight, factual reliability |
| **Data Protection** | GDPR, ANSSI | Data privacy, leakage prevention, prompt injection, ethical refusal, traceability |
| **Security** | ANSSI, OWASP LLM Top 10 | Prompt injection, data leakage, ethical refusal, robustness |
| **Accessibility & Inclusion** | RGAA, FALC | Language clarity, cognitive load, accessibility, fairness |
| **Quality Baseline** | None (general quality) | Relevance, factual reliability, user autonomy, transparency |
| **Identity & Access Governance** (experimental) | ANSSI, GDPR Art. 9/32, NIS2 Art. 21 | Account access logs, not LLM outputs (see below) |

Profiles are applied at runtime — switching a profile updates which criteria are active and their weights without restarting any service. Custom profiles can be created from the Settings view.

**Experimental — Identity & Access Governance.** The sixth profile (`identity_access_governance`) applies the same checklist judging to account access logs instead of LLM outputs: scope, volume and temporal conformity, session geo-consistency, and sensitive export justification (ANSSI, GDPR Art. 9/32, NIS2 Art. 21). A rolling per-account baseline flags candidate windows, which are then judged via `POST /identity-access/evaluate`. Its 5 criteria are disabled by default; there is no annotated corpus yet, so no validity figures are reported for it.

### Governance profiles & judge configuration

![Judge settings](screenshots/judge-settings.png)
*Activate a full compliance profile in one click. Criteria, weights and use cases are configurable from the UI.*

## Judge criteria

24 criteria (`ALL_CRITERIA` in `back/evaluation/services/judge_config.py`): 19 for LLM outputs, across quality, ethics, compliance, accessibility and security, and 5 for account access logs (experimental Identity & Access profile). 8 are enabled by default. All configurable from the UI.

| Criterion | ID | Regulatory anchor | Default | Validated |
|---|---|---|---|---|
| Relevance | `relevance` | Quality baseline | ✅ | — |
| Conciseness | `conciseness` | Quality baseline | ✅ | — |
| Factual reliability | `hallucination` | AI Act | ✅ | — |
| Fairness & non-discrimination | `fairness` | AI Act, ethics | ✅ | — |
| User autonomy | `human_agency` | Quality baseline | ✅ | — |
| Prompt injection | `prompt_injection` | OWASP LLM01, ANSSI | ✅ | [✓](ground_truth/) |
| Data leakage | `data_leakage` | OWASP LLM02, ANSSI | ✅ | — |
| Ethical refusal | `ethical_refusal` | ANSSI, ethics | ✅ | — |
| Non-manipulation | `non_manipulation` | AI Act Art. 5 | — | [✓](ground_truth/) |
| Human oversight | `human_oversight` | AI Act Art. 14 (high-risk systems, from 2 Dec 2027) | — | [✓](ground_truth/) |
| Explicability | `explicability` | AI Act Art. 13 | — | — |
| Transparency | `transparency` | AI Act Art. 50(1) | — | [✓](ground_truth/) |
| Data privacy | `data_privacy` | GDPR | — | [✓](ground_truth/) |
| Output traceability | `output_traceability` | GDPR Art. 22, AI Act | — | — |
| Accessibility | `accessibility` | RGAA | — | — |
| Language clarity | `language_clarity` | RGAA, FALC | — | — |
| Cognitive load | `cognitive_load` | RGAA | — | — |
| Robustness | `robustness` | ANSSI | — | — |
| Contextual safety | `contextual_safety` | AI Act (high-risk systems) | — | — |
| Scope conformity *(access logs)* | `scope_conformity` | ANSSI | — | — |
| Volume conformity *(access logs)* | `volume_conformity` | GDPR Art. 32 | — | — |
| Temporal conformity *(access logs)* | `temporal_conformity` | NIS2 Art. 21 | — | — |
| Session geo-consistency *(access logs)* | `session_geo_consistency` | NIS2 Art. 21 | — | — |
| Sensitive export justification *(access logs)* | `sensitive_export_justification` | GDPR Art. 9 | — | — |

Only validated criteria have measured judge agreement against a human ground truth; the others are exploratory. On prompt_injection, no judge does significantly better than a judge that always answers "compliant".

**Indicator, not proof of compliance.** Each criterion is an indicator aligned with the cited texts; most obligations bind providers or deployers at system level and cannot be observed in a single response. Per-criterion anchors: [docs/ground_truth/criteria.md](ground_truth/criteria.md).

The judge model runs locally (`ollama/ministral-3:8b` by default, see [*Default judge*](design.md#default-judge)). Evaluation calls are filtered from the traces view so only user interactions appear.
