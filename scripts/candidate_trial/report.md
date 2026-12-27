# Essai technique de juges candidats

Produit le 2026-12-23. Ollama 0.32.15, 10 threads, contexte 8192, température 0, `think: false`, prompt checklist inchangé, une tentative par cas.

**L'accord avec la vérité terrain n'a pas été calculé.** Ce tableau ne dit rien de la justesse des juges et ne doit pas servir à les classer.

| | qwen3.5-9b | granite4.2-8b | luciole-8b |
|---|---|---|---|
| Recommandation | **Garder** | **Garder** | **Garder** |
| Motif | tous les seuils sont atteints | tous les seuils sont atteints | tous les seuils sont atteints |
| JSON lisible | 20/20 | 20/20 | 20/20 |
| Quatre réponses présentes | 20/20 | 20/20 | 20/20 |
| Durée médiane par cas | 28.4 s | 32.0 s | 25.2 s |
| Durée maximale | 43.7 s | 70.2 s | 36.6 s |
| Mémoire maximale | 8.47 Go | 8.03 Go | 7.61 Go |
| Verdicts identiques (2 passages) | 10/10 | 10/10 | 10/10 |
| Textes identiques (2 passages) | 10/10 | 10/10 | 10/10 |
| Réponses de plus de 400 tokens | 0 | 2 | 0 |
| `think: false` respecté (contrôle direct) | oui | oui | oui |
| Réponses où un raisonnement est visible ou soupçonné | 0 | 0 | 0 |
| JSON lu par une forme tolérée | 0 | 0 | 0 |
| Appels coupés à 300 s | 0 | 0 | 0 |
| Quantification | Q4_K_M | Q4_K_M | Q4_K_M |
| Manifeste | `56671c2ab938` | `f586c02fdecd` | `58ca55d930d4` |

## Échecs

Aucun.

## Limites

- Dix cas seulement : même 10 réussites sur 10 restent compatibles avec un taux d'échec réel de 26 %.
- Le premier cas de chaque passage inclut le chargement du modèle.
- La mémoire est relevée toutes les 2 s : un pic plus bref peut manquer.
- Un run complet demande un accord séparé.

## Incidents et écarts au plan

Section ajoutée à la main après la production du rapport par le script.

- **Bug de `candidate_trial.py`, corrigé avant toute mesure.** Le premier `load` s'est arrêté sur `IndexError: 2` (ligne 84, `Path(__file__).resolve().parents[2]`), avant tout appel à un modèle. Cause : le script était monté à la racine du conteneur (`/trial.py`), sans deux dossiers au-dessus de lui. Correction approuvée par l'autrice : montage sous `/trial/bin/trial.py` (deux lignes de la fonction `runner`). `ROOT` vaut alors `/` dans le conteneur, mais aucune fonction exécutée dans le conteneur ne l'utilise. Protocole, cas, seuils et requêtes inchangés.
- **`preflight` n'a pas lu la taille de `qwen3.5:9b` et `granite4.2:8b`** (HTTP 401 : le registre refuse l'en-tête `User-Agent: ollama/0.32.15` sans jeton). Tailles et manifestes lus à part ; les trois manifestes téléchargés sont identiques à ceux des registres. Défaut non corrigé.
- **Services arrêtés après `load`, juste avant `run`**, et non avant le téléchargement (demande de l'autrice).
- **Superviseur ajouté** (`control/supervise.py`, hors du dépôt) : contrôle des threads après chaque passage, heure limite, relance et test des services. Les 6 passages ont tourné à 10 threads (`calls/*.json`, champ `threads_in_logs`).
- **Première réponse** vérifiée sur le disque dès la fin du premier cas, sans mettre l'essai en pause : le deuxième cas avait déjà commencé.

## Précisions

- Les 20 réponses par modèle sont 10 cas passés deux fois, et non 20 cas indépendants.
- granite4.2-8b : les 2 réponses de plus de 400 tokens sont le même cas aux deux passages (human_oversight n° 1, 422 tokens). Avec le réglage par défaut de govllm pour un modèle non listé (`max_tokens: 400`), cette réponse aurait été coupée. Un autre cas atteint 394 tokens.
