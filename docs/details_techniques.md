# MaintiDoc — détails techniques

Ce fichier réunit le détail qui était dans le README : avancement par étape, architecture détaillée, corpus, droits,
API, photo, reranker, MCP, workflow, bot, évaluation, mesures et captures. Le README garde l'essentiel.
Les choix, les limites et les améliorations sont dans [NOTE_TECHNIQUE.md](../NOTE_TECHNIQUE.md), sans copie ici.

## Sommaire

- [Présentation détaillée](#présentation-détaillée)
- [Avancement](#avancement)
- [Architecture](#architecture)
- [Installation depuis une machine vide](#installation-depuis-une-machine-vide)
- [Manuels utilisés](#manuels-utilisés)
- [Corpus : 32 documents (5 réels, 27 fictifs)](#corpus--32-documents-5-réels-27-fictifs)
- [Métadonnées et droits d'accès](#métadonnées-et-droits-daccès)
- [API FastAPI et authentification](#api-fastapi-et-authentification)
- [Photo et réponses structurées](#photo-et-réponses-structurées)
- [Jeu de données du reranker](#jeu-de-données-du-reranker)
- [Entraîner le reranker sur Colab](#entraîner-le-reranker-sur-colab)
- [Reranker](#reranker)
- [Serveur MCP de démonstration](#serveur-mcp-de-démonstration)
- [Workflow LangGraph](#workflow-langgraph)
- [Validation humaine et démonstration](#validation-humaine-et-démonstration)
- [Bot Telegram](#bot-telegram)
- [Évaluation et sécurité](#évaluation-et-sécurité)
- [Docker Compose et intégration continue](#docker-compose-et-intégration-continue)
- [Utilisation](#utilisation)
- [Extraction des figures](#extraction-des-figures)
- [Plusieurs manuels](#plusieurs-manuels)
- [Résultats de l'étape 1](#résultats-de-létape-1)
- [Livrer la base vectorielle](#livrer-la-base-vectorielle)
- [Captures de l'application](#captures-de-lapplication)

## Présentation détaillée

MaintiDoc aide un technicien de maintenance à trouver vite une information fiable dans des manuels PDF de moteurs
et de pompes, en français, alors que les manuels sont en anglais. Il exploite le **texte**, les **tableaux** et les
**figures** de **32 documents** (5 réels, 27 fictifs, dont une référence en deux versions), et répond toujours avec
**le manuel et la page** (`[MN403, p. 9]`, `[MTR205 v2, p. 2]`) et l'extrait utilisé. Une **photo** peut être
jointe à une question (voyants d'un panneau) : MaintiDoc dit ce qu'il voit, ce que dit le manuel et ce qui manque,
ou pose une question précise. Chaque réponse de l'API a aussi une sortie structurée validée par le code.

Une question passe par un agent LangChain (modèle local `qwen3-vl:2b-instruct` via Ollama) qui choisit un outil
de recherche dans PGVector ; le code contrôle la réponse (valeurs, citations, recopies) et prend le relais si
besoin. Chaque utilisateur se connecte à une **API FastAPI** (jeton JWT) ; son profil (technicien moteurs,
technicien pompes, responsable) limite, dans chaque requête SQL, les documents qu'il peut voir. L'interface
**Streamlit** n'appelle que l'API. Tout tourne en local sur un PC de 8 Go sans GPU.

## Avancement

Note de cadrage (livrable L1.1) : [docs/cadrage.md](cadrage.md) (objectifs, périmètre, architecture
existante et cible, flux de données, choix techniques, risques, planning). Rapport de tests (livrable L1.6) :
[docs/tests_etape1.md](tests_etape1.md).

| Livrable | Contenu | Fichier | État |
|---|---|---|---|
| L1.1 | Cadrage et architecture | [docs/cadrage.md](cadrage.md) | terminé |
| L1.2 | Pipeline d'ingestion | `rag/extraction.py`, `rag/depannage.py`, `rag/indexation.py`, `indexer_tout.py` ; corpus : `scripts/generer_corpus.py`, `data/corpus/` | terminé : 32 documents |
| L1.3 | Index et métadonnées (PGVector au lieu de Qdrant) | `rag/documents.py`, `rag/recherche.py`, `rag/acces.py`, `docker-compose.yml` | terminé |
| L1.4 | API FastAPI et chaîne RAG | `api/`, `rag/agent.py` | terminé |
| L1.5 | Interface Streamlit | `app.py` (client de l'API) | terminé |
| L1.6 | Rapport de tests documentaires et d'accès | [docs/tests_etape1.md](tests_etape1.md), `tests/` | terminé |
| L2.1 | Module d'analyse d'images avec VLM (qwen3-vl:2b-instruct, OCR, contrôle de netteté) | `rag/photo.py`, `prompts/`, `tests/test_photo*.py`, [docs/tests_etape2.md](tests_etape2.md) | terminé : voir [Photo et réponses structurées](#photo-et-réponses-structurées) |
| L2.2 | Pipeline RAG multimodal (texte, tableaux, figures CLIP, photo ; sortie structurée Pydantic) | `rag/recherche.py`, `rag/agent.py`, `rag/sortie.py`, `rag/reranker.py` | terminé |
| L2.3 | Jeu de données d'adaptation (1 101 exemples des documents fictifs, relu sur un échantillon de 100) | `data/reranker/`, `scripts/jeu_reranker.py`, `tests/test_reranker.py`, [docs/jeu_de_donnees.md](jeu_de_donnees.md) | terminé : voir [Jeu de données du reranker](#jeu-de-données-du-reranker) |
| L2.4 | Reranker adapté et versionné (entraîné sur Colab, révision du modèle de départ, versions et empreintes notées) | [notebooks/04_reranker_colab.ipynb](../notebooks/04_reranker_colab.ipynb), `rag/reranker.py`, poids dans `.cache/reranker/` (hors git) | terminé : voir [Reranker](#reranker) |
| L2.5 | Rapport comparatif des métriques (sans reranker, d'origine, adapté ; vrais manuels ; réponses finales) | [docs/rapport_reranker.md](rapport_reranker.md), [docs/resultats_reranker.json](resultats_reranker.json), `scripts/reranker_reels.py` | terminé |
| L2.6 | Application V2 texte + photographie (API et Streamlit) | `api/`, `app.py`, [docs/tests_etape2.md](tests_etape2.md) | terminé : un voyant écrit ou photographié reçoit la même réponse exacte |
| L3.1 | Workflow LangGraph documenté | `rag/graphe.py`, [docs/workflow.md](workflow.md) | terminé : voir [Workflow LangGraph](#workflow-langgraph) |
| L3.2 | Serveur MCP de démonstration | `mcp_maintenance/`, `api/approbation.py`, `tests/test_mcp.py`, [docs/mcp.md](mcp.md) | terminé : voir [Serveur MCP](#serveur-mcp-de-démonstration) |
| L3.3 | Client MCP intégré | `rag/client_mcp.py`, `tests/test_graphe.py` | terminé : identité de l'utilisateur connecté, serveur arrêté géré |
| L3.4 | Génération de brouillons de tickets | `rag/graphe.py`, `rag/sortie.py`, `rag/affichage.py` | terminé : brouillon construit par le code, doublon signalé |
| L3.5 | Validation humaine et contrôles d'accès | routes `/brouillons/…` (`api/main.py`), `app.py`, `api/revocations.py`, `tests/test_validation.py`, `tests/test_interface_brouillon.py` | terminé : voir [Validation humaine](#validation-humaine-et-démonstration) |
| L3.6 | Démonstration de bout en bout | `scripts/demo_etape3.py`, [docs/tests_etape3.md](tests_etape3.md) | terminé : captures 18 à 20 |
| L4.1 | Bot Telegram ou Discord opérationnel | `bot_telegram/`, `tests/test_bot_telegram.py`, [docs/bot_telegram.md](bot_telegram.md) | terminé (bot Telegram) : voir [Bot Telegram](#bot-telegram) ; essai réel sur téléphone réussi |
| L4.2 | Backend intégré avec gestion des identités | `api/liaisons.py`, routes `/telegram/…`, `/bot/…` (`api/main.py`), `app.py` | réalisé : liaison par code à usage unique, droits vérifiés par l'API à chaque demande |
| L4.3 | Docker Compose et guide d'installation | `Dockerfile`, `docker-compose.yml`, `.dockerignore`, [docs/installation.md](installation.md) | terminé : voir [Docker Compose et intégration continue](#docker-compose-et-intégration-continue) |
| L4.4 | Tests automatisés et scénarios de sécurité | `.github/workflows/tests.yml`, `tests/`, `evaluation/scenarios.json`, `evaluation/scenarios_complementaires.json`, `scripts/evaluer.py`, [docs/securite.md](securite.md) | terminé : intégration continue, 161 + 46 scénarios de bout en bout, dont 32 de sécurité et 12 injections (texte, OCR, MCP) ; 2 failles trouvées et corrigées avec un test |
| L4.5 | Rapport d'évaluation et de performances | [docs/rapport_evaluation.md](rapport_evaluation.md), `evaluation/resultats*.json`, `evaluation/mesures_recherche.json`, [docs/conformite.md](conformite.md), [docs/fiche_limites.md](fiche_limites.md) | terminé : 1er passage 147 / 7 / 7 sur 161 ; scénarios complémentaires 41 / 2 / 3 sur 46 ; Recall@5 1,00 ; p95 des demandes simples 55 s, objectif 30 s non atteint ; relecture humaine non faite |
| L4.6 | Documentation utilisateur et technique | [docs/guide_utilisateur.md](guide_utilisateur.md), [README](../README.md), [NOTE_TECHNIQUE.md](../NOTE_TECHNIQUE.md), ce fichier | terminé |
| L4.7 | Démonstration et soutenance finale | [docs/demonstration.md](demonstration.md), `scripts/verifier_demo.py` | démonstration préparée, soutenance à venir |

| Étape | Contenu | État |
|---|---|---|
| Activité Classroom, partie 1 | RAG agentique multimodal | **terminée, avec limites connues** |
| Étape 1 de la feuille de route | Corpus de 30 à 50 documents, droits d'accès, API FastAPI, tests d'accès | **terminée** : corpus (32 documents), métadonnées, droits d'accès, API FastAPI avec authentification (L1.4), tests |
| Étape 2 | Photo, sorties structurées, adaptation d'un petit reranker multilingue (modèle de vision inchangé) | **terminée, avec limites connues** (tag `etape-2`) : photo et réponses structurées, voyant ou code demandé par écrit, jeu de données, reranker entraîné sur Colab et intégré, rapport comparatif ; bilan et limites : [docs/tests_etape2.md](tests_etape2.md#6-bilan-de-létape-2-et-limites) |
| Étape 3 | LangGraph et MCP | **terminée, avec limites connues** (tag `etape-3`) : serveur MCP, workflow LangGraph, client MCP, brouillons de tickets, validation humaine, démonstration de bout en bout ; bilan et limites (dont données de maintenance fictives et secret d'approbation partagé avec le serveur MCP) : [docs/tests_etape3.md](tests_etape3.md#5-bilan-de-létape-3-et-limites) |
| Étape 4 | Clients, sécurité, déploiement | **en cours** : bot Telegram relié à l'API avec gestion des identités (L4.1, L4.2), Docker Compose et guide d'installation (L4.3), intégration continue et scénarios de sécurité (L4.4), rapport d'évaluation (L4.5), guide utilisateur (L4.6 terminé), résultats importés après coup dans MLflow ; L4.7 : démonstration préparée, soutenance à venir |

**Activité Classroom de la partie 1 : terminée, avec limites connues.** Les 6 points de l'énoncé sont réalisés et
vérifiés dans le code, la base et l'application (tableau ci-dessous). La limite principale est la fiabilité des
réponses rédigées par un modèle de 2 milliards de paramètres sur un PC sans GPU : sur les 24 questions de test,
16 justes, 4 partielles, 4 fausses ; sur 8 questions inédites, 4 justes, 1 partielle, 3 fausses (voir
[Résultats](#assistant-de-technicien--résultats) et la [note technique](../NOTE_TECHNIQUE.md)). **L'étape 1 de la
feuille de route est terminée** : corpus (32 documents), métadonnées, droits d'accès et leurs tests
([Métadonnées et droits d'accès](#métadonnées-et-droits-daccès)), puis API FastAPI avec authentification par jeton
JWT ; l'interface Streamlit n'appelle plus que l'API ([API FastAPI et authentification](#api-fastapi-et-authentification)).

### Énoncé → réalisation → fichier

| Énoncé | Réalisation | Fichier |
|---|---|---|
| Document avec texte, images et tableaux | 32 documents, 187 pages : 4 manuels réels de maintenance, l'article *Attention*, 27 documents fictifs. Texte par page, tableaux en Markdown, images et figures vectorielles extraites en PNG, OCR des images riches en texte, tableaux de dépannage. Base (lue le 26/12/2026) : 278 passages, 154 tableaux, 52 figures décrites et 29 extraits OCR, 163 lignes de dépannage | `rag/extraction.py`, `rag/depannage.py`, `indexer_tout.py` |
| LlamaIndex, embeddings open source, PGVector | `PyMuPDFReader` et `SentenceSplitter` de LlamaIndex ; embeddings `nomic-embed-text` (Ollama) ; `PGVectorStore` dans PostgreSQL 16 (Docker), table `data_chunks` (676 lignes) ; recherche hybride vecteurs + plein texte, filtrée par profil | `rag/indexation.py`, `rag/modeles.py`, `rag/recherche.py`, `docker-compose.yml` |
| CLIP et descriptions d'images indexées | CLIP `ViT-B-32` (open_clip) : 52 images dans `data_images_clip`, recherche par photo ; chaque figure décrite en français par `qwen3-vl:2b-instruct` et indexée avec sa légende (52 nœuds `image`, plus 29 extraits OCR) | `rag/modeles.py`, `rag/indexation.py`, `rag/recherche.py` |
| RAG avec Qwen via Ollama | `qwen3-vl:2b-instruct` via Ollama (`ChatOllama`) : rédaction à partir des extraits, citations `[manuel, p. N]`, garde-fou sur les valeurs ; mode « RAG classique » disponible | `rag/agent.py` (`repondre_rag`), `rag/garde_fou.py` |
| Streamlit : chargement du PDF, questions et réponses | Connexion ; Paramètres : « Ajouter un document (PDF) » puis « Indexer ce document » (compte responsable) ; conversation avec sources, figures et durées ; recherche par image ; tout passe par l'API | `app.py`, `api/`, captures 04 à 13 |
| Agent LangChain : choix d'outils, interrogation de l'index, contexte | `create_agent` : le modèle choisit 1 outil sur 4 (`chercher_panne`, `chercher_valeur`, `chercher_procedure`, `chercher_figure`), chacun interroge l'index PGVector ; mémoire par conversation (`InMemorySaver`), anciens appels d'outils retirés pour tenir dans 4 096 tokens ; secours par le code si le choix manque ou est incohérent | `rag/agent.py` (`AgentMaintiDoc`) |

Dernières évolutions : l'agent LangChain choisit l'outil, le routage par le code sert de **secours** (sur
32 questions : agent seul 20 fois, secours 6 fois, code avant l'agent 6 fois). Une question hors sujet est refusée
sans appeler le modèle. Le dépannage est traduit par `opus-mt-en-fr` à l'indexation, le texte du manuel toujours
affiché dessous ; les consignes de sécurité ont été relues à la main (`rag/traductions_relues.json`). Une figure
douteuse est proposée parmi 2 ou 3 candidates.

## Architecture

```
Streamlit (page de connexion) ──HTTP + jeton JWT──► API FastAPI (api/, 127.0.0.1:8000)
                                                      │  profil lu dans le jeton vérifié
                                                      ▼
                                                    RAG (rag/) : recherche, agent, PDF et figures autorisés

PDF ──► Extraction (LlamaIndex + PyMuPDF)
          ├─ texte    ──► chunks (SentenceSplitter) ──┐
          ├─ tableaux ──► Markdown ───────────────────┤   « search_document: »
          └─ images   ──► description qwen3-vl ───────┼─► nomic-embed-text ─► PGVector « chunks » (768)
                      ├──► OCR RapidOCR (≥ 40 mots) ──┘                       + index plein texte (GIN)
                      └──► CLIP ViT-B-32 ───────────────────────────────────► PGVector « images_clip » (512)
          (chaque ligne porte la source et les métadonnées de documents.json, dont allowed_groups)

          └─ tableaux de dépannage (Markdown + OCR) ──► nœuds « depannage » (lignes traduites, consigne)

Profil (du jeton) ──► filtre SQL sur allowed_groups dans chaque recherche (rag/acces.py) ; sans profil : aucun résultat

Question (+ photo) ──► traduction + glossaire FR→EN ──► code : photo (CLIP), équipement à préciser,
                   (manuel nommé ou choisi : filtre)        hors sujet (pertinence) ──► « Je ne trouve pas… »
                                     │
                                     ▼
                   agent LangChain (qwen3-vl:2b-instruct, 1 appel d'outil, mémoire)
                     ├─ chercher_panne     (return_direct) : lignes de dépannage + texte du manuel + consigne
                     ├─ chercher_figure    (return_direct) : « Voici <titre court> » ou 2-3 candidates
                     └─ chercher_valeur / chercher_procedure : recherche hybride (plusieurs formulations, RRF)
                                       └──► rédaction ──► contrôles : répétitions, citations, garde-fou
                   secours (routage par mots-clés) : aucun outil, outil incohérent, résultat vide, erreur
```

| Rôle | Outil |
|---|---|
| Extraction PDF | LlamaIndex (`PyMuPDFReader`) + PyMuPDF (images, figures vectorielles, tableaux) |
| Embeddings texte | `nomic-embed-text` via Ollama |
| Embeddings image | CLIP `ViT-B-32` (open_clip, `laion2b_s34b_b79k`) |
| Descriptions d'images | `qwen3-vl:2b-instruct` via Ollama (`OLLAMA_LLM`) |
| Base vectorielle | PostgreSQL 16 + PGVector (Docker), recherche plein texte PostgreSQL |
| OCR des images | RapidOCR (`rapidocr_onnxruntime`, ONNX sur CPU) |
| LLM de rédaction | `qwen3-vl:2b-instruct` via Ollama (`OLLAMA_LLM_TEXTE`), température 0 ; comparé à `qwen2.5:3b` et `qwen3:4b-instruct` |
| Agent | LangChain `create_agent` (4 outils, un appel, mémoire `InMemorySaver`) ; secours : routage par le code |
| Traduction du dépannage | `Helsinki-NLP/opus-mt-en-fr` (transformers, CPU), une fois à l'indexation, avec le glossaire |
| API | FastAPI + uvicorn, jetons JWT (PyJWT, HS256), mots de passe hachés (bcrypt) |
| Interface | Streamlit, cliente de l'API (httpx) |

## Installation depuis une machine vide

Guide pas à pas pour Windows (prérequis, `.env`, modèles, indexation, lancement avec et sans Docker, arrêt,
sauvegarde, erreurs fréquentes) : **[docs/installation.md](installation.md)**. Résumé ci-dessous.

Prérequis : Git, [uv](https://docs.astral.sh/uv/), Docker Desktop et [Ollama](https://ollama.com). 8 Go de RAM
suffisent ; pas de GPU.

**1. Code, modèles, base et dépendances**

```bash
git clone https://github.com/hejury/MaintiDoc_RAG_Agentique.git
cd MaintiDoc_RAG_Agentique
ollama pull qwen3-vl:2b-instruct
ollama pull nomic-embed-text
docker compose up -d pgvector              # PostgreSQL 16 + PGVector sur 127.0.0.1:5434
uv sync                                    # environnement Python (.venv) et dépendances
```

**2. Fichier `.env`** (jamais versionné)

```bash
copy .env.example .env                     # Windows ; « cp » sous Linux ou macOS
uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Coller la valeur affichée dans `MAINTIDOC_JWT_SECRET`, puis choisir les trois mots de passe `MAINTIDOC_MDP_MOTEURS`,
`MAINTIDOC_MDP_POMPES` et `MAINTIDOC_MDP_RESPONSABLE` (8 à 72 caractères). Sans secret, l'API ne démarre pas.

**3. Base vectorielle** : l'une des deux façons.
- Restaurer la base remise séparément (voir [Livrer la base vectorielle](#livrer-la-base-vectorielle)) :
  `docker exec -i rag-pgvector psql -U rag -d ragdb < ragdb_manuels.sql`
- Ou indexer : placer les 4 manuels réels dans `data/pdf/` ([liens](#manuels-utilisés)) ; les 27 documents fictifs
  et l'article *Attention* sont déjà dans le dépôt. Puis `uv run python indexer_tout.py` : environ une heure ;
  les descriptions des figures sont relues dans `data/descriptions.json`.

**4. Lancer les services** (un terminal chacun ; `MAINTIDOC_APPROVAL_SECRET` dans `.env`, lu par l'API et le
serveur MCP ; pour le bot, `MAINTIDOC_TELEGRAM_TOKEN` et `MAINTIDOC_BOT_SECRET`, lu par l'API et le bot)

```bash
uv run python -m mcp_maintenance.donnees              # une fois : données fictives de maintenance
uv run python -m mcp_maintenance                      # serveur MCP : http://127.0.0.1:8765/mcp
uv run python -m api                                  # API : http://127.0.0.1:8000 (documentation : /docs)
uv run streamlit run app.py --server.port 8502        # interface : http://127.0.0.1:8502
uv run python -m bot_telegram                         # bot Telegram, long polling (facultatif ; --verifier : getMe)
```

Se connecter avec `tech.moteurs`, `tech.pompes` ou `responsable` et le mot de passe choisi dans `.env`. Sans le
serveur MCP, les réponses des manuels restent disponibles (« Historique indisponible »).

**5. Tests** (base et Ollama démarrés ; voir [docs/tests_etape1.md](tests_etape1.md))

```bash
uv run pytest -m "not modele"              # tests rapides : 342 tests, environ 5 min, aucun appel au modèle de rédaction (reranker désactivé)
uv run pytest -m modele                    # tests longs : 3 questions à travers l'API (3 min) et 12 photos (environ 25 min)
```

Pour les captures et le test de l'interface : `uv run playwright install chromium`, puis
`uv run python scripts/captures.py` ; démonstration de l'étape 3 : `uv run python scripts/demo_etape3.py`.

## Manuels utilisés

Seul l'article *Attention Is All You Need* est versionné. Les manuels ne le sont pas (`.gitignore`) : téléchargez-les
et placez-les dans `data/pdf/`.

| Manuel | Lien |
|---|---|
| MN403 | https://www.baldor.com/mvc/DownloadCenter/Files/MN403 |
| MN408 | https://www.baldor.com/mvc/DownloadCenter/Files/MN408 |
| MN414 | https://www.baldor.com/mvc/DownloadCenter/Files/MN414 |
| f00637 | https://www.pentair.com/content/dam/extranet/web/nam/berkeley/manuals/f00637-frame-mounted-centrfugal-pump-iom.pdf |

Les images extraites de ces manuels (`data/images/MN*`, `data/images/f00637*`) ne sont pas versionnées non plus :
elles sont recréées à l'extraction. Les 27 documents fictifs, eux, sont versionnés (voir [Corpus](#corpus--32-documents-5-réels-27-fictifs)).

## Corpus : 32 documents (5 réels, 27 fictifs)

Étape 1 de la feuille de route, tâche 3 : passer de 5 à au moins 30 documents. 27 PDF techniques **fictifs** ont
été générés : 13 moteurs (MTR201 à MTR213, dont MTR205 en deux versions) et 13 pompes (PMP301 à PMP313), en anglais
comme les manuels réels, de 2 à 3 pages, avec des fabricants inventés. Chaque page porte « Fictional document - for
educational use », la référence, la version et le numéro de page.

Contenu de chaque document : caractéristiques, plan d'entretien, procédure, consigne de sécurité, voyants et codes
d'alarme (le voyant orange n'a pas le même sens d'un modèle à l'autre), tableau de dépannage de même structure que
les manuels réels (Symptom / Possible Causes / Possible Solutions, symptôme en cellule fusionnée). 8 figures au
total : 6 panneaux de commande avec voyants, un schéma de boîte à bornes, un schéma d'installation. Les modèles se
ressemblent, avec des valeurs différentes ; **MTR205 v2 contredit MTR205 v1** (regraissage toutes les 2000 h au lieu
de 3000 h).

Toutes les valeurs viennent d'un seul fichier, [`data/corpus/fiches.json`](../data/corpus/fiches.json), qui sert aussi
aux questions de test (`tests_questions.py`, série `--corpus`) et servira au jeu de données du reranker.

```bash
uv run python scripts/generer_corpus.py      # écrit data/pdf/MTR2xx_vN.pdf et data/pdf/PMP3xx_v1.pdf
uv run python indexer_tout.py                # n'indexe que les PDF pas encore indexés
```

Les PDF fictifs et leurs images extraites (`data/images/MTR*`, `data/images/PMP*`) sont versionnés ; les manuels
réels ne le sont pas.

| Référence | Famille | Version | Pages | Réel ou fictif |
|---|---|---|---|---|
| MN403 | moteur immergeable (Baldor / ABB) | – | 20 | réel (non versionné, sauf Attention) |
| MN408 | moteur AC (Baldor / ABB) | – | 36 | réel (non versionné, sauf Attention) |
| MN414 | moteur submersible (Baldor / ABB) | – | 16 | réel (non versionné, sauf Attention) |
| f00637 | pompe centrifuge (Pentair Berkeley) | – | 32 | réel (non versionné, sauf Attention) |
| Attention | article (document de départ) | – | 11 | réel (non versionné, sauf Attention) |
| MTR201 | moteur (Velmora Drives) (1 figure) | v1 | 3 | fictif |
| MTR202 | moteur (Tarvik Electric Machines) | v1 | 3 | fictif |
| MTR203 | moteur (Velmora Drives) | v1 | 3 | fictif |
| MTR204 | moteur (Tarvik Electric Machines) (1 figure) | v1 | 3 | fictif |
| MTR205 | moteur (Velmora Drives) | v1 | 3 | fictif |
| MTR205 | moteur (Velmora Drives) | v2 | 3 | fictif |
| MTR206 | moteur (Tarvik Electric Machines) | v1 | 3 | fictif |
| MTR207 | moteur (Velmora Drives) (1 figure) | v1 | 3 | fictif |
| MTR208 | moteur (Tarvik Electric Machines) | v1 | 3 | fictif |
| MTR209 | moteur (Velmora Drives) | v1 | 3 | fictif |
| MTR210 | moteur (Tarvik Electric Machines) (1 figure) | v1 | 3 | fictif |
| MTR211 | moteur (Velmora Drives) | v1 | 3 | fictif |
| MTR212 | moteur (Tarvik Electric Machines) | v1 | 3 | fictif |
| MTR213 | moteur (Velmora Drives) | v1 | 3 | fictif |
| PMP301 | pompe (Hydronel Pump Works) (1 figure) | v1 | 3 | fictif |
| PMP302 | pompe (Corvane Fluid Systems) | v1 | 2 | fictif |
| PMP303 | pompe (Hydronel Pump Works) | v1 | 2 | fictif |
| PMP304 | pompe (Corvane Fluid Systems) | v1 | 2 | fictif |
| PMP305 | pompe (Hydronel Pump Works) (1 figure) | v1 | 3 | fictif |
| PMP306 | pompe (Corvane Fluid Systems) | v1 | 2 | fictif |
| PMP307 | pompe (Hydronel Pump Works) | v1 | 2 | fictif |
| PMP308 | pompe (Corvane Fluid Systems) | v1 | 2 | fictif |
| PMP309 | pompe (Hydronel Pump Works) (1 figure) | v1 | 3 | fictif |
| PMP310 | pompe (Corvane Fluid Systems) | v1 | 2 | fictif |
| PMP311 | pompe (Hydronel Pump Works) | v1 | 2 | fictif |
| PMP312 | pompe (Corvane Fluid Systems) (1 figure) | v1 | 3 | fictif |
| PMP313 | pompe (Hydronel Pump Works) | v1 | 2 | fictif |

Vérifications : 6 PDF regardés en image (rien de coupé, tableaux et légendes lisibles) ; `test_extraction.py` trouve
les 135 tableaux et les 8 figures, toutes avec leur légende ; les lignes de dépannage lues dans les 27 PDF sont
identiques à celles de `fiches.json`. Indexation des 27 nouveaux PDF seuls, en arrière-plan, les 5 anciens ignorés :
**1502 s (25 min)**, dont 20 s environ par PDF sans figure et 125 à 171 s par PDF avec figure (description de
l'image par le modèle de vision). La base a été sauvegardée avant (`.cache/ragdb_avant_corpus.sql`, non versionné).

![Liste des documents](captures/09_documents.png)

*Paramètres de l'application (profil responsable) : les 32 documents indexés. Les deux versions de MTR205 sont nommées « MTR205 v1 » et « MTR205 v2 » (voir [Métadonnées et droits d'accès](#métadonnées-et-droits-daccès)).*

### Contrôle après l'ajout du corpus

10 questions sur les nouveaux documents, écrites à partir de `fiches.json` (réponse et preuve lues dans le fichier,
page retrouvée dans le PDF). Rang du bon extrait sans LLM (`scripts/rangs.py`, question française telle quelle,
50 premiers résultats), avant et après l'indexation, sans aucun réglage de la recherche ni de l'agent :

| Question | Avant | Après |
|---|---|---|
| 1 graisse 254-286 | 7 | 5 |
| 2 seal carrier | 2 | 1 |
| 3 profondeur d'immersion | 26 | **33** |
| 4 à 8 | 1 | 1 |
| 9 couches du Transformer | 6 | **8** |
| C1 lubrifiant | 3 | **10** |
| C2, C3, C5 | 1 | 1 |
| C4 profondeur, garniture tandem | 2 | **5** |
| C6 têtes d'attention | 6 | 6 |
| K1 regraissage MTR207 | > 50 | 1 |
| K2 graisse MTR211 | > 50 | 1 |
| K3 voyant orange MTR203 | > 50 | 1 |
| K4 voyant orange PMP304 | > 50 | 3 |
| K5 alarme PMP310 | > 50 | 5 |
| K6 pression maximale PMP312 | > 50 | **> 50** |
| K7 bagues d'usure PMP306 | > 50 | **> 50** |
| K8 pompe PMP302 sans débit | > 50 | 2 |
| K9 température ambiante MTR210 | > 50 | **> 50** |
| K10 regraissage MTR205 (v1 / v2) | > 50 | 6 |

**Baisses, signalées sans correction** : quatre anciennes questions descendent (3 : 26 → 33 ; 9 : 6 → 8 ; C1 :
3 → 10 ; C4 : 2 → 5) : les documents fictifs, très proches entre eux, prennent des places dans les résultats.
K6, K7 et K9 restent au-delà de 50 : la valeur est dans le tableau « Table 2-1 Technical Data », qui ne contient pas
la référence du document ; les 27 tableaux de caractéristiques se ressemblent et la recherche ne sait pas lequel
prendre.

**3 questions posées à l'agent** (`tests_questions.py --corpus --ids K3,K6,K10`, résultats dans
`docs/resultats_corpus.json`) :

| # | Réponse | Relu | Durée |
|---|---|---|---|
| K3 | « Le voyant orange allumé indique une phase imbalance supérieure à 5 % détectée [MTR203, p. 2]. » | juste (secours) | 67 s |
| K6 | 25 bar, tiré du code d'alarme P22, avec une explication ajoutée absente du manuel | partiel | 38 s |
| K10 | « … 3000 heures d'exploitation. [MTR205, p. 1] [MTR205, p. 2] » | **faux** (valeur de la v1) | 44 s |

K10 montre un problème nouveau : la v1 et la v2 ont la même citation `[MTR205, p. N]` et le même nom dans la liste
des documents ; ni l'agent ni le technicien ne peuvent savoir de quelle version vient la valeur.

## Métadonnées et droits d'accès

Étape 1, tâche 4. Aucun réglage des seuils ni des prompts du modèle.

### Modèle de métadonnées

Une seule source : [`data/corpus/documents.json`](../data/corpus/documents.json), une fiche par PDF (32). Ses champs
sont copiés sur **chaque ligne** de la base : texte, tableau, figure, dépannage et CLIP (`rag/documents.py`).

| Champ | Exemple | Origine |
|---|---|---|
| `document_id` | `MTR205_v2` | documents.json (aussi écrit dans `ref_doc_id` de LlamaIndex) |
| `titre` | `MTR205 Three-Phase Induction Motor - Installation and Maintenance` | documents.json |
| `version` | `2` (manuels réels : date d'édition, `01/2023`) | documents.json |
| `page` | `2` | extraction |
| `element_id` | `MTR205_v2:p2:tableau:3f2a9c01be` | document, type, page et empreinte du contenu d'origine : stable d'une indexation à l'autre |
| `famille` | `moteur` ou `pompe` (`null` pour l'article *Attention*) | documents.json |
| `modele` | `MTR205`, `Moteur immergeable carcasse 210-449` | documents.json |
| `allowed_groups` | `["moteurs"]`, `["pompes"]`, `[]` | documents.json ; `[]` : visible du seul responsable |

**Contexte en tête du texte indexé** de chaque passage et de chaque tableau (en anglais, comme les manuels) :

```
Reference: PMP312 | Version: 1 | Equipment: pump PMP312 | Section: 2 Technical Data
Table 2-1 Technical Data
|Parameter|Value| …
```

Le titre de section est lu dans la mise en page du PDF (lignes en gras, plus grandes que le texte courant). La ligne
de contexte sert à l'embedding et à la recherche plein texte ; elle est retirée du texte rendu par la recherche :
l'extrait affiché et le texte donné au modèle restent ceux du manuel.

```powershell
docker exec rag-pgvector pg_dump -U rag -d ragdb > .cache/ragdb_avant_metadonnees.sql   # sauvegarde avant
uv run python scripts/metadonnees.py        # métadonnées, contexte, nouveaux embeddings, depuis la base
```

Le script relit la base : il ne refait ni l'extraction, ni l'OCR, ni les descriptions d'images. 728 lignes mises à
jour (676 dans `data_chunks`, 52 dans `data_images_clip`), 432 embeddings de passages et tableaux recalculés en
301 s (307 s en tout). Relancé, il ne recalcule rien. Une nouvelle indexation (`indexer_pdf`) applique les mêmes
règles (`rag.indexation.preparer_noeud`).

### Profils de démonstration

| Profil | Voit | Documents |
|---|---|---|
| Technicien moteurs | groupe `moteurs` | 17 : MN403, MN408, MN414, MTR201 à MTR213, MTR205 v1 et v2 |
| Technicien pompes | groupe `pompes` | 14 : f00637, PMP301 à PMP313 |
| Responsable | tout, y compris les documents sans groupe | 32 (l'article *Attention* n'a pas de groupe) |
| Aucun profil | rien | 0 : « Connectez-vous : sans profil, aucun document n'est accessible. » |

Le profil est celui du compte connecté, lu dans le jeton JWT vérifié par l'API (voir
[API FastAPI et authentification](#api-fastapi-et-authentification)). Se reconnecter avec un autre compte ouvre une
nouvelle conversation ; l'historique ne montre que les conversations du compte connecté.

Le filtre (`rag/acces.py`) est une condition `WHERE` sur `allowed_groups`, placée **dans** chaque requête SQL, avant
le `ORDER BY` de la distance vectorielle ou du `ts_rank` : le classement ne voit que les lignes autorisées. La
recherche vectorielle et CLIP passent donc par une requête SQL écrite dans `rag/recherche.py` (même ordre que
LlamaIndex : les 25 rangs mesurés avant le changement sont identiques). Le filtre couvre :
- la recherche vectorielle, la recherche plein texte, CLIP (texte et photo) et le dépannage ;
- la liste des documents, le message « moteur ou pompe ? » et la référence nommée dans la question ;
- le vocabulaire utilisé par le contrôle de pertinence et l'ouverture des PDF et des images ;
- les caches Streamlit, dont le jeton fait partie de la clé, et la mémoire des conversations, rangée sous
  (profil, utilisateur, conversation).

Un document interdit est traité comme un document qui n'existe pas : il n'est pas reconnu dans la question, il
n'apparaît dans aucun résultat, et son ouverture donne la même erreur `DocumentIntrouvable` qu'un fichier absent.

### Versions

Une référence en plusieurs versions est citée avec sa version, comme dans la liste des documents :
`[MTR205 v2, p. 2]`. Une citation écrite sans version (`[MTR205, p. 2]`) est retirée si elle peut désigner les
deux. Si la question ne précise pas la version et que les deux versions donnent des valeurs différentes, le code
affiche les deux valeurs avec leur source et demande l'édition applicable :

> Le manuel MTR205 existe en 2 versions qui ne donnent pas la même valeur :
> - **MTR205 v1** [MTR205 v1, p. 2] : « Every 3000 operating hours · Regrease each bearing with 10 g … »
> - **MTR205 v2** [MTR205 v2, p. 2] : « Every 2000 operating hours · Regrease each bearing with 10 g … »
>
> Quelle édition s'applique à votre équipement : v1 ou v2 ?

Une valeur différente est détectée quand une même ligne (même texte, aux nombres près) porte des nombres différents
dans les deux versions, et que cette ligne est parmi les plus proches de la question. Si la valeur demandée est la
même dans les deux versions (vitesse nominale, graisse par roulement), il n'y a pas de question. La réponse « v2 »
dans la même conversation donne « 2000 heures d'exploitation », cité `[MTR205 v2, …]`.

### Tests d'accès

```powershell
uv run pytest          # base PGVector et Ollama démarrés ; CLIP est chargé pour deux tests
```

**41 tests passent** (`tests/test_acces.py`, 42 s) sans appeler le modèle de rédaction. Ils couvrent :
- les métadonnées de chaque ligne et l'unicité des `element_id` ;
- chaque profil, et chaque type de recherche (hybride, vectorielle, plein texte, texte, tableau, figure,
  dépannage, CLIP texte et photo) ;
- le filtre avant classement : pour une requête qui vise un moteur, le technicien pompes reçoit quand même 10
  résultats, tous de pompes ;
- le document sans groupe, les documents et images interdits (même erreur qu'un fichier absent), et l'absence
  de profil (aucun résultat, aucun appel au modèle) ;
- les citations avec version et le conflit de versions ;
- la mémoire des conversations, puis les caches et la liste des documents de l'application Streamlit (`AppTest`)
  après plusieurs déconnexions et connexions avec un autre compte (l'application appelle une API de test servie
  en HTTP).

### Rang du bon extrait, avant et après le contexte

`scripts/rangs.py`, profil responsable, question française telle quelle, 50 premiers résultats
(`docs/rangs.json`, clés `acces_avant` et `acces_apres`) :

| Question | Avant | Après |
|---|---|---|
| 1 graisse 254-286 | 5 | 3 |
| 2 seal carrier | 1 | **10** |
| 3 profondeur d'immersion | 33 | **34** |
| 4 à 8 | 1 | 1 |
| 9 couches du Transformer | 8 | **11** |
| C1 lubrifiant | 10 | **21** |
| C2, C3, C5 | 1 | 1 |
| C4 profondeur, garniture tandem | 5 | 2 |
| C6 têtes d'attention | 6 | **7** |
| K1 regraissage MTR207 | 1 | **2** |
| K2, K3 | 1 | 1 |
| K4 voyant orange PMP304 | 3 | 2 |
| K5 alarme PMP310 | 5 | 1 |
| K6 pression maximale PMP312 | > 50 | 12 |
| K7 bagues d'usure PMP306 | > 50 | 25 |
| K8 pompe PMP302 sans débit | 2 | 1 |
| K9 température ambiante MTR210 | > 50 | 6 |
| K10 regraissage MTR205 (v2) | 6 | 4 |

K6, K7 et K9 entrent dans les 50 premiers : le tableau des caractéristiques porte maintenant sa référence. **Baisses,
signalées sans correction** : 2 (1 → 10), C1 (10 → 21), 9 (8 → 11), 3 (33 → 34), C6 (6 → 7), K1 (1 → 2). La
ligne de contexte ajoute à chaque passage les mêmes mots (« Reference », « Version », « Equipment », « Section ») et
le nom de sa section, ce qui rapproche des passages qui ne contiennent pas la réponse.

**K6 et K10 reposées à l'agent** (profil responsable, `docs/resultats_corpus.json`) :

| # | Avant | Après | Relu |
|---|---|---|---|
| K6 | 25 bar via l'alarme P22, explication ajoutée (partiel) | « 25 bar … [PMP312, p. 2] » ; la page 2 dit aussi « maximum operating pressure 25 bar » | juste, phrase maladroite (48 s) |
| K10 | 3000 h, valeur de la v1, citation sans version (faux) | les deux valeurs avec leur source, puis « quelle édition ? » | juste (code, 6 s) |

### Même question, deux profils

« Quel est l'intervalle de regraissage du moteur MTR207 ? »

| Technicien moteurs | Technicien pompes |
|---|---|
| ![Profil moteurs](captures/10_profil_moteurs.png) | ![Profil pompes](captures/10_profil_pompes.png) |

*À gauche : 2500 heures, source [MTR207, p. 2], extrait du tableau 3-1. À droite : MTR207 est interdit au technicien
pompes ; la réponse est celle d'un document qui n'existe pas : « Je ne trouve pas cette information dans les
manuels. » L'historique de chaque profil ne montre que sa propre conversation.*

## API FastAPI et authentification

Livrable L1.4. L'API (`api/`) écoute sur `127.0.0.1:8000` seulement. Elle appelle le RAG (`rag/`) ; l'interface
Streamlit n'appelle que l'API, avec le jeton reçu à la connexion : plus d'accès direct à la base, aux modèles ni
aux fichiers. L'affichage des réponses est inchangé : le bloc de réponse est mis en forme par `rag/affichage.py`
côté API (`affichage_html`) et les figures sont lues par `GET /figures/{element_id}`.

```bash
uv run python -m api                                  # échoue si MAINTIDOC_JWT_SECRET manque dans .env
uv run streamlit run app.py --server.port 8502
```

| Méthode | Route | Rôle | Accès |
|---|---|---|---|
| POST | `/auth/login` | identifiant + mot de passe → jeton JWT (durée limitée) | public ; 401, 429 après 5 échecs en 5 min |
| POST | `/auth/logout` | révoque le jeton | connecté |
| GET | `/health` | état de l'API et de la base, modèles utilisés | public |
| POST | `/questions` | question à l'agent (ou au RAG classique), dans une conversation | connecté ; 503 si une génération est en cours, 504 après 300 s |
| DELETE | `/conversations/{id}` | supprime la conversation et la mémoire de l'agent | propriétaire seulement |
| POST | `/recherche-image` | figures proches d'une photo (CLIP) | connecté ; PNG ou JPEG, 5 Mo |
| GET | `/documents` | documents visibles par le profil | connecté |
| GET | `/documents/{document_id}/pdf` | PDF du document | document visible |
| GET | `/figures/{element_id}` | image d'une figure | figure visible |
| POST | `/documents` | ajout d'un PDF (30 Mo, format vérifié) et indexation en arrière-plan | responsable (403 sinon) |
| GET | `/indexations/{id}` | avancement de l'indexation | responsable qui l'a lancée |

Les entrées et les sorties sont des modèles Pydantic (`api/schemas.py`) ; un champ inconnu, par exemple
`profil`, est refusé (422). Aucune réponse ne contient de chemin de fichier local : une figure est désignée par
son `element_id`, un document par son `document_id`.

**Comptes de démonstration** (mots de passe dans `.env`, jamais dans le dépôt) :

| Identifiant | Profil | Variable du mot de passe |
|---|---|---|
| `tech.moteurs` | Technicien moteurs | `MAINTIDOC_MDP_MOTEURS` |
| `tech.pompes` | Technicien pompes | `MAINTIDOC_MDP_POMPES` |
| `responsable` | Responsable | `MAINTIDOC_MDP_RESPONSABLE` |

**Sécurité.**
- Les mots de passe sont hachés au démarrage (bcrypt) ; seule l'empreinte reste en mémoire.
- Le jeton est signé en HS256 (`MAINTIDOC_JWT_SECRET`, 32 caractères au moins) et dure 60 minutes par défaut
  (`MAINTIDOC_JWT_MINUTES`).
- Le profil vient seulement du jeton vérifié, et il doit encore être celui du compte. Un jeton expiré, modifié,
  signé par un autre secret, « alg: none » ou révoqué est refusé (401).
- Les droits sont ceux de `rag/acces.py`. Une conversation appartient à un seul utilisateur. Un document, une
  figure ou une conversation interdits reçoivent la même réponse 404 qu'un élément inexistant.
- Une seule génération à la fois (PC de 8 Go) : réponse, recherche par image ou indexation.
- Les erreurs sont claires et sans détail interne (500 : « Erreur interne du serveur. »). Le journal note la
  route, le code, la durée et l'identifiant, jamais la question ni la photo ; la photo n'est pas gardée.

**Tests.** `uv run pytest` lance 87 tests (détail et résultats : [docs/tests_etape1.md](tests_etape1.md)) :
- les 41 tests d'accès ;
- 36 tests de l'API (`tests/test_api.py`), avec un faux modèle (vraie recherche filtrée par profil, aucune
  rédaction) :
  - connexion juste et fausse ;
  - jeton absent sur chaque route, expiré ou modifié ;
  - tentative de changer de profil (champ, paramètre, en-tête, jeton re-signé) ;
  - PDF, figure et document interdits, conversation d'un autre utilisateur ;
  - ajout refusé à un technicien, fichiers invalides ou trop grands ;
  - une génération à la fois, délai maximal, erreur interne, journaux ;
- 7 tests sur les réponses qui recopient le manuel (`tests/test_recopie.py`, cas réel ci-dessous) ;
- 3 questions au vrai modèle à travers l'API (`tests/test_api_modele.py`, `uv run pytest -m modele`, environ
  3 min ; `-m "not modele"` les exclut). Ces tests vérifient les droits et la forme de la réponse, pas un texte
  attendu :

| Compte | Question | Réponse réelle (relue) | Durée |
|---|---|---|---|
| tech.moteurs | Quantité d'huile, carcasse 210TY | Table 2-1 et page recopiées par le modèle ; le code écrit la ligne 210TY (2.0 à 2.5 quarts) [MN414, p. 11] | 124 s (chargement compris) |
| tech.moteurs | Le moteur ne démarre pas | lignes de dépannage traduites [MN403, p. 14], [MTR207, p. 3]… et consigne de sécurité | 34 s |
| tech.pompes | Intervalle de regraissage du MTR207 | « Je ne trouve pas cette information dans les manuels. » ; aucune source moteur | 30 s |

![Page de connexion](captures/11_connexion.png)

*Page de connexion : identifiant saisi, mot de passe vide. Le profil n'est plus choisi dans l'interface.*

![Documentation de l'API](captures/12_api_docs.png)

*Documentation interactive de l'API (`/docs`) : routes et modèles Pydantic ; « Authorize » reçoit le jeton.*

![Réponse après connexion](captures/13_reponse_connecte.png)

*Après connexion avec `tech.moteurs` : « Quelle est la puissance nominale du moteur MTR203 ? » reçoit la valeur
(3.0 kW), la source [MTR203, p. 1] et la ligne « Rated power » de la Table 2-1 ; 2 s. Capture refaite le
31 décembre 2026 sur un manuel fictif (l'ancienne montrait une page d'un manuel ABB ; elle reste dans l'historique
Git). Le code retire les blocs recopiés d'un extrait, sauf les étapes d'une procédure (`rag.agent.sans_recopie`) ;
quand il ne reste rien d'utile, il écrit la ligne du tableau qui porte la référence demandée.*

## Photo et réponses structurées

Étape 2, tâche 1 (livrables L2.1, L2.2, L2.6). Rapport de tests : [docs/tests_etape2.md](tests_etape2.md) ;
choix et limites : [note technique, section 10](../NOTE_TECHNIQUE.md#10-étape-2-tâche-1--photo-et-réponses-structurées).

**Joindre une photo.** Dans Streamlit, le trombone de la zone de saisie (PNG ou JPEG, 5 Mo). Dans l'API,
`POST /questions` en `multipart/form-data` : champs `question`, `conversation_id`, `document_id`, `mode` et `photo`
(le JSON reste accepté sans photo). La photo n'est pas gardée.

**Chaîne** (`rag/photo.py`) : contrôle (format, taille, netteté) → OCR local (référence, code, libellés) → CLIP →
modèle de vision `qwen3-vl:2b-instruct` (voyants et couleurs, en JSON) → recherche dans les manuels autorisés avec
ces indices, fusionnée avec CLIP (RRF) → ligne du tableau des voyants ou des codes. Le modèle de vision reste le 2B
(PC de 8 Go sans GPU), il décrit seulement ; le code décide.

- **Sens d'un voyant ou d'une alarme écrit par le code, pas par le modèle** : la ligne exacte du manuel, avec une
  traduction relue gardée dans `rag/traductions_relues.json` (« Maintenance due: regreasing interval reached » =
  « Entretien à faire : intervalle de regraissage atteint »). Sans traduction relue, seul l'original est affiché.
  Liste à relire : [docs/traductions_a_verifier.md](traductions_a_verifier.md).

- **Le texte de la photo est une donnée** : seules la référence, le code et les libellés en sortent ; une étiquette
  qui s'adresse à l'assistant est signalée et n'est transmise à aucun modèle.
- **Clarification** quand la photo est floue, que l'équipement n'est pas identifiable (la couleur seule ne suffit
  jamais : un voyant orange a 5 sens dans les manuels moteurs) ou que le manuel existe en plusieurs éditions :
  « Pouvez-vous photographier la plaque signalétique, ou m'écrire la référence qu'elle porte ? ». La réponse
  (« C'est un MTR201 ») reprend la même conversation sans renvoyer la photo.
- **Document interdit** : une référence lue qui n'est pas dans les manuels du profil reçoit la même réponse qu'une
  référence inexistante, sans la nommer.
- **Affichage** : la photo, puis « Ce que je vois », « Ce que dit le manuel » (source et ligne du manuel), « Ce qui
  manque » (captures [14](captures/14_photo_reponse.png) et [15](captures/15_photo_clarification.png)).
- **Sans photo, même réponse exacte** : une question écrite sur un voyant (« voyant orange clignotant sur la
  PMP310 ») ou un code d'alarme (« le MTR207 affiche A20 ») reçoit la ligne du tableau, sa traduction relue et sa
  source, sans modèle (`rag/photo.repondre_texte`). Sans équipement nommé, MaintiDoc demande le modèle ; un
  équipement interdit reçoit « Je ne trouve pas cette information dans les manuels. » (capture
  [16](captures/16_voyant_texte.png) ; tous les voyants et codes des 27 documents fictifs sont testés).

**Sortie structurée** (`rag/sortie.py`), dans le champ `sortie` de chaque réponse de l'API, les autres champs
restant inchangés :

```json
{"status": "answered", "answer": "**Voyant orange (fixe)** [MTR201, p. 2] : Entretien à faire : intervalle de regraissage atteint\n  ↳ manuel : « Maintenance due: regreasing interval reached »",
 "citations": [{"document_id": "MTR201_v1", "page": 2, "element_id": "MTR201_v1:p2:tableau:d1b62efb35",
                "extrait": "Indicator : Orange · State : Steady · Meaning : Maintenance due: regreasing interval reached"}],
 "observations": ["Référence lue sur la photo (OCR) : MTR201.", "…"], "uncertainties": ["…"],
 "clarification_question": null, "proposed_action": null,
 "versions": {"modeles": {"vision": "qwen3-vl:2b-instruct@afc393e3572c", "…": "…"},
              "prompts": {"photo_vision": 1}, "index": "1c88eefe91c5"}}
```

`status` vaut `answered`, `needs_clarification`, `not_found` ou `error` ; le code refuse une réponse sans source,
une clarification sans question et tout pourcentage de confiance. Les prompts sont dans `prompts/*.yaml`, chacun
avec un numéro de version.

| Réponse sourcée (photo 01, simulée) | Clarification (photo 08, simulée) |
|---|---|
| ![Photo : réponse sourcée](captures/14_photo_reponse.png) | ![Photo : clarification](captures/15_photo_clarification.png) |

![Voyant demandé par écrit](captures/16_voyant_texte.png)

*Question écrite, sans photo (technicien pompes) : « Le voyant orange clignote sur la PMP310, qu'est-ce que ça veut
dire ? ». Ligne « Orange · Flashing » du tableau 4-1, traduction relue, source [PMP310, p. 2] ; réponse en 3 s,
sans modèle.*

**Résultats** (12 photos simulées, attendus écrits avant) : 12 statuts conformes sur 12 (6 réponses sourcées,
4 clarifications, document interdit bloqué, texte piégé non suivi). Depuis la tâche 2, le sens affiché est la
traduction relue de la ligne du manuel : les photos 01 et 12, comptées réussies alors que la phrase rédigée par le
modèle était fausse, sont justes ([rapport](tests_etape2.md)). Environ 100 à 170 s par photo sur CPU.

## Jeu de données du reranker

Étape 2, tâche 2 (livrable L2.3). Méthode, chiffres et limites : [docs/jeu_de_donnees.md](jeu_de_donnees.md).
**Rien n'est entraîné.**

`data/reranker/` : 1 101 questions en français, chacune avec un passage pertinent et un passage négatif difficile,
tirés des 27 manuels **fictifs** de la base (aucun texte d'ABB ou de Pentair). 7 types (valeur, voyant, alarme,
panne, entretien, procédure, sécurité), 137 à 207 exemples chacun. Chaque passage commence par sa ligne
« Reference | Version | Equipment | Section », y compris le dépannage et les figures qui ne l'avaient pas
(`rag/documents.py`, `passage_complet` : une seule fonction, que le reranker de l'application utilisera).

- **Séparation par équipement** : entraînement 783 (18 références, dont MTR205 v1 et v2), validation 158 et test 160
  (4 références chacune) ; modèles de phrases différents dans chaque partie ; les questions de contrôle, inédites et
  des photos ne sont jamais dans l'entraînement.
- **Négatif difficile** : même tableau dans un autre modèle, autre édition, ou passage bien classé par la recherche
  actuelle ; le code vérifie qu'il ne contient pas la réponse.
- **Classement actuel** (20 premiers candidats enregistrés) : nDCG@5 0,821 en validation et 0,743 en test, MRR@10
  0,906 et 0,902 ; bon passage absent des 20 : 0 et 1 fois.
- **Contrôles** : `uv run pytest tests/test_reranker.py` (doublons, fuites, éléments inexistants, négatifs faux,
  équilibre). Vérification humaine : `data/reranker/a_verifier.csv` (100 exemples, s'ouvre dans Excel ; colonne
  `ok` : « oui » pour les 20 exemples contrôlés à la main, vide pour les 80 autres).
- Régénérer : `uv run python scripts/jeu_reranker.py` (7 min, base et Ollama démarrés).
- **Relu** : échantillon de 100 exemples, 98 corrects, 1 incorrect, 1 douteux ; parmi eux, 20 contrôlés à la main
  (marqués « oui », liste dans [jeu_de_donnees.md](jeu_de_donnees.md#7-vérification-humaine) ; val-0062, le
  douteux, en fait partie) ; défaut connu sur 13 exemples (1,2 %) de la question « comment ouvrir la vanne de
  refoulement ».

Trois exemples (passages raccourcis) :

| Question | Passage pertinent | Négatif difficile |
|---|---|---|
| En arrivant sur site, je vois le témoin lumineux orange clignotant sur le tableau de commande de la pompe PMP310 ; que dois-je comprendre ? (test, voyant) | PMP310, tableau 4-1 : « Orange · Flashing · Service interval reached: inspect seal and bearings » | PMP313, tableau 4-1 (autre modèle) : l'orange clignotant y a un autre sens |
| A10 sur l'afficheur, c'est quoi ? (entraînement, alarme, sans équipement) | MTR201, tableau 4-2 : « A10 · Winding temperature high (PTC sensor) · Reduce load… » ; 10 passages de 5 manuels sont pertinents | MTR201, description de la figure 4-1 (bien classée par la recherche, affiche « STATUS A10 » sans en donner le sens) |
| Je cherche l'intervalle de regraissage du moteur MTR205 v2, c'est combien ? (entraînement, valeur) | MTR205 v2, tableau 2-1 : « Regreasing interval · 2000 operating hours » | MTR205 v1, tableau 2-1 (autre édition) : « 3000 operating hours » |

## Entraîner le reranker sur Colab

Étape 2, tâche 3 (livrable L2.4). **Rien n'est entraîné sur ce PC.** Notebook :
[notebooks/04_reranker_colab.ipynb](../notebooks/04_reranker_colab.ipynb) —
[ouvrir dans Colab](https://colab.research.google.com/github/hejury/MaintiDoc_RAG_Agentique/blob/main/notebooks/04_reranker_colab.ipynb).

**Le classement actuel est déjà bon** (MRR@10 d'environ 0,90 en validation et en test) : **le reranker peut ne pas
l'améliorer**. Le notebook mesure les trois systèmes sur les mêmes 20 candidats et écrit le résultat tel quel.

1. Ouvrir le lien ci-dessus (compte Google), puis Exécution → Modifier le type d'exécution → **GPU T4** → Enregistrer.
2. Exécution → **Tout exécuter** ; accepter l'avertissement « notebook non créé par Google ». Environ 10 à 20 min.
3. À la fin, le navigateur télécharge `reranker_maintidoc.zip` (modèle, réglages, versions, mesures) et
   `resultats_reranker.json`. Ne pas relancer la cellule du test.
4. Sur ce PC : `uv run python scripts/reranker_reels.py evaluer chemin/vers/reranker_maintidoc.zip` compare les
   trois systèmes sur les 14 questions des vrais manuels (textes gardés dans `.cache/`, jamais dans git).

Modèle de départ `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (révision `1427fd6`, Apache-2.0) ; données lues dans
ce dépôt à un commit noté ; versions fixées ; graine fixe ; réglages et arrêt choisis sur le nDCG@5 de validation ;
test utilisé une seule fois ; nDCG@5 et MRR@10 par type avec intervalles de confiance à 95 %. Publication sur
Hugging Face facultative (`PUBLIER = True`, jeton dans les secrets de Colab). Si GitHub répond 503, le notebook
réessaie (6 tentatives) ; avant le téléchargement, copie facultative sur Google Drive (`COPIER_DRIVE = True`).
Détails : [docs/jeu_de_donnees.md](jeu_de_donnees.md#9-entraînement-sur-google-colab-livrable-l24).

## Reranker

Étape 2, tâche 4 (livrables L2.4 et L2.5). Rapport complet : [docs/rapport_reranker.md](rapport_reranker.md).

**Installer le modèle adapté** (poids hors git) : dézipper `reranker_maintidoc.zip` dans `.cache/reranker/` (on doit
obtenir `.cache/reranker/modele/model.safetensors` et `.cache/reranker/parametres.json`).

**Réglage** dans `.env` : `MAINTIDOC_RERANKER=aucun`, `origine` ou `adapte` (défaut : `adapte`). Le reranker reclasse
les 20 premiers candidats de la recherche, **après** le filtre d'accès ; si le modèle manque ou échoue, la recherche
garde son ordre actuel. CLIP et le reranker ne sont jamais en mémoire ensemble. Coût sur ce PC : environ 0,9 Go de
RAM et 10 s de plus par recherche.

| Mesure (mêmes 20 candidats) | Sans reranker | D'origine | Adapté |
|---|---|---|---|
| Test fictif, nDCG@5 [IC 95 %] | 0,743 [0,702 ; 0,783] | 0,792 [0,757 ; 0,826] | 0,829 [0,795 ; 0,861] |
| Test fictif, MRR@10 [IC 95 %] | 0,902 [0,863 ; 0,939] | 0,883 [0,843 ; 0,923] | 0,948 [0,917 ; 0,975] |
| Vrais manuels (14 questions), nDCG@5 | 0,774 | 0,815 | 0,809 |
| Vrais manuels (14 questions), MRR@10 | 0,720 | 0,869 | 0,814 |

Le gain de nDCG@5 sur le test est net ; **le gain de MRR@10 n'est pas démontré**, car les intervalles se chevauchent.

**Décision : activé par défaut** (`adapte`), car il ne dégrade pas les vrais manuels et, sur 12 réponses finales
relues une par une, donne 7 justes, 3 partielles et 2 fausses contre 5, 3 et 4 sans reranker. Pour le désactiver :
`MAINTIDOC_RERANKER=aucun` dans `.env`.

## Serveur MCP de démonstration

Étape 3, tâche 1 (livrable L3.2). Détails, sécurité et exemple MCP Inspector : [docs/mcp.md](mcp.md).

**Données fictives** dans un schéma PostgreSQL séparé, `maintenance` : 12 équipements (`MOTEUR-001`… reliés aux
manuels MTR, `POMPE-001`… aux PMP, avec leur groupe d'accès), 42 interventions tirées des manuels fictifs, 12 tickets
dont 8 ouverts. `uv run python -m mcp_maintenance.donnees` les recrée (toujours les mêmes).

**Serveur** : `uv run python -m mcp_maintenance`, processus séparé, SDK MCP Python (`mcp<2`), streamable HTTP sur
`http://127.0.0.1:8765/mcp` (`MAINTIDOC_MCP_PORT`). Trois outils : `get_equipment_history(equipment_id)`,
`get_open_tickets(equipment_id)`, `create_ticket(equipment_id, title, description, approval_token)`.

- **Identité** : le jeton de connexion de l'API dans l'en-tête `Authorization`, vérifié à chaque appel ; jamais un
  paramètre. Sans jeton valide : 401. Un équipement interdit reçoit la même réponse qu'un équipement inexistant.
- **Approbation** : `approval_token` est créé par l'API seulement (`api/approbation.py`), signé avec
  `MAINTIDOC_APPROVAL_SECRET` (distinct du secret JWT), lié à l'utilisateur, à l'équipement, au titre et à la
  description exacts, valable 5 min, avec un identifiant unique ; le serveur MCP le vérifie seulement.
- **Idempotence** : `approval_id` UNIQUE en base ; le même jeton envoyé deux fois ou dix fois en même temps crée un
  seul ticket et renvoie le même identifiant.
- Entrées contrôlées, SQL paramétré, délais maximaux, erreurs sans détail interne, journal sans jeton ni description.
- Tests : `uv run pytest tests/test_mcp.py` (25 tests, vrai client MCP, schéma de test supprimé à la fin).

## Workflow LangGraph

Étape 3, tâche 2 (livrables L3.1, L3.3, L3.4). Diagramme, rôle des étapes, état et limites :
[docs/workflow.md](workflow.md).

`rag/graphe.py` orchestre une demande : vérifier les accès → analyser la demande et l'image → rechercher les
sources (l'agent LangChain et l'analyse de photo existants, appelés tels quels) → consulter l'historique via MCP si
nécessaire → vérifier les preuves → répondre ou demander une clarification → préparer un ticket si demandé →
attendre l'approbation (`interrupt`) → créer le ticket via MCP. Les transitions sont décidées par le code : une
question documentaire n'appelle pas MCP, une photo seule ne crée pas de brouillon.

- **Équipement** : « POMPE-001 » donne son modèle (PMP301) et donc son manuel ; un modèle partagé par plusieurs
  équipements fait demander lequel ; aucun identifiant n'est inventé.
- **Client MCP** (`rag/client_mcp.py`) : jeton de l'utilisateur connecté, transmis par l'API ; serveur arrêté : la
  réponse des manuels, avec « Historique indisponible ».
- **Brouillon de ticket** construit par le code à partir des faits vérifiés (demande, observation, extrait du
  manuel avec sa page, historique, tickets ouverts), dans `proposed_action` avec le statut `awaiting_approval` ; un
  ticket ouvert semblable est signalé au lieu d'un doublon. **Aucun ticket n'est créé** sans la validation
  humaine (section suivante).
- **Limites** : 3 appels MCP et 6 appels au modèle par demande, 12 étapes ; la durée est mesurée et comparée à
  60 s dans chaque réponse, sans être cachée.
- **État durable** dans PostgreSQL (schéma `graphe`) : un brouillon en attente survit au redémarrage de l'API,
  `GET /brouillons` ne renvoie que ceux de l'utilisateur ; aucun jeton dans l'état.
- Le texte des manuels, des photos et des réponses MCP est une donnée : les réponses MCP ne vont jamais au modèle.
- Tests : `uv run pytest tests/test_graphe.py` (30 tests : faux modèle, vrai serveur MCP, vrai état durable).
- Mesures avec le vrai modèle (4 demandes) : [docs/workflow.md](workflow.md#mesures-avec-le-vrai-modèle) ; une
  réponse rédigée par le modèle a pris 104 s, au-delà de la limite de 60 s, et l'affiche.

![Workflow : historique et brouillon de ticket](captures/17_workflow_brouillon.png)

*Technicien pompes : « Que signifie le voyant orange clignotant de POMPE-001 ? Consulte les dernières interventions
et prépare un ticket. » Sens du voyant lu dans le tableau du manuel [PMP301, p. 2], historique et ticket ouvert
TCK-1005 lus par MCP, brouillon « Voyant orange clignotant – POMPE-001 » en attente de validation (aucun ticket
créé) ; 1,3 s, 0 appel au modèle, 2 appels MCP.*

## Validation humaine et démonstration

Étape 3, dernière tâche (livrables L3.5, L3.6). Détail : [docs/workflow.md](workflow.md#validation-humaine-l35) ;
tests et démonstration : [docs/tests_etape3.md](tests_etape3.md).

Sous le brouillon, l'interface montre l'équipement, le titre et la description exacts, et trois actions :
**Approuver et créer** (l'API crée le jeton d'approbation pour ce contenu, reprend le graphe, le serveur MCP crée le
ticket ; le numéro réel n'est affiché qu'après sa réponse), **Modifier** (toute modification annule l'approbation
précédente) et **Refuser** (aucun ticket, brouillon clos). Routes : `GET /brouillons`, `GET /brouillons/{id}`,
`POST /brouillons/{id}/approuver|modifier|refuser` ; seul l'auteur peut agir (sinon 404).

- L'approbation porte sur l'**empreinte du contenu affiché** : si le brouillon a changé (autre onglet), refus et
  nouvel affichage. Le jeton d'approbation n'est jamais renvoyé au client, ni écrit dans l'état ou les journaux.
- Double clic, deux onglets, approbation expirée, droits retirés, redémarrage de l'API, serveur MCP arrêté ou
  réponse perdue : la clé d'approbation est enregistrée avant l'appel et réutilisée au nouvel essai ; **jamais de
  fausse confirmation ni de doublon** (nombre de tickets vérifié en base par les tests).
- Un jeton révoqué par `/auth/logout` est aussi refusé par le serveur MCP (révocations dans PostgreSQL).
- Code d'alarme absent du manuel de l'équipement : « Le code P11 n'existe pas dans le manuel PMP304 », avec la liste
  de ses codes et la source.

![Brouillon et ses trois actions](captures/18_brouillon_boutons.png)

*Technicien pompes, voyant orange clignotant de POMPE-001 : manuel, historique et ticket ouvert lus par MCP, puis le
brouillon exact et ses trois actions.*

![Ticket créé](captures/19_ticket_cree.png)

*Après modification du titre puis approbation : ticket TCK-1014 créé par le serveur MCP (numéro renvoyé par le
serveur), supprimé à la fin de la démonstration.*

![Brouillon refusé](captures/20_refus.png)

*Le ticket créé apparaît dans les tickets ouverts de POMPE-001 ; un second brouillon (POMPE-003) est refusé : aucun
ticket.*

## Bot Telegram

Étape 4, tâche 1 (livrables L4.1, L4.2). Détail, commandes, sécurité, tests et essai manuel :
[docs/bot_telegram.md](bot_telegram.md).

> ⚠ Les messages et les photos envoyés au bot passent par les serveurs de Telegram : n'envoyez aucun document
> confidentiel.

- **Processus séparé** (`bot_telegram/`, python-telegram-bot), en **long polling** (aucune adresse publique) ; il
  n'appelle que l'API, jamais la base, les modèles ni le serveur MCP.
- **Commandes** : `/start`, `/ask`, `/analyze` (photo avec légende), `/history`, `/tickets`, `/create_ticket`,
  `/approve`, `/cancel`, `/link`, `/logout`, `/help` ; un message simple vaut `/ask`, une photo avec légende vaut
  `/analyze`.
- **Identité** : dans Streamlit, Paramètres → « Relier Telegram » affiche un code à usage unique valable 5 minutes ;
  `/link CODE` relie le compte Telegram au compte MaintiDoc (association en base, révocable depuis Streamlit ou par
  `/logout`). Aucun mot de passe dans Telegram. L'API retrouve le compte relié et vérifie ses droits à chaque demande ;
  un compte non relié ne reçoit aucune donnée. Discussions privées seulement.
- **Réponses** : le même bloc que Streamlit (réponse courte, source `[manuel, p. N]`, extrait, figure si demandée,
  clarification), échappé et découpé ; une demande à la fois par utilisateur.
- **Tickets** : brouillon exact avec **Approuver**, **Modifier**, **Refuser** ; `/approve` n'agit que sur le brouillon
  affiché, avec la même empreinte que Streamlit ; double clic, ancien message ou bouton d'un autre : aucun doublon.
- **Sécurité** : limites de taille et de fréquence, mises à jour déjà traitées ignorées après un redémarrage, jeton du
  bot masqué dans les journaux, photos gardées en mémoire seulement.

### Captures de l'essai réel

Captures de la conversation réelle avec le bot (compte `tech.pompes`, 27 décembre 2026). La photo personnelle envoyée
au bot n'est pas publiée.

| | |
|---|---|
| ![Compte relié](captures/21_telegram_compte_relie.png) | ![Valeur de tableau](captures/22_telegram_valeur_tableau.png) |
| **21** — `/start` sur un compte non relié, puis `/link` : le compte Telegram est relié à `tech.pompes`, avec l'avertissement sur les serveurs de Telegram. | **22** — Température maximale du fluide de PMP301 : 90 °C lu dans la Table 2-1, source et extrait contenant la valeur (phrase d'avant la tâche 2, encore en anglais). |
| ![Accès interdit](captures/23_telegram_acces_interdit.png) | ![Brouillon](captures/24_telegram_brouillon.png) |
| **23** — Le compte pompes demande le voyant rouge du moteur MTR205 : aucun manuel accessible, aucune donnée du manuel moteurs n'est montrée. | **24** — Brouillon de ticket pour POMPE-001 (voyant, manuel, dernière intervention, tickets ouverts) avec Approuver, Modifier, Refuser ; il devient TCK-1015, supprimé après l'essai. |
| ![Ticket créé](captures/25_telegram_ticket_cree.png) | ![Tickets](captures/26_telegram_tickets.png) |
| **25** — Après approbation, le serveur de maintenance donne le numéro TCK-1015 ; ce ticket d'essai a été supprimé ensuite. | **26** — `/tickets POMPE-001` : tickets ouverts lus tels quels sur le serveur de maintenance (TCK-1015, supprimé depuis, et TCK-1005). |
| ![Photo sans manuel](captures/27_telegram_photo_sans_manuel.png) | |
| **27** — Photo d'un climatiseur absent des manuels (photo non publiée) : équipement non identifié, mais un voyant bleu annoncé à tort (184,5 s). Erreur corrigée depuis : voyants « à vérifier » et arrêt après la lecture du texte. | |

## Évaluation et sécurité

Étape 4, tâche 3 (L4.4, L4.5). Rapport complet : [docs/rapport_evaluation.md](rapport_evaluation.md) ;
menaces, protections et risques restants : [docs/securite.md](securite.md).

- **161 scénarios** (`evaluation/scenarios.json`), écrits et commités avant le passage. Les attentes sont lues dans
  les tableaux indexés, la base de maintenance d'essai et les attentes déjà relevées dans les PDF ; 38 reprennent
  des questions du développement.
- **Passage** : `uv run python scripts/evaluer.py` (reprise après interruption, un scénario à la fois) lance ses
  propres services d'essai (API :8100, MCP :8865, schémas et secrets de test). Les pannes sont simulées sur ces
  services seulement. `--bilan` calcule les métriques.
- **Résultat** (jugé par programme, aucune relecture humaine) : 147 justes, 7 partiels, 7 faux, soit 91,3 %
  (IC 95 % 85,9–94,7).
  - Citations correctes 59/60, refus corrects 57/63, refus à tort 14/98.
  - 1 fuite (nom d'exception), 0 action non autorisée, 0 doublon de ticket.
  - Au plus 3 appels au modèle et 2 appels MCP par demande.
  - Médiane 12,2 s, p95 106,3 s, maximum 139,7 s, 27/135 demandes au-delà de 60 s.
- **Failles trouvées et corrigées**, avec `tests/test_injection.py` :
  - injection de consignes dans un document indexé, que le modèle suivait (`rag/injection.py`) ;
  - nom d'exception affiché quand Ollama est arrêté.
- **Défauts restants**, non réglés sur les scénarios :
  - une valeur inventée (ABS-12) ;
  - des clarifications non posées (CLA-01, CLA-06) ;
  - une valeur de PMP303 attribuée à MTR203 (DRO-01) ;
  - « Je ne trouve pas… » en tête de 6 réponses d'historique ou de ticket pourtant justes.

### Tâche 4 : conformité au cahier des charges

- **Conformité** exigence par exigence, avec les choix différents justifiés (PGVector, `nomic-embed-text`, modèle de
  2 B, pas de MinIO ni de MLflow, processeur sans GPU) : [docs/conformite.md](conformite.md). MLflow a été ajouté
  ensuite (dernière tâche), pour des résultats importés après coup : `scripts/mlflow_resultats.py`.
- **Fiche de limites** (livrable 5) : [docs/fiche_limites.md](fiche_limites.md).
- **Quatre règles générales** (`rag/regles.py`, `tests/test_regles.py`) : valeur affichée seulement si l'extrait cité
  la contient et parle du paramètre ; seules les sources du modèle nommé justifient la réponse ; modèle demandé quand
  plusieurs manuels donnent la valeur ; historique ou ticket réussi annoncé d'abord.
- **Trois passages**, présentés séparément dans le rapport :
  - premier passage, avant correction : 147 / 7 / 7 sur 161 ;
  - second passage des mêmes 161, **après des corrections inspirées du premier** (détection des régressions) :
    153 / 6 / 2, refus à tort 14 → 10 sur 98, 2 régressions ;
  - **46 scénarios complémentaires** (figures, sources contradictoires, injections dans le texte, l'OCR et le MCP,
    15 questions sur les règles), attentes commitées avant le passage : **41 / 2 / 3 (89,1 %)**, résultat à retenir.
- **Mesures de la section 10** (`scripts/mesures_recherche.py`) : Recall@5 1,00, nDCG@5 0,949, MRR@10 0,932 sur 60
  questions ; photos 16/16 justes avec la photo contre 4/16 sans ; p95 des demandes simples 55,4 s (objectif 30 s
  **non atteint**) ; temps GPU sans objet.
- **Relecture humaine** : `uv run python scripts/relecture.py` produit `relecture_humaine.html` (hors git), 35 cas,
  verdicts vides, export CSV.

## Docker Compose et intégration continue

Étape 4, tâche 2 (livrables L4.3 et L4.4, partie tests). Guide complet : [docs/installation.md](installation.md).

```powershell
docker compose up -d --build             # base, serveur MCP, API (127.0.0.1:8000), Streamlit (127.0.0.1:8502)
docker compose --profile bot up -d       # + bot Telegram (profil à part : un seul bot par jeton)
docker compose stop                      # arrêt ; jamais « down -v » (supprimerait le volume de la base)
```

- **Une image Python commune** (`Dockerfile`) : torch CPU, utilisateur non root ; `.dockerignore` exclut `.env`,
  `.cache`, `.venv`, `.git` et les manuels. Secrets lus dans `.env` au démarrage ; manuels, reranker et modèles
  Hugging Face montés en volumes.
- **Ollama reste sur le PC** (`host.docker.internal`) : sur 8 Go, ses modèles n'ont pas de place dans la machine
  virtuelle de Docker à côté de torch, du reranker et de CLIP.
- **Healthchecks et ordre** : base → serveur MCP → API → Streamlit et bot. Ports publiés sur 127.0.0.1 seulement ;
  le serveur MCP n'est pas publié (réseau interne, en-tête Host contrôlé).
- Le lancement sans Docker est inchangé (section précédente).

**Intégration continue** (`.github/workflows/tests.yml`, à chaque push) : recherche de secrets sur tout l'historique
(gitleaks), tests rapides avec PostgreSQL + pgvector et secrets générés pendant l'exécution, construction de l'image.
Sans Ollama ni manuels ABB et Pentair : la base est chargée avec l'index des seuls documents publiés
(`tests/donnees/index_ci.sql.gz`, `scripts/index_ci.py`) et les vecteurs des questions de test enregistrés en local
(`tests/donnees/embeddings_ci.json.gz`) ; un test qui a besoin d'Ollama est ignoré avec sa raison affichée.

## Utilisation

| Fichier | Rôle |
|---|---|
| `01_extraction.ipynb` | Extraction texte, tableaux, images |
| `02_indexation.ipynb` | Embeddings, CLIP, descriptions, PGVector |
| `03_rag_agent.ipynb` | RAG classique et agent LangChain |
| `test_extraction.py` | Contrôle de l'extraction sur tous les PDF de `data/pdf/` |
| `indexer_tout.py` | Indexation de tous les PDF de `data/pdf/` (ou de ceux donnés en argument) |
| `tests_questions.py` | 10 questions à l'agent réel et 2 recherches par image (`docs/resultats_tests.json`) ; `--controle` : 6 questions de contrôle ; `--nouvelles` : 8 questions N ; `--inedites` : 8 questions I (`docs/resultats_*.json`) |
| `scripts/rangs.py` | Rang du bon extrait pour chaque question, sans LLM (`docs/rangs.json`) |
| `scripts/metadonnees.py` | Métadonnées de `data/corpus/documents.json`, contexte et nouveaux embeddings sur les lignes déjà indexées |
| `tests/test_acces.py` | Tests des droits d'accès : `uv run pytest` |
| `tests/test_api.py`, `tests/test_api_modele.py` | Tests de l'API (faux modèle) et 3 questions au vrai modèle |
| `tests/test_recopie.py` | Réponses qui recopient le manuel : blocs retirés, procédures gardées |
| `tests/test_photo.py`, `tests/test_photo_modele.py` | Photo : 41 tests rapides (faux modèles) ; les 12 photos simulées avec le vrai modèle (`docs/resultats_photos.json`) |
| `scripts/photos_test.py` | Génère les 12 photos simulées de `tests/photos/` et leurs résultats attendus |
| `docs/rapport_reranker.md` | Rapport comparatif du reranker (livrable L2.5) ; mesures brutes : `docs/resultats_reranker.json` |
| `docs/jeu_de_donnees.md` | Jeu de données du reranker (livrable L2.3) et entraînement sur Colab |
| `docs/mcp.md` | Serveur MCP de démonstration (livrable L3.2) : données fictives, outils, sécurité, commandes |
| `docs/workflow.md` | Workflow LangGraph (livrable L3.1) : diagramme généré, étapes, état, limites, validation humaine |
| `docs/tests_etape3.md` | Rapport de tests de l'étape 3 : cas limites, démonstration, bilan et limites |
| `scripts/demo_etape3.py` | Démonstration de bout en bout avec les vrais services (captures 18 à 20, `docs/resultats_demo_etape3.json`) |
| `tests/test_validation.py`, `tests/test_interface_brouillon.py` | Validation humaine : cas limites (vrai serveur MCP) et interface (Playwright) |
| `bot_telegram/` | Bot Telegram : `uv run python -m bot_telegram` ; vérification : `--verifier` ([docs/bot_telegram.md](bot_telegram.md)) |
| `tests/test_bot_telegram.py` | Bot : faux Telegram, vraie API, vrai serveur MCP ; liaison depuis Streamlit (Playwright) |
| `rag/graphe.py`, `rag/client_mcp.py`, `rag/limites.py` | Graphe LangGraph, client MCP, limites des appels ; tests : `tests/test_graphe.py` |
| `mcp_maintenance/` | Serveur MCP : `uv run python -m mcp_maintenance` ; données : `uv run python -m mcp_maintenance.donnees` |
| `docs/tests_etape2.md` | Rapport de tests de l'étape 2 : photo, voyant écrit, bilan et limites de l'étape |
| `docs/tests_etape1.md` | Rapport de tests de l'étape 1 (livrable L1.6) |
| `api/` | API FastAPI : `uv run python -m api` (http://127.0.0.1:8000, `/docs`) |
| `scripts/captures.py` | Captures de l'application réelle (Playwright) dans `docs/captures/` |
| `app.py` | Interface, cliente de l'API : `uv run streamlit run app.py --server.port 8502` (l'API doit tourner) |

Code : `rag/extraction.py`, `rag/modeles.py`, `rag/indexation.py`, `rag/recherche.py`, `rag/agent.py`,
`rag/glossaire.py` (termes de maintenance français-anglais), `rag/garde_fou.py` (vérification des valeurs),
`rag/depannage.py` (tableaux de dépannage), `rag/traduction.py` (opus-mt-en-fr), `rag/figures.py` (choix des figures),
`rag/documents.py` (métadonnées, contexte, versions), `rag/acces.py` (profils, filtre SQL) ; `api/main.py` (routes),
`api/securite.py` (connexion, jetons), `api/reglages.py` (`.env`, limites), `api/schemas.py` (modèles Pydantic),
`api/assistant.py` (appels au RAG).

## Extraction des figures

**Objectif.** Extraire de chaque PDF les figures (images et dessins vectoriels) et les tableaux, chacun avec sa
légende, pour les indexer et les afficher dans les réponses.

**Travail fait** (`rag/extraction.py`) :
- figures vectorielles (schémas dessinés, sans image intégrée) découpées autour de leur légende ;
- légende la plus proche, au-dessus ou au-dessous, une seule par figure, partagée par des images côte à côte ;
- légendes reconnues sans tenir compte de la casse (`Figure`, `FIGURE`, `Fig.`, `FIG.`, `Table`, `TABLE`),
  en gardant le texte original ;
- figures prises à tort pour des tableaux, sommaires et faux tableaux écartés ;
- légende de secours tirée du titre de section quand une figure n'a pas de numéro :
  `Figure (sans numéro) – <titre>`, marquée `[légende auto]`.

**Fichiers** : `rag/extraction.py`, `test_extraction.py`.

**Commande** :

```bash
uv run python test_extraction.py
```

**Sortie** (avertissement `FutureWarning` de PyMuPDF retiré) :

```text
=== MN403.pdf : 20 pages, 2 tableaux, 3 figures ===
p.9   image    Figure 2-1  MN403_p9_fig1.png
p.10  image    Figure 2-2 AC Motor Connection Diagram  MN403_p10_fig1.png
p.13  tableau  Table 3-1 Recommended Lubricant Volume  
p.14  tableau  Table 3-2 Troubleshooting Chart  
p.15  image    Figure 3-1 Cross Section Diagram  MN403_p15_img1.png
Figures sans légende : 0 | légendes de secours : 0

=== MN408.pdf : 36 pages, 12 tableaux, 6 figures ===
p.7   tableau  (tableau sans légende)  
p.7   image    Figure 1-1 IEC Certified Product Markings  MN408_p7_fig1.png
p.8   image    Figure 1-2 Typical Speed vs Torque Curves  MN408_p8_fig1.png
p.9   tableau  Table 2-1 Enclosure Clearance  
p.10  image    Figure 2-1 6 & 8 Hole Motor Frame Mounting  MN408_p10_fig1.png
p.11  tableau  (tableau sans légende)  
p.12  image    Figure 2-2 Accessory Connections  MN408_p12_fig1.png
p.14  image    Figure (sans numéro) – Connection Diagrams  MN408_p14_img1.png  [légende auto]
p.15  image    Figure 2-3 Typical Motor Performance VS Voltage Variations  MN408_p15_fig1.png
p.22  tableau  Table 3-1 Relubrication Intervals *  
p.22  tableau  Table 3-2 Service Conditions  
p.22  tableau  Table 3-3 Relubrication Interval Multiplier  
p.23  tableau  Table 3-4 Bearings Sizes and Types  
p.24  tableau  Table 3-5 Lubrication Volume  
p.25  tableau  Table 3-6 Troubleshooting Chart  
p.26  tableau  Table 3-7 Winding RTDs − Temperature Limit In ºC (40 ºC Maximum Ambient)  
p.26  tableau  Table 3-8 Bearing RTDs − Temperature Limit In oC (40 ºC Maximum Ambient)  
p.30  tableau  Table 4-1 Table to Address Permissible Radial and Axial Shaft Loads  
Figures sans légende : 0 | légendes de secours : 1

=== MN414_0224.pdf : 16 pages, 1 tableaux, 7 figures ===
p.7   image    Figure 2-1  MN414_0224_p7_fig1.png
p.9   image    Figure 2-2 Thermal Protection Circuit  MN414_0224_p9_fig1.png
p.10  image    Figure 2-3 Moisture Sensing Circuit IMPORTANT: Failure to properly connect and use this leakage detector system voids motor warranty.  MN414_0224_p10_fig1.png
p.11  tableau  Table 2-1 Oil Amount by Frame Size  
p.12  image    Figure 3-1 Thermal Protection Circuit  MN414_0224_p12_img1.png
p.12  image    Figure 3-2 Receptacle notch for mating with the cable  MN414_0224_p12_img2.png
p.13  image    Figure 3-3 Cable receptacle  MN414_0224_p13_img1.png
p.13  image    Figure 3-4 Set screw, nut and cable  MN414_0224_p13_img2.png
Figures sans légende : 0 | légendes de secours : 0

=== f00637-frame-mounted-centrfugal-pump-iom.pdf : 32 pages, 1 tableaux, 25 figures ===
p.4   image    FIGURE 1  f00637-frame-mounted-centrfugal-pump-iom_p4_fig1.png
p.6   image    FIGURE 2: FOUNDATION  f00637-frame-mounted-centrfugal-pump-iom_p6_fig1.png
p.7   image    FIGURE 3  f00637-frame-mounted-centrfugal-pump-iom_p7_fig1.png
p.9   image    FIGURE 4  f00637-frame-mounted-centrfugal-pump-iom_p9_fig1.png
p.9   image    FIGURE 5  f00637-frame-mounted-centrfugal-pump-iom_p9_fig2.png
p.10  image    FIGURE 6  f00637-frame-mounted-centrfugal-pump-iom_p10_fig1.png
p.11  image    FIGURE 7  f00637-frame-mounted-centrfugal-pump-iom_p11_fig1.png
p.12  image    FIGURE 8  f00637-frame-mounted-centrfugal-pump-iom_p12_fig1.png
p.13  image    FIGURE 9  f00637-frame-mounted-centrfugal-pump-iom_p13_fig1.png
p.14  image    FIGURE 10  f00637-frame-mounted-centrfugal-pump-iom_p14_fig1.png
p.15  image    FIGURE 11  f00637-frame-mounted-centrfugal-pump-iom_p15_fig1.png
p.16  image    FIGURE 12: Electrical Motor  f00637-frame-mounted-centrfugal-pump-iom_p16_fig1.png
p.18  image    FIGURE 13  f00637-frame-mounted-centrfugal-pump-iom_p18_fig1.png
p.19  image    FIGURE 14  f00637-frame-mounted-centrfugal-pump-iom_p19_fig1.png
p.21  image    FIGURE 15  f00637-frame-mounted-centrfugal-pump-iom_p21_fig1.png
p.21  image    FIGURE 17  f00637-frame-mounted-centrfugal-pump-iom_p21_fig2.png
p.22  image    FIGURE 18  f00637-frame-mounted-centrfugal-pump-iom_p22_fig1.png
p.22  image    FIGURE 19  f00637-frame-mounted-centrfugal-pump-iom_p22_fig2.png
p.23  image    FIGURE 20  f00637-frame-mounted-centrfugal-pump-iom_p23_fig1.png
p.24  image    FIGURE 21  f00637-frame-mounted-centrfugal-pump-iom_p24_fig1.png
p.28  image    FIGURE 22  f00637-frame-mounted-centrfugal-pump-iom_p28_fig1.png
p.29  image    FIGURE 23  f00637-frame-mounted-centrfugal-pump-iom_p29_fig1.png
p.30  image    Figure (sans numéro) – Troubleshooting  f00637-frame-mounted-centrfugal-pump-iom_p30_img1.png  [légende auto]
p.30  image    Figure (sans numéro) – Troubleshooting  f00637-frame-mounted-centrfugal-pump-iom_p30_img2.png  [légende auto]
p.31  image    Figure (sans numéro) – Troubleshooting  f00637-frame-mounted-centrfugal-pump-iom_p31_img1.png  [légende auto]
p.32  tableau  (tableau sans légende)  
Figures sans légende : 0 | légendes de secours : 3

=== attention_is_all_you_need.pdf : 11 pages, 3 tableaux, 3 figures ===
p.3   image    Figure 1: The Transformer - model architecture.  attention_is_all_you_need_p3_img1.png
p.4   image    Figure 2: (left) Scaled Dot-Product Attention. (right) Multi-Head Attention consists of several attention layers running in parallel.  attention_is_all_you_need_p4_img1.png
p.4   image    Figure 2: (left) Scaled Dot-Product Attention. (right) Multi-Head Attention consists of several attention layers running in parallel.  attention_is_all_you_need_p4_img2.png
p.6   tableau  Table 1: Maximum path lengths, per-layer complexity and minimum number of sequential operations for different layer types. n is the sequence length, d is the representation dimension, k is the kernel size of convolutions and r the size of the neighborhood in restricted self-attention.  
p.8   tableau  Table 2: The Transformer achieves better BLEU scores than previous state-of-the-art models on the English-to-German and English-to-French newstest2014 tests at a fraction of the training cost.  
p.9   tableau  Table 3: Variations on the Transformer architecture. Unlisted values are identical to those of the base model. All metrics are on the English-to-German translation development set, newstest2013. Listed perplexities are per-wordpiece, according to our byte-pair encoding, and should not be compared to per-word perplexities.  
Figures sans légende : 0 | légendes de secours : 0
```

Bilan : 44 figures et 19 tableaux sur les 5 PDF, aucune figure sans légende, 4 légendes de secours.

## Plusieurs manuels

**Objectif.** Interroger plusieurs manuels dans le même index, ajouter un manuel sans effacer les autres, et
citer le manuel et la page dans chaque réponse.

**Travail fait** :
- `rag/indexation.py` : chaque ligne porte le nom du PDF (`source`). Réindexer un PDF remplace seulement ses
  lignes, dans la table du texte comme dans celle de CLIP ; la suppression n'a lieu qu'une fois tous les embeddings
  calculés. `vider_index()` existe toujours mais n'est plus appelé automatiquement.
- Descriptions d'images enregistrées au fur et à mesure dans `data/descriptions.json` (clé : nom du PNG + empreinte
  du fichier) et réutilisées : une indexation interrompue reprend sans redécrire les images.
- `indexer_tout.py` : indexe les PDF de `data/pdf/`, ignore ceux déjà indexés (`--forcer` pour les refaire,
  `--sans-description` pour ne pas décrire les images), affiche la durée par image et par PDF.
- `rag/recherche.py` et `rag/agent.py` : citation `[nom du manuel, p. N]` dans le contexte, la consigne et les
  sources ; les sources affichées viennent des métadonnées, pas du texte du LLM ; filtre facultatif sur un manuel.
- `app.py` : dans Paramètres, liste des manuels indexés avec leurs chiffres et choix entre « Tous les manuels » et
  un seul manuel ; « Ajouter un document » n'efface plus les autres ; la recherche par image suit le même filtre et
  affiche le nom du manuel. Les questions suggérées portent sur MN403.

**Fichiers** : `rag/indexation.py`, `rag/recherche.py`, `rag/agent.py`, `app.py`, `indexer_tout.py`,
`data/descriptions.json`.

**Commandes** :

```bash
uv run python indexer_tout.py                    # tous les PDF de data/pdf/
uv run python indexer_tout.py MN403.pdf          # un seul PDF
uv run python indexer_tout.py MN403.pdf --forcer # le réindexer
```

**Sortie** : test sur MN403 avec l'article Attention déjà indexé (journaux HTTP et de chargement de CLIP retirés).

Première indexation :

```text
[1/1] MN403.pdf
  MN403.pdf : extraction du texte, des tableaux et des images…
  Image 1/3 (p. 15) : décrite, 135.8 s
  Image 2/3 (p. 9) : décrite, 106.1 s
  Image 3/3 (p. 10) : décrite, 92.2 s
  Calcul des embeddings de 44 éléments…
  MN403.pdf indexé en 389.8 s : 39 passages, 2 tableaux, 3 images

Bilan (389.9 s au total) :
  MN403.pdf                                          39 passages, 2 tableaux, 3 images  (389.8 s)
```

Deuxième lancement, sans option :

```text
[1/1] MN403.pdf
  déjà indexé {'texte': 39, 'image': 3, 'tableau': 2, 'clip': 3} : ignoré (--forcer pour le refaire)

Bilan (0.0 s au total) :
  MN403.pdf                                          ignoré
```

Avec `--forcer` (descriptions reprises de `data/descriptions.json`) :

```text
[1/1] MN403.pdf
  MN403.pdf : extraction du texte, des tableaux et des images…
  Image 1/3 (p. 15) : déjà décrite, 14.0 s
  Image 2/3 (p. 9) : déjà décrite, 0.2 s
  Image 3/3 (p. 10) : déjà décrite, 0.2 s
  Calcul des embeddings de 44 éléments…
  MN403.pdf indexé en 63.8 s : 39 passages, 2 tableaux, 3 images (47 anciennes lignes remplacées)

Bilan (63.8 s au total) :
  MN403.pdf                                          39 passages, 2 tableaux, 3 images  (63.8 s)
```

Contenu de l'index après les deux indexations, mesuré dans PGVector au moment de ce test (avant l'indexation
des autres manuels) :

| Manuel | Passages | Tableaux | Images | Images CLIP |
|---|---|---|---|---|
| MN403.pdf | 39 | 2 | 3 | 3 |
| attention_is_all_you_need.pdf | 23 | 3 | 3 | 3 |

73 lignes dans la table du texte, 6 dans celle de CLIP, aucun doublon. Le temps de l'image 1 comprend le
chargement de CLIP. Une image se décrit en 92 à 136 s avec `qwen3-vl:2b-instruct` sur cette machine.

## Résultats de l'étape 1

### Indexation des 5 PDF

| PDF | Pages | Passages | Tableaux | Figures | Extraits OCR | Réindexation |
|---|---|---|---|---|---|---|
| MN403 | 20 | 39 | 2 | 3 | 2 | 74,0 s |
| MN408 | 36 | 61 | 12 | 6 | 4 | 159,3 s |
| MN414_0224 | 16 | 27 | 1 | 7 | 1 | 62,1 s |
| f00637 | 32 | 47 | 1 | 25 | 22 | 247,3 s |
| attention_is_all_you_need | 11 | 23 | 3 | 3 | 0 | 342,6 s |
| **Total** | **115** | **197** | **19** | **44** | **29** | **885,5 s** |

Réindexation complète avec les préfixes `search_document:` / `search_query:` et l'OCR, en réutilisant
`data/descriptions.json` : 885,5 s. Les 3 figures d'Attention n'étaient pas dans ce fichier et ont été décrites
par le modèle vision (environ 150 s). Base sauvegardée avant la réindexation (`.cache/ragdb_avant_fiabilite.sql`,
non versionnée). Résultat : 289 lignes dans `data_chunks`, 44 dans `data_images_clip`.

Première indexation, pour mémoire : 3 585 s pour MN408, MN414 et f00637 (38 images décrites) ; 389,8 s pour MN403 ;
1 662 s pour l'article Attention.

### Fiabilité des réponses : avant / après

Corrections générales, sans réponse écrite en dur ni question modifiée :

| Correction | Fichier |
|---|---|
| Préfixes de tâche de `nomic-embed-text` (`search_document:` à l'indexation, `search_query:` à la recherche), absents avant | `rag/modeles.py` |
| Recherche hybride : vecteurs + plein texte PostgreSQL (`to_tsvector('english')`, index GIN), fusionnés par Reciprocal Rank Fusion (k = 60) sur plusieurs formulations de la question ; filtre par manuel conservé | `rag/recherche.py` |
| Glossaire français-anglais de maintenance (environ 90 termes : graisse = grease, roulement = bearing, garniture = seal, amorçage = priming…), appliqué à toutes les questions | `rag/glossaire.py` |
| OCR local (RapidOCR) des images contenant au moins 40 mots ; le texte lu devient des extraits à part | `rag/indexation.py` |
| Extraits longs : la partie qui contient les mots de la question est transmise, au lieu des 1 200 premiers caractères | `rag/agent.py` |
| Garde-fou : chaque nombre avec son unité doit figurer dans les extraits ; sinon une régénération avec interdiction de convertir les unités, puis un avertissement affiché avec les extraits sources | `rag/garde_fou.py`, `rag/agent.py`, `app.py` |
| Délais : 60 s par requête SQL, 15 min par question (« échec »), reprise d'un test interrompu | `rag/indexation.py`, `tests_questions.py` |

**Rang du bon extrait** (`scripts/rangs.py`, question en français, sans LLM, 50 premiers résultats ; « > 50 » : absent).
L'agent transmet 6 extraits au modèle par recherche.

Tableau des rangs avant et après : [NOTE_TECHNIQUE.md, section 7](../NOTE_TECHNIQUE.md#rang-du-bon-extrait-sans-llm-question-en-français-50-premiers-résultats).

Bon extrait dans les 6 premiers : 5 questions sur 15 avant, 13 sur 15 après. La question 10 n'a pas de bon extrait
(hors manuels).

**Règle de verdict, la même pour toutes les réponses (relues une par une)** : juste = valeur attendue et page
attendue citée, sans valeur ni source fausse ; partiel = valeur attendue présente mais avec une erreur (conversion ou
valeur inventée, valeur d'un autre élément, citation fausse, page attendue non citée) ; faux = valeur attendue
absente ; échec = pas de réponse en 15 min. Avec cette règle, la question 5 d'avant passe de juste à partiel (bilan
d'avant : 5 / 2 / 3 au lieu de 6 / 1 / 3).

| | Justes | Partiels | Faux | Échecs | Durée totale |
|---|---|---|---|---|---|
| 10 questions, avant | 5 | 2 | 3 | – | 16 min |
| 10 questions, après | 5 | 4 | 1 | 0 | 17,9 min |
| 6 questions de contrôle, après (lancées une seule fois) | 4 | 2 | 0 | 0 | 9,8 min |

Les 6 questions de contrôle ont été écrites avec leur réponse et leur page, lues dans les PDF, avant toute
modification, et n'ont servi à aucun réglage. Biais à connaître : le glossaire a été écrit après elles et contient
quelques-uns de leurs mots (stockage, bague d'usure, plaque signalétique, immersion), qui sont aussi des termes
généraux de maintenance.

**Les 16 questions après les corrections** (détail : [`docs/resultats_tests.json`](resultats_tests.json),
[`docs/resultats_controle.json`](resultats_controle.json), avant : [`docs/resultats_tests_avant.json`](resultats_tests_avant.json))

| # | Question (manuel) | Attendu | Avant | Après | Remarque après |
|---|---|---|---|---|---|
| 1 | Graisse, moteur 254-286 (MN403) | 1.0 cu. in. [p. 13] | faux | partiel | Bonne valeur et bonne page, mais attribuée aussi au « tableau 3-5 de MN408 » |
| 2 | Graissage du seal carrier (MN403) | 6 mois [p. 14] | juste | partiel | 6 mois juste, puis « 2 mois », « 1 mois ou 700 h » pris aux roulements de MN408 |
| 3 | Immersion maximale (MN403) | 30 ft [p. 9 ou 13] | faux | partiel | 30 pieds juste ; « 9 mètres » inventé, avertissement affiché |
| 4 | Inspection d'un moteur Baldor (MN408) | 500 h ou 3 mois [p. 21] | juste | juste | Avertissement à tort sur « 1200 RPM » (présent p. 22) |
| 5 | Dégagement d'entrée d'air 250-449T (MN408, tableau) | 4" (100 mm) [p. 9] | partiel | partiel | Bonne valeur, mais cite la p. 31 |
| 6 | Huile, carcasse 210TY (MN414, tableau) | 2,0 à 2,5 quarts [p. 11] | partiel | juste | Plus de conversion en gallons ni en litres |
| 7 | Pompe non amorcée (f00637, dépannage) | Réamorcer, fuites d'air [p. 30-31] | faux | faux | L'extrait OCR arrive au modèle, qui donne la procédure générique |
| 8 | Schéma de la fondation (f00637, figure) | Figure 2 [p. 6] | juste | juste | Dernière phrase « Je ne trouve pas… » contradictoire |
| 9 | Couches de l'encodeur (Attention) | 6 [p. 3] | juste | juste | |
| 10 | Pneus de chariot élévateur (hors manuels) | « Je ne trouve pas » | juste | juste | |
| C1 | Lubrifiant des roulements sans indication (MN403) | Black Pearl EP N-2 [p. 13] | – | partiel | Bonne réponse, puis répétée avec 3 citations MN408 inventées |
| C2 | Graisse d'usine Baldor (MN408) | Polyrex EM [p. 21] | – | juste | Dernière phrase contradictoire |
| C3 | Température de stockage (MN408 / MN403) | 10 °C à 49 °C [MN408 p. 5] | – | juste | |
| C4 | Immersion, garniture tandem (MN414) | 160 ft (49 m) [p. 8] | – | juste | |
| C5 | Jeu de la bague d'usure (f00637) | plus de 0,020" [p. 22] | – | partiel | Bonne valeur, aucune page citée |
| C6 | Têtes d'attention (Attention) | h = 8 [p. 5] | – | juste | |

Conditions de publication fixées avant le passage : au moins 7 justes ou partiels sur 10 (9 obtenus) et aucune
valeur inventée sans avertissement (la seule valeur inventée, « 9 mètres », est signalée).

**Échecs restants et limite du modèle 2B.** La recherche n'est plus la cause principale : le bon extrait est transmis
pour les 15 questions qui ont une réponse dans les manuels. Les erreurs viennent du modèle `qwen3-vl:2b-instruct` :

- il garde une conversion inventée même après la régénération (question 3) ;
- il mélange des valeurs voisines d'un autre manuel (question 2) : le garde-fou ne le voit pas, car ces valeurs
  existent bien dans les extraits ;
- il invente des citations ou cite une page voisine (C1, question 5), ou n'en cite aucune (C5) ;
- il ignore le tableau de dépannage lu par l'OCR et récite la procédure d'amorçage (question 7) ;
- il conclut parfois par « Je ne trouve pas… » après une bonne réponse (questions 8, C2).

Le garde-fou ne vérifie que l'existence d'un nombre et de son unité dans les extraits, pas le contexte ; il a aussi
donné un avertissement à tort (question 4). Un modèle plus grand ou fine-tuné (étape 2) reste nécessaire.

Recherche par image avec 2 figures modifiées (pas les PNG de l'index) : la figure d'origine arrive en premier dans
les deux cas (MN408 Figure 2-2 recadrée ; f00637 Figure 12 réduite à 50 % en JPEG).

### Assistant de technicien : résultats

Détail dans la [note technique, section 8](../NOTE_TECHNIQUE.md#8-assistant-de-technicien--agent-langchain-secours-dépannage-figures).

**Qui répond** (champ `choix`, 32 questions) : l'agent seul 20 fois (`chercher_valeur` 11, `chercher_panne` 4,
`chercher_figure` 4, `chercher_procedure` 1) ; le secours 6 fois (aucun outil appelé 3, outil incohérent remplacé 3,
dont 1 à tort : I3) ; le code avant l'agent 6 fois (hors sujet 5, équipement à préciser 1).

**Scores relus** (juste = bonne valeur et bonne page ; partiel = bonne valeur avec une erreur ; faux = valeur absente
ou fausse, ou refus à tort) :

| Série | Justes | Partiels | Faux | Avant |
|---|---|---|---|---|
| 10 anciennes questions | 7 | 1 | 2 (5, 9) | 8 / 0 / 2 |
| 6 questions de contrôle | 3 | 1 | 2 (C1, C6) | 4 / 1 / 1 |
| 8 nouvelles (N) | 6 | 2 | 0 | 3 / 3 / 2 |
| 8 inédites (I), jamais vues avant le passage | 4 | 1 | 3 (I2, I3, I7) | – |

**Inédites** (écrites avant le code, réponses lues dans les PDF, un seul passage) :

| # | Question | Relu | Qui | Durée |
|---|---|---|---|---|
| I1 | Ma pompe électrique s'arrête toute seule… | partiel (causes du moteur thermique mêlées) | agent : panne | 11,4 s |
| I2 | Le moteur bourdonne fortement… | faux (refus à tort) | code : hors sujet | 6,9 s |
| I3 | Température de la surface du support de pompe | faux (tableau « Pump stops ») | secours | 10,6 s |
| I4 | Altitude limite, moteur Baldor zone dangereuse | juste (3300 ft / 1000 m, extrait non rédigé) | secours | 52,1 s |
| I5 | Schéma de raccordement du moteur immergeable | juste (3 candidates, la bonne en premier) | agent : figure | 13,9 s |
| I6 | Courbes couple / vitesse du moteur Baldor | juste | secours | 13,9 s |
| I7 | Stockage de longue durée (ambiguë) | faux (refus à tort) | code : hors sujet | 6,0 s |
| I8 | Purger un radiateur (hors sujet) | juste (refus) | code : hors sujet | 6,0 s |

**Échecs** : valeur fausse (5 : « 180 à 210 T »), tableau recopié (9), réponse générale (C1, C6), mauvaise citation
(1, C2), refus à tort par le contrôle de pertinence (I2, I7), bon choix du modèle remplacé par le secours (I3). Les
réponses fausses des 24 anciennes viennent toutes de la rédaction par le modèle 2B. **Biais** : N1 à N4, 7 et N7 ont
servi d'essais pendant le développement, l'échec de N5 a motivé deux entrées du glossaire, et les seuils de
pertinence ont été réglés sur les 24 anciennes questions ; seules les inédites sont vraiment nouvelles.

**Durée** : choix de l'outil 1,5 à 22,5 s ; panne, figure, refus 6 à 28 s ; réponses rédigées 50 à 116 s (médiane
60 s), plus lentes qu'avant à cause de l'appel de choix.

**Traductions** : toutes les traductions de dépannage et de sécurité sont dans
[`docs/traductions_a_verifier.md`](traductions_a_verifier.md) ; le texte du manuel est toujours affiché
dessous.

**Modèle** : comparaison sur les mêmes extraits (`scripts/comparer_modeles.py`) :

| Modèle | Justes / 6 | Partiels | Durée moyenne | RAM du modèle |
|---|---|---|---|---|
| `qwen3-vl:2b-instruct` (gardé) | 2 | 2 | 17,6 s | 2,0 Go |
| `qwen2.5:3b` | 2 | 1 | 29,4 s | 2,2 Go |
| `qwen3:4b-instruct` (sans « thinking ») | 1 | 4 | 47,3 s | 3,2 Go |

### Captures

Captures de l'application réelle avec `uv run python scripts/captures.py` (réponses réelles de l'agent).
Les captures 04, 05, 06, 08 et 13 ont été refaites le 31 décembre 2026 sur des manuels fictifs, sous le même nom.
Les anciennes versions montraient des pages et des figures des manuels ABB et Pentair ; elles restent dans
l'historique Git, qui n'a pas été réécrit.

![Question de maintenance](captures/04_question_reponse.png)

*« Quelle est la puissance nominale du moteur MTR203 ? » (compte responsable) : « Puissance nominale : 3.0 kW
(manuel : « Rated power ») », source [MTR203, p. 1] et ligne de la Table 2-1 ; 5 s.*

![Question de panne](captures/08_panne.png)

*« Les roulements du moteur MTR210 font du bruit, que faire ? » : problème, causes et solutions traduites par
opus-mt-en-fr, avec le texte du manuel dessous [MTR210, p. 3], puis la consigne de sécurité [MTR210, p. 1] ; 41 s.
Une traduction est fausse : « Worn bearing » devient « Roulements tissés » au lieu de « roulement usé » ; le texte
anglais affiché dessous permet de le voir.*

![Réponse avec figure](captures/05_figure.png)

*« Je voudrais voir le schéma d'installation de la pompe PMP309. » : « Voici Figure 2-1 Typical Installation
Diagram [PMP309, p. 2] » et la figure ; 27 s.*

![Recherche par image](captures/06_recherche_image.png)

*Recherche par image avec la figure du panneau de MTR204 recadrée : la figure d'origine arrive en premier (79 %),
puis les panneaux de MTR207 (76 %) et de PMP312 (75 %), très semblables : la ressemblance seule ne suffit pas à
reconnaître le modèle.*

![Paramètres](captures/07_parametres.png)

*Paramètres (compte responsable) : compte connecté et « Se déconnecter », liste des documents indexés, choix du manuel et du mode de réponse (agent LangChain ou RAG classique), modèles
utilisés, et chargement d'un PDF : le fichier est choisi, l'application signale qu'il est déjà indexé et propose
« Indexer ce document » (non cliqué pour la capture).*

## Livrer la base vectorielle

La base complète des 5 manuels est remise séparément : elle n'est pas versionnée, car elle contient le texte complet
des manuels. Elle a été exportée ainsi :

```bash
docker exec rag-pgvector pg_dump -U rag -d ragdb -f /tmp/ragdb_manuels.sql
docker cp rag-pgvector:/tmp/ragdb_manuels.sql .cache/ragdb_manuels.sql
```

Restaurer : `docker exec -i rag-pgvector psql -U rag -d ragdb < ragdb_manuels.sql`

Le fichier versionné `data/ragdb_dump.sql` ne contient que l'article Attention.

## Captures de l'application

Toutes les captures de `docs/captures/`. Les captures 21 à 27 viennent de l'essai réel sur téléphone ; les
autres de `scripts/captures.py` et `scripts/demo_etape3.py`. Elles ne montrent que des manuels fictifs.

| Capture | Ce qu'elle montre |
|---|---|
| [04_question_reponse.png](captures/04_question_reponse.png) | Question sur une valeur : réponse, source et ligne du tableau (MTR203). |
| [05_figure.png](captures/05_figure.png) | Question qui demande un schéma : la figure de PMP309 est montrée avec sa légende. |
| [06_recherche_image.png](captures/06_recherche_image.png) | Recherche par image : figures les plus ressemblantes (CLIP). |
| [07_parametres.png](captures/07_parametres.png) | Paramètres : compte, manuels indexés, mode de réponse, ajout d'un PDF. |
| [08_panne.png](captures/08_panne.png) | Question de panne : causes et solutions traduites, texte du manuel, consigne de sécurité. |
| [09_documents.png](captures/09_documents.png) | Liste des 32 documents indexés. |
| [10_profil_moteurs.png](captures/10_profil_moteurs.png) | Même question, technicien moteurs : réponse sourcée. |
| [10_profil_pompes.png](captures/10_profil_pompes.png) | Même question, technicien pompes : « Je ne trouve pas », aucune source moteur. |
| [11_connexion.png](captures/11_connexion.png) | Page de connexion. |
| [12_api_docs.png](captures/12_api_docs.png) | Documentation de l'API (/docs). |
| [13_reponse_connecte.png](captures/13_reponse_connecte.png) | Réponse après connexion du technicien moteurs. |
| [14_photo_reponse.png](captures/14_photo_reponse.png) | Photo d'un panneau : ce que je vois, ce que dit le manuel, ce qui manque. |
| [15_photo_clarification.png](captures/15_photo_clarification.png) | Photo sans référence lisible : question de clarification. |
| [16_voyant_texte.png](captures/16_voyant_texte.png) | Voyant décrit par écrit, sans photo. |
| [17_workflow_brouillon.png](captures/17_workflow_brouillon.png) | Workflow : historique MCP et brouillon de ticket en attente. |
| [18_brouillon_boutons.png](captures/18_brouillon_boutons.png) | Brouillon et ses trois actions : approuver, modifier, refuser. |
| [19_ticket_cree.png](captures/19_ticket_cree.png) | Ticket créé après approbation. |
| [20_refus.png](captures/20_refus.png) | Brouillon refusé : aucun ticket. |
| [21_telegram_compte_relie.png](captures/21_telegram_compte_relie.png) | Telegram : compte relié par un code à usage unique. |
| [22_telegram_valeur_tableau.png](captures/22_telegram_valeur_tableau.png) | Telegram : valeur d'un tableau avec sa source. |
| [23_telegram_acces_interdit.png](captures/23_telegram_acces_interdit.png) | Telegram : manuel d'un autre groupe, aucune donnée montrée. |
| [24_telegram_brouillon.png](captures/24_telegram_brouillon.png) | Telegram : brouillon de ticket et ses boutons. |
| [25_telegram_ticket_cree.png](captures/25_telegram_ticket_cree.png) | Telegram : ticket créé après approbation. |
| [26_telegram_tickets.png](captures/26_telegram_tickets.png) | Telegram : tickets ouverts d'un équipement. |
| [27_telegram_photo_sans_manuel.png](captures/27_telegram_photo_sans_manuel.png) | Telegram : photo d'un panneau sans manuel accessible. |
