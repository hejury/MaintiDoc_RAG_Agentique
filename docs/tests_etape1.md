# MaintiDoc — Rapport de tests de l'étape 1 (livrable L1.6)

Mesures du 26/12/2026, sur le PC du projet (8 Go de RAM, sans GPU).
- Base : PostgreSQL 16 + PGVector (Docker), 32 documents.
- Modèle de rédaction : `qwen3-vl:2b-instruct` via Ollama ; embeddings : `nomic-embed-text`.

Tous les chiffres viennent de vrais passages : aucune réponse n'est écrite en dur et aucune question n'a été
modifiée pour réussir.

## 1. Synthèse

| Série | Commande | Tests | Résultat | Durée |
|---|---|---|---|---|
| Tests rapides (sans modèle de rédaction) | `uv run pytest -m "not modele"` | 84 | **84 réussis** | 1 min 55 |
| Tests longs (vrai modèle à travers l'API) | `uv run pytest -m modele` | 3 | **3 réussis** | 3 min 12 |
| Tout | `uv run pytest` | 87 | **87 réussis** | 4 min 31 |

Prérequis :
- base démarrée (`docker compose up -d`) et Ollama lancé ;
- tests rapides : seul `nomic-embed-text` est utilisé, plus CLIP pour deux tests ;
- tests longs : `qwen3-vl:2b-instruct`, le modèle de rédaction.

Les tests de l'API ont leurs propres secret et mots de passe, tirés au hasard à chaque session. Ils ne lisent pas
`.env` et ajoutent leurs PDF dans un dossier temporaire, jamais dans `data/pdf/`.

Les questions de qualité (sections 4 et 5) ne sont pas des tests pytest : elles appellent l'agent réel et leurs
réponses sont relues à la main (`tests_questions.py`, `scripts/rangs.py`).

## 2. Ce qui est testé

| Domaine | Fichier | Tests | Ce qui est vérifié |
|---|---|---|---|
| Ingestion | `tests/test_acces.py` | 3 | Chaque ligne (texte, tableau, figure, dépannage, CLIP) a ses 8 métadonnées ; `element_id` uniques ; métadonnées identiques à `data/corpus/documents.json` ; ligne de contexte en tête du texte indexé, absente du texte rendu |
| Recherche | `tests/test_acces.py` | 17 | Recherche hybride par profil et par type (texte, tableau, figure, dépannage) ; vectorielle et plein texte ; filtre placé avant le classement (10 résultats de pompes pour une requête qui vise un moteur) ; vocabulaire, termes et figures par profil ; CLIP par texte et par photo |
| Citations et versions | `tests/test_acces.py`, `tests/test_recopie.py` | 2 + 7 | `[MTR205 v2, p. 2]` ; citation ambiguë retirée ; version précisée ou demandée ; pas de question si la valeur est la même ; blocs recopiés et séparateur de page retirés ; procédures en étapes jamais coupées |
| Droits d'accès | `tests/test_acces.py` | 19 | Liste des documents par profil ; document sans groupe ; PDF et image interdits traités comme absents ; référence interdite non reconnue dans la question ; message « moteur ou pompe ? » limité aux documents visibles ; aucun résultat sans profil ; mémoire et caches séparés ; interface Streamlit après déconnexion et connexion d'un autre compte |
| API | `tests/test_api.py` | 36 | Démarrage refusé sans secret ; mots de passe hachés ; connexion juste, fausse, trop d'essais ; jeton absent (9 routes), expiré, modifié, « alg: none », révoqué ; changement de profil refusé ; PDF, figure et document interdits = 404 d'un inexistant ; conversation d'un autre utilisateur ; ajout refusé à un technicien ; fichiers invalides ou trop grands ; une génération à la fois ; délai ; erreur interne sans détail ; ni question ni photo dans le journal |
| Bout en bout | `tests/test_api_modele.py` | 3 | Vrai modèle à travers l'API : droits respectés dans les sources, figures et citations ; aucun chemin local |

L'extraction des PDF est contrôlée par un script, hors pytest : `uv run python test_extraction.py` (texte,
tableaux et figures de chaque PDF de `data/pdf/`).

## 3. Tests longs : réponses réelles

| Compte | Question | Réponse obtenue | Outil | Durée |
|---|---|---|---|---|
| tech.moteurs | Quelle quantité d'huile faut-il pour un moteur submersible de carcasse 210TY ? | « D'après le tableau du manuel : Frame Size : **210TY** · Oil Spec : **4824-18-AF** · Min. Quarts : **2.0** · Max. Quarts : **2.5** [MN414, p. 11] » : le modèle avait recopié le tableau et la page, et le code a écrit la ligne | agent : chercher_valeur | 124 s |
| tech.moteurs | Le moteur ne démarre pas, que dois-je vérifier ? | Causes et vérifications traduites [MN403, p. 14], [MTR207, p. 3]…, puis la consigne de sécurité | agent : chercher_panne | 34 s |
| tech.pompes | Quel est l'intervalle de regraissage du moteur MTR207 ? | « Je ne trouve pas cette information dans les manuels. » MTR207 est interdit à ce compte, et aucune source moteur n'apparaît | agent : chercher_valeur, puis code (hors sujet) | 30 s |

