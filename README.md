# MaintiDoc — assistant de maintenance sur manuels techniques

## 1. Ce qu'est MaintiDoc

MaintiDoc aide un technicien à trouver une information fiable dans des manuels PDF de moteurs et de pompes.
On pose la question en français ; les manuels sont en anglais. MaintiDoc lit le texte, les tableaux et les figures.
Chaque réponse cite le manuel et la page, et montre l'extrait utilisé. Il peut aussi lire la photo d'un panneau,
consulter l'historique d'un équipement et préparer un ticket, créé seulement après l'accord d'une personne.

> **Question** : « Quel est le diamètre de la roue de la pompe PMP306 ? »
> **Réponse** : « Diamètre de la roue : **200 mm** (manuel : « Impeller diameter ») [PMP306, p. 1] », suivie de la
> ligne du tableau 2-1 du manuel. (Réponse réelle du scénario REG-P1 de l'évaluation.)

Tout tourne en local, sur un PC de 8 Go sans carte graphique.

Pour les techniciens : **[guide utilisateur](docs/guide_utilisateur.md)**. Pour la soutenance :
**[déroulé de la démonstration](docs/demonstration.md)**.

## 2. Captures

Toutes les captures montrent des manuels fictifs, créés pour le projet. Les autres captures sont dans
[docs/details_techniques.md](docs/details_techniques.md#captures-de-lapplication).

| | |
|---|---|
| ![Réponse sourcée](docs/captures/04_question_reponse.png) | ![Photo d'un panneau](docs/captures/14_photo_reponse.png) |
| **Réponse sourcée** : la valeur, la page citée et la ligne du tableau du manuel. | **Photo d'un panneau** : ce que le système voit, ce que dit le manuel, ce qui manque. |
| ![Clarification](docs/captures/15_photo_clarification.png) | ![Brouillon de ticket](docs/captures/18_brouillon_boutons.png) |
| **Clarification** : sans référence lisible, le système demande la plaque signalétique au lieu de deviner. | **Brouillon de ticket** : historique, tickets ouverts et brouillon ; rien n'est créé avant « Approuver ». |
| ![Ticket créé depuis Telegram](docs/captures/25_telegram_ticket_cree.png) | ![Accès interdit](docs/captures/23_telegram_acces_interdit.png) |
| **Ticket créé depuis Telegram** : après approbation, le serveur de maintenance donne le numéro du ticket. | **Accès interdit** : un technicien pompes ne reçoit rien d'un manuel de moteur. |

## 3. Architecture

```mermaid
flowchart LR
    U1["Interface Streamlit"] -->|"HTTP + jeton JWT"| API
    U2["Bot Telegram"] -->|"HTTP + secret du bot"| API
    API["API FastAPI<br/>connexion, droits"] --> G["Workflow LangGraph"]
    G --> R["Recherche hybride<br/>PostgreSQL + PGVector"]
    G --> M["Modèle local Ollama<br/>qwen3-vl:2b-instruct"]
    G --> MCP["Serveur MCP<br/>historique, tickets"]
    R --> DB[("Manuels indexés<br/>texte, tableaux, figures")]
    MCP --> T[("Données de maintenance")]
```

- Les deux clients (Streamlit et Telegram) n'appellent que l'API.
- L'API vérifie l'utilisateur et son profil : moteurs, pompes ou responsable.
- Le workflow LangGraph décide des étapes : recherche, photo, historique, brouillon de ticket.
- La recherche ne lit que les manuels autorisés au profil (filtre SQL dans chaque requête).
- Le modèle rédige à partir des extraits ; le code contrôle les valeurs et les citations. Un ticket n'est créé
  qu'après approbation.

Détail des composants : [docs/details_techniques.md](docs/details_techniques.md#architecture).

## 4. Lancement

**Prérequis** : Windows, Git, [uv](https://docs.astral.sh/uv/), Docker Desktop, [Ollama](https://ollama.com),
8 Go de RAM. Pas de carte graphique. Guide complet : **[docs/installation.md](docs/installation.md)**.

```bash
git clone https://github.com/hejury/MaintiDoc_RAG_Agentique.git
cd MaintiDoc_RAG_Agentique
ollama pull qwen3-vl:2b-instruct
ollama pull nomic-embed-text
copy .env.example .env        # puis remplir les secrets et les mots de passe (voir le guide)
```

**Avec Docker** :

```bash
docker compose up -d --build            # base, serveur MCP, API (127.0.0.1:8000), Streamlit (127.0.0.1:8502)
docker compose --profile bot up -d      # bot Telegram, facultatif
docker compose stop                     # arrêt (jamais « down -v » : la base serait effacée)
```

**Sans Docker** (un terminal par service) :

```bash
uv sync
docker compose up -d pgvector                         # la base seule
uv run python -m mcp_maintenance.donnees              # une fois : données de maintenance fictives
uv run python -m mcp_maintenance                      # serveur MCP
uv run python -m api                                  # API : http://127.0.0.1:8000/docs
uv run streamlit run app.py --server.port 8502        # interface : http://127.0.0.1:8502
```

Comptes de démonstration : `tech.moteurs`, `tech.pompes`, `responsable`, avec les mots de passe du `.env`.
Tests rapides : `uv run pytest -m "not modele"`. Contrôle avant démonstration : `uv run python scripts/verifier_demo.py`.

Suivi des résultats dans MLflow (local, hors de l'image Docker ; résultats importés après coup, sans recalcul) :

```bash
uv sync --group mlflow
uv run --group mlflow python scripts/mlflow_resultats.py
uv run --group mlflow mlflow ui --backend-store-uri sqlite:///.cache/mlflow/mlflow.db --port 5000
```

## 5. Livrables

| Réf. | Livrable | État | Fichier |
|---|---|---|---|
| L1.1 | Note de cadrage et architecture | fait | [docs/cadrage.md](docs/cadrage.md) |
| L1.2 | Pipeline d'ingestion documentaire | fait | [rag/extraction.py](rag/extraction.py), [indexer_tout.py](indexer_tout.py) |
| L1.3 | Index Qdrant et métadonnées | fait, avec PGVector au lieu de Qdrant | [rag/recherche.py](rag/recherche.py), [data/corpus/documents.json](data/corpus/documents.json) |
| L1.4 | API FastAPI et chaîne RAG | fait | [api/main.py](api/main.py), [rag/agent.py](rag/agent.py) |
| L1.5 | Interface de démonstration Streamlit | fait | [app.py](app.py) |
| L1.6 | Rapport de tests documentaires et d'accès | fait | [docs/tests_etape1.md](docs/tests_etape1.md) |
| L2.1 | Module d'analyse d'images avec VLM | fait, avec un modèle de 2 B | [rag/photo.py](rag/photo.py), [docs/tests_etape2.md](docs/tests_etape2.md) |
| L2.2 | Pipeline RAG multimodal | fait | [rag/recherche.py](rag/recherche.py), [rag/sortie.py](rag/sortie.py) |
| L2.3 | Jeu de données d'adaptation | fait, relu sur un échantillon | [docs/jeu_de_donnees.md](docs/jeu_de_donnees.md) |
| L2.4 | Reranker adapté et versionné | fait | [rag/reranker.py](rag/reranker.py), [notebooks/04_reranker_colab.ipynb](notebooks/04_reranker_colab.ipynb) |
| L2.5 | Rapport comparatif des métriques | fait | [docs/rapport_reranker.md](docs/rapport_reranker.md) |
| L2.6 | Application V2 texte + photographie | fait | [docs/tests_etape2.md](docs/tests_etape2.md) |
| L3.1 | Workflow LangGraph documenté | fait | [docs/workflow.md](docs/workflow.md) |
| L3.2 | Serveur MCP de démonstration | fait | [docs/mcp.md](docs/mcp.md) |
| L3.3 | Client MCP intégré | fait | [rag/client_mcp.py](rag/client_mcp.py) |
| L3.4 | Génération de brouillons de tickets | fait | [rag/graphe.py](rag/graphe.py) |
| L3.5 | Validation humaine et contrôles d'accès | fait | [api/approbation.py](api/approbation.py), [docs/tests_etape3.md](docs/tests_etape3.md) |
| L3.6 | Démonstration de bout en bout | fait | [docs/tests_etape3.md](docs/tests_etape3.md) |
| L4.1 | Bot Telegram ou Discord opérationnel | fait (Telegram) | [docs/bot_telegram.md](docs/bot_telegram.md) |
| L4.2 | Backend intégré avec gestion des identités | fait | [api/liaisons.py](api/liaisons.py) |
| L4.3 | Docker Compose et guide d'installation | fait | [docker-compose.yml](docker-compose.yml), [docs/installation.md](docs/installation.md) |
| L4.4 | Tests automatisés et scénarios de sécurité | fait | [.github/workflows/tests.yml](.github/workflows/tests.yml), [docs/securite.md](docs/securite.md) |
| L4.5 | Rapport d'évaluation et de performances | fait | [docs/rapport_evaluation.md](docs/rapport_evaluation.md) |
| L4.6 | Documentation utilisateur et technique | terminé | [docs/guide_utilisateur.md](docs/guide_utilisateur.md), ce README, [NOTE_TECHNIQUE.md](NOTE_TECHNIQUE.md), [docs/details_techniques.md](docs/details_techniques.md) |
| L4.7 | Démonstration et soutenance finale | démonstration préparée, soutenance à venir | [docs/demonstration.md](docs/demonstration.md), [scripts/verifier_demo.py](scripts/verifier_demo.py) |

Écarts avec le cahier des charges, exigence par exigence : [docs/conformite.md](docs/conformite.md).

## 6. Résultats et limites

Tous les résultats sont jugés par programme ; aucune relecture humaine n'a encore été faite.

| Mesure | Résultat | Source |
|---|---|---|
| **46 scénarios nouveaux** (figures, sources contradictoires, injections, règles), attentes écrites avant le passage | **41 justes**, 2 partiels, 3 faux (89 %) ; 0 fuite, 0 ticket sans approbation | [rapport](docs/rapport_evaluation.md#8-tâche-4--second-passage-et-scénarios-complémentaires) |
| 161 scénarios, premier passage (avant corrections) | 147 justes, 7 partiels, 7 faux (91 %) | [rapport](docs/rapport_evaluation.md#3-résultats) |
| Recherche : bonne page dans les 5 premiers résultats (Recall@5), 60 questions | 1,00 ; nDCG@5 0,949 | [rapport](docs/rapport_evaluation.md#9-mesures-de-la-section-10-du-cahier-des-charges) |
| Reranker adapté, nDCG@5 sur le test fictif | 0,829 (sans reranker : 0,743) | [rapport du reranker](docs/rapport_reranker.md) |
| Photos : réponse juste avec la photo / sans la photo | 16 sur 16 / 4 sur 16 | [rapport](docs/rapport_evaluation.md#multimodal-contre-texte-seul) |
| Temps médian, toutes demandes | 12 s ; photos : environ 100 s | [rapport](docs/rapport_evaluation.md#8-tâche-4--second-passage-et-scénarios-complémentaires) |
| **Objectif p95 < 30 s** pour les demandes simples | **non atteint** : 55 s (scénarios nouveaux), 116 s (second passage) | [rapport](docs/rapport_evaluation.md#latence-des-demandes-simples-objectif-p95--30-s) |

Limites principales : un petit modèle (2 B) sur processeur, donc des réponses lentes et parfois fausses (par
exemple une pression d'essai inventée dans un scénario nouveau) ; des contradictions entre deux documents
différents non détectées ; des photos simulées seulement. Usages autorisés et interdits :
**[docs/fiche_limites.md](docs/fiche_limites.md)**.

Pour aller plus loin : [NOTE_TECHNIQUE.md](NOTE_TECHNIQUE.md) (choix, limites, améliorations) et
[docs/details_techniques.md](docs/details_techniques.md) (détails par étape, mesures, toutes les captures).
