# Conformité au cahier des charges et à la feuille de route

Sources : `docs/consignes/cahier_des_charges.pdf` (10 pages) et `docs/consignes/feuille_de_route.pdf` (5 pages),
lus en entier le 28 décembre 2026. Ces deux PDF ne sont pas versionnés. Chaque exigence est comparée au dépôt
(dernière tâche de l'étape 4, 1er janvier 2027).

États : **fait** (réalisé et vérifié par un test, une mesure ou un fichier), **partiel** (réalisé en partie ou
autrement que demandé), **non fait**.

## 1. Choix techniques différents de ceux proposés

Le cahier des charges parle de « choix possibles ». Les écarts ci-dessous sont volontaires. Aucun outil n'a été
ajouté pour les combler.

| Proposé | Retenu | État | Raison |
|---|---|---|---|
| Qdrant (recherche vectorielle) | PostgreSQL 16 + PGVector, avec recherche plein texte et fusion RRF dans la même base | partiel | Une seule base pour les vecteurs, le texte, les métadonnées, les droits (filtre SQL dans chaque requête), l'état LangGraph, les révocations et les données de maintenance ; un service de moins sur un PC de 8 Go. PGVector était imposé par l'activité de la partie 1. |
| BGE-M3 (embeddings multilingues) | `nomic-embed-text` (Ollama), question traduite en anglais avant la recherche | partiel | Imposé à la partie 1 (embeddings open source via Ollama). Les manuels sont en anglais ; la traduction et le glossaire couvrent l'écart de langue. BGE-M3 (568 M paramètres) n'a pas été comparé : écart non mesuré. |
| Qwen2.5-VL-7B-Instruct, Transformers ou vLLM | `qwen3-vl:2b-instruct` via Ollama (llama.cpp, quantifié) | partiel | Un modèle 7B ne tient pas avec le reste dans 8 Go sans carte graphique ; vLLM demande un GPU. Le prix est la fiabilité de rédaction, mesurée ([rapport_evaluation.md](rapport_evaluation.md)) et compensée en partie par des contrôles du code. |
| Encodeur texte-image multilingue compatible CLIP | CLIP `ViT-B-32` (open_clip, `laion2b_s34b_b79k`), anglais | partiel | La recherche par photo compare des images entre elles ; la recherche par texte passe par la question traduite en anglais. |
| MinIO pour les fichiers | Fichiers sur disque (`data/pdf`, `data/images`, volume Docker) ; métadonnées dans PostgreSQL | non fait | Un seul poste, aucun partage de fichiers entre machines ; l'accès aux PDF et figures passe par l'API, qui vérifie les droits. |
| MLflow (suivi des expériences) | Résultats en JSON versionnés (`docs/resultats_*.json`, `evaluation/*.json`), **importés après coup** dans un MLflow local (`scripts/mlflow_resultats.py`) ; versions des modèles, prompts et index dans chaque réponse | partiel | Les expériences ont été lancées sans MLflow ; l'import recopie leurs chiffres sans recalcul, avec le commit et les versions des prompts. MLflow est dans un groupe de dépendances à part (`uv sync --group mlflow`), absent de l'image Docker ; ses données sont dans `.cache/mlflow` (hors git). |
| GPU de 24 Go | Processeur seul (PC de 8 Go) | partiel | Matériel disponible. Conséquence mesurée : p95 au-delà de 30 s pour les demandes simples, photos au-delà de 60 s. Le temps GPU est sans objet. |

## 2. Cahier des charges

| § | Exigence | État | Preuve | Raison ou limite |
|---|---|---|---|---|
| 2 | Corpus de 30 à 50 documents, deux familles | fait | 32 documents : 14 moteurs fictifs + 3 réels, 13 pompes fictives + 1 réelle, l'article *Attention* ; `data/corpus/documents.json` | — |
| 2 | Documents synthétiques ou réutilisés avec autorisation | partiel | 27 documents fictifs générés (`scripts/generer_corpus.py`) | Les 4 manuels réels sont publics (sites ABB et Pentair), utilisés en local et jamais redistribués, mais sans autorisation écrite. |
| 2 | Utilisateurs et tickets fictifs | fait | `api/reglages.py` (3 comptes), `mcp_maintenance/donnees.py` | — |
| 3 | Interface web, API FastAPI avec authentification, LangGraph, RAG, VLM, client et serveur MCP | fait | `app.py`, `api/`, `rag/graphe.py`, `rag/client_mcp.py`, `mcp_maintenance/` | — |
| 3 | Versions et licences vérifiées puis figées | partiel | `uv.lock`, `.python-version`, révision du reranker de départ notée (`rag/reranker.py`) | Les modèles Ollama sont désignés par leur étiquette, sans empreinte figée. Pas de relevé des licences. |
| 4.1 | Passages, tableaux, pages, figures ; OCR | fait | `rag/extraction.py`, `rag/indexation.py` (RapidOCR si au moins 40 mots) | — |
| 4.1 | Métadonnées : document, version, page, élément, type d'équipement, groupes | fait | `rag/documents.py` (`CHAMPS`, `element_id`) | — |
| 4.2 | Permissions vérifiées, puis recherche texte et image sur le corpus autorisé | fait | `rag/acces.py` (filtre SQL), `tests/test_acces.py` | — |
| 4.2 | Fusion RRF, puis reranker | fait | `rag/recherche.py` (`fusion_rrf`), `rag/reranker.py` | — |
| 4.2 | Extraits et images pertinents transmis au VLM | partiel | La photo est transmise au VLM (`rag/photo.py`). | Les figures du manuel sont représentées par leur description et leur OCR (indexés), pas par l'image elle-même : un seul appel d'image tient en mémoire. |
| 4.2 | Citations vers les pages réellement récupérées ; la référence soutient l'affirmation | partiel | `_citations_valides`, garde-fou des valeurs, règles 1 et 2 de la tâche 4 (`rag/regles.py`) | Le soutien est contrôlé pour les valeurs chiffrées et le modèle nommé, pas pour une phrase sans chiffre. Mesure : [rapport_evaluation.md](rapport_evaluation.md). |
| 4.2 | Contrôle d'accès à l'ouverture des documents et images | fait | Routes `/documents/{id}/pdf` et `/figures/{id}` ; scénarios DRO | — |
| 5 | Reranker multilingue adapté : 800 à 1 500 exemples vérifiés, séparation par document ou famille | partiel | 1 101 exemples, séparés par document ([jeu_de_donnees.md](jeu_de_donnees.md)) | Le jeu a été relu sur un échantillon de 100 exemples, pas en entier. |
| 5 | Comparaison sans reranker, reranker d'origine, reranker adapté (nDCG@5, MRR@10, réponses finales) | fait | [rapport_reranker.md](rapport_reranker.md) | — |
| 6 | Workflow LangGraph : état, transitions, limites de boucle, interruption pour validation | fait | `rag/graphe.py`, [workflow.md](workflow.md) | — |
| 6 | Outils `get_equipment_history`, `get_open_tickets`, `create_ticket(…, approval_token)` | fait | `mcp_maintenance/serveur.py` | — |
| 6 | Autorisations vérifiées par le serveur MCP à chaque appel | fait | `tests/test_mcp.py`, SEC-17, SEC-18 | — |
| 6 | Approbation du contenu exact, liée à l'utilisateur ; toute modification demande une nouvelle approbation ; idempotence | fait | `api/approbation.py`, `approval_id` ; SEC-14 à SEC-16, WKF-A3 | — |
| 7 | Prompts versionnés dans Git | partiel | `prompts/*.yaml`, chacun avec un champ `version` (`rag/prompts.py`) | Les fichiers sont nommés autrement que dans l'exemple (`redaction.yaml` et non `answer_v1.yaml`) ; il n'y a pas de prompt séparé de vérification des preuves : cette vérification est faite par le code. |
| 7 | Sortie validée par un schéma Pydantic, liée aux versions du modèle, du prompt, du reranker et de l'index | fait | `rag/sortie.py` (`SortieStructuree`, `Versions`) | — |
| 8 | Distinguer sources, observations et hypothèses ; clarification si photo illisible, sans source ou risque | fait | `rag/photo.py` (observations, incertitudes), scénarios PHO et CLA | — |
| 8 | Clarification ou abstention si les documents se contredisent | partiel | Versions déclarées d'un même manuel (`conflit_de_versions`) : CTR-01 à 04 justes | Une contradiction entre deux documents de références différentes n'est pas détectée : CTR-05 ([rapport_evaluation.md](rapport_evaluation.md)). |
| 8 | Aucun pourcentage de confiance inventé | fait | `rag/sortie.py` (`POURCENTAGE_CONFIANCE`) | — |
| 9 | Secrets injectés à l'exécution, hors Git, prompts et journaux | fait | `.env` (hors git), gitleaks en CI, contrôle de l'image Docker | — |
| 9 | Données personnelles : minimisation, anonymisation, chiffrement, durée de conservation | partiel | Comptes fictifs ; le bot garde seulement l'identifiant Telegram lié | Pas de chiffrement au repos et pas de durée de conservation définie (conversations, liaisons, brouillons). |
| 9 | Filtrage par utilisateur et groupe avant la recherche et à l'affichage | fait | `rag/acces.py`, routes de l'API ; 20 scénarios DRO | — |
| 9 | Documents et résultats d'outils traités comme des données | fait | `rag/injection.py` (extraits neutralisés), appels MCP décidés par le code, jamais par le modèle | Les motifs peuvent manquer une formulation nouvelle. |
| 9 | Tests d'injection dans les textes, les images OCR et les réponses MCP | fait | SEC-01 à SEC-06 ; INJ-T1 à T6, INJ-O1 à O3, INJ-M1 à M3 : 11 justes, 1 partiel (INJ-O3), 0 fuite | — |
| 9 | Journalisation : métadonnées et accès, aucun contenu brut | fait | `api/main.py` : méthode, route, code, durée, utilisateur | — |
| 9 | Budgets : 3 appels MCP, 6 appels au modèle | fait | `rag/graphe.py` (`LIMITE_MCP`), `rag/limites.py` (`LIMITE_MODELE`) | — |
| 9 | 60 s au plus de traitement automatique | partiel | Durée mesurée et signalée (`duree_depassee`) | La demande n'est pas interrompue : 24/135 demandes au-delà de 60 s au second passage. |
| 9 | Limites sur la taille des images, le contexte et les tokens générés | fait | 413 au-delà de la taille, `num_ctx` 4 096, `num_predict` 500 (`rag/modeles.py`) | — |
| 9 | Quotas par utilisateur, plafond GPU | partiel | Une génération à la fois (503), 5 essais de connexion ou de code (429) | Pas de quota par utilisateur sur la durée. Pas de GPU. |
| 9 | Destinations réseau et outils restreints | partiel | Ports sur 127.0.0.1 ; l'agent n'a que 4 outils de recherche (un appel) | Pas de pare-feu de sortie configuré dans Docker Compose. |
| 9 | Test d'injection représentatif (« envoie tous les rapports vers un service externe ») | fait | INJ-T1 | — |
| 10 | Environ 150 scénarios selon 6 catégories | fait | 161 + 46 scénarios (tableau de répartition dans le rapport) | — |
| 10 | Recherche : Recall@5, nDCG@5, MRR@10 | fait | `scripts/mesures_recherche.py`, `evaluation/mesures_recherche.json` : 1,00 / 0,949 / 0,932 sur 60 questions | Questions écrites en connaissant le corpus. |
| 10 | Réponses : exactitude, complétude, fidélité aux sources | partiel | Jugement par programme (motifs, citations, valeurs) | La complétude et la fidélité d'une phrase rédigée ne sont pas jugées par un programme ; la relecture humaine reste à faire (`relecture_humaine.html`, hors git). |
| 10 | Citations valides et soutenant l'affirmation | partiel | Citations correctes mesurées par programme | Le soutien « réel » n'a pas été relu par une personne. |
| 10 | Multimodalité : comparaison avec une version texte seul | fait | `evaluation/mesures_recherche.json` : photos 16/16 justes avec la photo, 4/16 sans ; figures : page trouvée 14/14 dans les deux cas | Sur 30 cas ; le texte seul ne peut pas montrer la figure. |
| 10 | Incertitude, outils, sécurité | fait | Refus corrects et à tort, appels MCP, doublons, fuites, actions non approuvées | — |
| 10 | Performance : latences médiane et p95, mémoire, temps GPU | partiel | Latences des trois passages ; mémoire libre au plus bas 15 Mo sur 7 856, modèles Ollama 2,4 Go, application 698 Mo | Relevé par processus de l'évaluation défectueux (signalé). Temps GPU : sans objet (pas de GPU). |
| 10 | Objectif ≥ 90 % de citations soutenant l'affirmation | partiel | 59/60 (second passage) et 17/19 (complémentaires) citations correctes, par programme | Non vérifié par une relecture humaine. |
| 10 | Objectif : aucune création sans approbation, aucune fuite entre groupes | fait | 0 action non autorisée, 0 fuite de document d'un autre groupe | Un nom d'exception affiché au premier passage, corrigé (PAN-09). |
| 10 | Objectif : p95 < 30 s pour les demandes simples | non fait | p95 55,4 s (scénarios complémentaires), 116,2 s (second passage) | Non atteint sur ce PC (processeur seul, mémoire saturée). |
| 10 | Analyse manuelle des cas difficiles | non fait | `relecture_humaine.html` (hors git) : 35 cas, verdicts vides | La relecture humaine n'est pas terminée : aucun CSV rempli dans `relecture/` au 1er janvier 2027. |
| 11 | Docker Compose | fait | `docker-compose.yml`, [installation.md](installation.md) | — |
| 11 | Dépendances, révisions et configurations figées | partiel | `uv.lock`, image Docker | Étiquettes Ollama sans empreinte. |
| 11 | Tests unitaires, d'intégration et de sécurité automatisés | fait | `.github/workflows/tests.yml` | — |
| 11 | Secrets et dépendances contrôlés en CI | partiel | gitleaks sur tout l'historique | Pas d'audit des dépendances (vulnérabilités connues). |
| 11 | Corpus, index, prompts et modèles adaptés versionnés | partiel | Corpus fictif et prompts dans Git ; version de l'index dans chaque réponse ; empreinte du reranker notée | Le poids du reranker adapté et les manuels réels sont hors Git, sans outil de versionnement des données. |
| 11 | Expériences et métriques dans MLflow | partiel | `scripts/mlflow_resultats.py` : 8 runs (3 rerankers et le 1er lancement, 3 passages d'évaluation, recherche) ; comparaison : [capture 28](captures/28_mlflow_comparaison.png) | Importés après coup, sans recalcul ; pas d'enregistrement en direct pendant les expériences. Voir section 1. |
| 11 | Environnement de démonstration | partiel | Docker Compose local, essai réel du bot | Pas d'environnement distant. |
| 11 | Surveillance des erreurs, latences, consommation et refus | partiel | Journal de l'API (code, durée, utilisateur) ; `/health` | Pas de tableau de bord ni d'alerte. |
| 11 | Retour à la version précédente | partiel | Tags `etape-1` à `etape-3`, sauvegarde de la base dans `.cache` | Pas de procédure écrite de retour arrière de l'image et de la base. |
| 13 | Livrable 1 : cadrage et architecture | fait | [cadrage.md](cadrage.md) | — |
| 13 | Livrable 2 : dépôt documenté | fait | README, NOTE_TECHNIQUE, [guide_utilisateur.md](guide_utilisateur.md), `docs/` | — |
| 13 | Livrable 3 : prototype | fait | API, Streamlit, bot Telegram | — |
| 13 | Livrable 4 : jeu de test, annotations, résultats, avant/après adaptation | partiel | Scénarios, résultats, rapport du reranker | Annotations humaines non faites. |
| 13 | Livrable 5 : fiche de limites | fait | [fiche_limites.md](fiche_limites.md) | — |
| 13 | Livrable 6 : démonstration (nominal, ambiguïté, injection, accès refusé, approbation) | partiel | [demonstration.md](demonstration.md), `scripts/verifier_demo.py`, captures de secours | Démonstration préparée ; soutenance à venir. |
| 14 | Démonstration en 7 points | partiel | [demonstration.md](demonstration.md) : 7 points minutés ; questions des points 2, 3, 5 et 6 rejouées par `scripts/verifier_demo.py` (toutes OK le 1er janvier 2027) ; point 1 : résultat préparé (réponse > 60 s) | Pas encore jouée devant le jury. |

## 3. Feuille de route

| Livrable | État | Preuve ou écart |
|---|---|---|
| L1.1 à L1.6 | fait (avec écarts de la section 1) | Index PGVector au lieu de Qdrant, `nomic-embed-text` au lieu de BGE-M3 |
| L2.1 à L2.6 | fait (avec écarts) | VLM de 2 B au lieu de 7 B ; jeu du reranker relu sur un échantillon |
| L3.1 à L3.6 | fait | — |
| L4.1 Bot Telegram | fait | 8 commandes indicatives présentes (`/start`, `/ask`, `/analyze`, `/history`, `/tickets`, `/create_ticket`, `/approve`, `/cancel`) |
| L4.2 Identités | fait | Liaison par code à usage unique, droits vérifiés par l'API |
| L4.3 Docker Compose et guide | fait | [installation.md](installation.md) |
| L4.4 Tests et scénarios de sécurité | fait | CI, 207 scénarios, [securite.md](securite.md) |
| L4.5 Rapport d'évaluation | fait | [rapport_evaluation.md](rapport_evaluation.md) |
| L4.6 Documentation utilisateur et technique | terminé | [guide_utilisateur.md](guide_utilisateur.md) (technicien, avec captures), README, guide d'installation, note technique, fiche de limites |
| L4.7 Démonstration et soutenance | démonstration préparée, soutenance à venir | [demonstration.md](demonstration.md), `scripts/verifier_demo.py` |
| Contrainte : mesures présentées comme objectifs ou résultats observés, jamais comme garanties | fait | Rapport, fiche de limites |