Pour le technicien moteurs, la même question MTR207 donne 2500 h [MTR207, p. 2] (capture 10 du README).

## 4. Qualité des réponses par série (agent réel, réponses relues)

Une réponse est **juste** si elle donne la valeur attendue et cite la page attendue, sans valeur ni source fausse.
Elle est **partielle** si la valeur attendue est là, mais avec une erreur (conversion, valeur inventée, citation
fausse ou page attendue absente). Elle est **fausse** si la valeur attendue manque.

| Série | Fichier de résultats | Questions | Juste | Partiel | Faux |
|---|---|---|---|---|---|
| Questions de test 1 à 10 | `docs/resultats_tests.json` | 10 | 7 | 1 | 2 |
| Questions de contrôle C1 à C6 | `docs/resultats_controle.json` | 6 | 3 | 1 | 2 |
| Nouvelles questions N1 à N8 | `docs/resultats_nouvelles.json` | 8 | 6 | 2 | 0 |
| Questions inédites I1 à I8 | `docs/resultats_inedites.json` | 8 | 4 | 1 | 3 |
| Corpus fictif K3, K6, K10 | `docs/resultats_corpus.json` | 3 | 3 | 0 | 0 |
| Recherche par image | `docs/resultats_tests.json` | 2 | 2 | 0 | 0 |
| Vrai modèle à travers l'API | `tests/test_api_modele.py` | 3 | 3 | 0 | 0 |

Sur les 24 questions écrites à l'avance (1 à 10, C, N), on compte 16 justes, 4 partielles et 4 fausses. Les
inédites (I) sont plus dures : deux refus à tort par le contrôle de pertinence. K6 et K10 ont été reposées après les
métadonnées : K6 donne 25 bar [PMP312, p. 2] ; pour K10, le code montre les valeurs des deux versions et demande
l'édition.

Ces séries datent d'avant le contrôle des recopies (tâche 6). Seule la question 6 (huile, carcasse 210TY) a été
reposée depuis, dans les tests longs.

## 5. Rang du bon extrait (25 questions, sans modèle de rédaction)

`uv run python scripts/rangs.py` (`docs/rangs.json`) mesure le rang du premier extrait qui contient la réponse
attendue parmi les 50 premiers résultats, avec le profil responsable. « Avant » : sans la ligne de contexte.
« Après » : avec le contexte et le filtre d'accès, soit l'état final.

| Question | Avant | Après | | Question | Avant | Après |
|---|---|---|---|---|---|---|
| 1 | 5 | 3 | | C4 | 5 | 2 |
| 2 | 1 | **10** | | C5 | 1 | 1 |
| 3 | 33 | **34** | | C6 | 6 | **7** |
| 4 | 1 | 1 | | K1 | 1 | **2** |
| 5 | 1 | 1 | | K2 | 1 | 1 |
| 6 | 1 | 1 | | K3 | 1 | 1 |
| 7 | 1 | 1 | | K4 | 3 | 2 |
| 8 | 1 | 1 | | K5 | 5 | 1 |
| 9 | 8 | **11** | | K6 | > 50 | 12 |
| C1 | 10 | **21** | | K7 | > 50 | 25 |
| C2 | 1 | 1 | | K8 | 2 | 1 |
| C3 | 1 | 1 | | K9 | > 50 | 6 |
| | | | | K10 | 6 | 4 |

- Après les changements, 13 questions sur 25 ont le bon extrait en premier, et 20 dans les 5 premiers.
- Toutes les questions trouvent leur bon extrait dans les 50 premiers.
- Le contexte fait entrer K6, K7 et K9 dans les 50 premiers.
- Six questions baissent (en gras) : la ligne de contexte répète les mêmes mots dans tous les passages. Ces baisses
  sont mesurées et ne sont pas corrigées : la recherche n'a pas été réglée.

## 6. Échecs et limites

- **Aucun test pytest en échec** au dernier passage (87 sur 87).
- **Un défaut trouvé et corrigé** : le modèle recopiait un tableau puis la page autour (capture 13). Le code
  retire maintenant les blocs recopiés et ce qui suit un séparateur de page, sans changer la consigne du modèle.
  Le cas réel est gardé dans `tests/donnees/reponses_reelles.json`.
- **Réponses rédigées** : le modèle de 2 milliards de paramètres reste la limite principale. Sur les questions
  inédites : 4 justes sur 8, avec des valeurs fausses, des pages mal citées et des refus à tort.
- **Durée** : une réponse rédigée prend de 30 s à plus de 2 min. Le premier appel inclut le chargement du modèle.
- **Ce qui n'est pas couvert** :
  - indexation réelle d'un PDF par l'API (testée avec un faux indexeur, pour ne pas modifier la base) ;
  - recherche par photo à travers l'API avec le vrai CLIP (CLIP est testé directement dans `test_acces.py`) ;
  - charge à plusieurs utilisateurs ;
  - redémarrage de l'API : comptes et conversations sont en mémoire.
- **Corpus fictif** : il est plus régulier que les vrais manuels, donc les scores K sont optimistes.
- **Variabilité** : à température 0, la même question a donné une fois une réponse différente (capture 13 du
  26/12). Les réponses relues ne valent que pour un passage.
