# MaintiDoc — Note de cadrage (livrable L1.1)

## 1. Problématique

Quand une machine tombe en panne, le technicien doit trouver vite l'origine du problème et la bonne procédure. Or l'information est dispersée dans de nombreux manuels PDF, souvent longs et en anglais, avec des tableaux, des schémas et plusieurs versions. Chercher la bonne page sur le terrain prend du temps, et une valeur lue dans le mauvais manuel peut causer une erreur de maintenance.

Une recherche par mots-clés ne suffit pas : le technicien décrit un symptôme avec ses propres mots, en français, ou n'a qu'une photo d'un voyant ou d'un composant. Un chatbot généraliste ne convient pas non plus, car il peut inventer une réponse sans source.

La question du projet est donc : comment aider un technicien à trouver rapidement une information fiable et vérifiable dans des documents techniques multimodaux, sans remplacer son jugement ? MaintiDoc y répond en cherchant dans les manuels autorisés, en montrant la page et l'extrait utilisés, et en laissant toujours la décision au technicien.

## 2. Objectifs et utilisateurs

**Utilisateurs** : les techniciens de maintenance sur le terrain (moteurs électriques, pompes), puis leurs
responsables, qui valident les interventions.

**Objectifs** :

- trouver vite une information dans les manuels : une valeur (quantité de graisse, couple, dégagement), une
  procédure, un schéma ;
- aider au dépannage : à partir d'un symptôme décrit en français, montrer les causes possibles et les
  vérifications indiquées par le manuel, avec la consigne de sécurité ;
- toujours donner la source (`[manuel, p. N]`) et l'extrait du manuel, pour que le technicien vérifie ;
- dire « Je ne trouve pas cette information dans les manuels » plutôt qu'inventer.

## 3. Périmètre

| Inclus | Exclu |
|---|---|
| Questions en français sur des manuels en anglais | Pilotage ou commande d'une machine |
| Texte, tableaux et figures des PDF | Diagnostic garanti : l'outil aide, le technicien décide |
| Recherche par photo parmi les figures des manuels | Création d'un ticket ou d'un ordre de travail sans validation humaine |
| Lignes des tableaux de dépannage et consignes de sécurité | Documents sans droit d'usage |
| Ajout d'un PDF depuis l'interface | Réponse hors des manuels (connaissances générales du modèle) |

## 4. Corpus

Moteurs électriques et pompes.

- **Aujourd'hui** : 5 PDF, 115 pages : 3 manuels Baldor (moteurs AC, immergeables, submersibles), 1 manuel
  Pentair Berkeley (pompe centrifuge) et l'article *Attention Is All You Need* (document de départ de l'activité).
  Base : 197 passages, 19 tableaux, 44 figures, 28 symptômes de dépannage.
- **Corpus élargi (étape 1, tâche 3)** : 27 PDF fictifs ajoutés, générés depuis `data/corpus/fiches.json`
  (13 moteurs dont un en deux versions contradictoires, 13 pompes, 8 figures) : 32 documents au total.
- **Métadonnées (étape 1, tâche 4)** : une fiche par document dans `data/corpus/documents.json` (`document_id`,
  `titre`, `version`, `famille`, `modele`, `allowed_groups`), copiée sur chaque ligne de la base avec la page et un
  `element_id` stable.
- **Objectif** : 30 à 50 documents du même domaine, avec leurs droits d'usage vérifiés.

## 5. Architecture

### Existant (activité Classroom, partie 1)

```mermaid
flowchart LR
    PDF["PDF des manuels"] --> EXT["Extraction<br/>LlamaIndex + PyMuPDF"]
    EXT --> TXT["Texte et tableaux"]
    EXT --> IMG["Images et figures"]
    TXT --> EMB["Embeddings<br/>nomic-embed-text"]
    IMG --> DESC["Descriptions<br/>qwen3-vl 2B"]
    IMG --> CLIP["Vecteurs CLIP"]
    DESC --> EMB
    EMB --> PG[("PostgreSQL + PGVector")]
    CLIP --> PG
    UI["Streamlit"] --> AG["Agent LangChain<br/>4 outils + secours"]
    AG --> PG
    AG --> LLM["qwen3-vl 2B<br/>via Ollama"]
    AG --> UI
```

### Actuelle (étape 1 : API FastAPI et authentification)

```mermaid
flowchart LR
    UI["Streamlit<br/>connexion"] -- "HTTP + jeton JWT" --> API["API FastAPI<br/>127.0.0.1:8000"]
    API --> AUTH["Jeton vérifié<br/>profil du compte"]
    AUTH --> DROITS["Droits d'accès<br/>rag/acces.py"]
    DROITS --> AG["Agent LangChain<br/>4 outils + secours"]
    AG --> PG[("PostgreSQL + PGVector")]
    AG --> LLM["qwen3-vl 2B<br/>via Ollama"]
    API --> FICHIERS["PDF et figures<br/>autorisés"]
```

L'interface n'accède plus ni à la base, ni aux modèles, ni aux fichiers : elle n'appelle que l'API.

### Cible finale (feuille de route, à venir)

```mermaid
flowchart LR
    subgraph Clients
        WEB["Interface web"]
        TG["Bot Telegram"]
    end
    subgraph Serveur
        API["API FastAPI<br/>authentification"]
        DROITS["Droits d'accès<br/>par document"]
        GRAPHE["Agent LangGraph"]
        MCP["Outils MCP"]
    end
    subgraph DONNEES["Données"]
        PG[("PGVector<br/>30 à 50 documents")]
        JOURNAL[("Journal des questions")]
    end
    LLM["Modèle de rédaction<br/>et de vision, Ollama"]
    RERANK["Petit reranker multilingue<br/>adapté à la maintenance"]
    HUMAIN["Validation humaine"]
    TICKET["Ticket de maintenance"]
    WEB --> API
    TG --> API
    API --> DROITS
    DROITS --> GRAPHE
    GRAPHE --> MCP
    MCP --> PG
    GRAPHE --> RERANK
    RERANK --> LLM
    API --> JOURNAL
    GRAPHE --> HUMAIN
    HUMAIN --> TICKET
```

## 6. Flux de données : de l'ajout d'un PDF à la réponse

1. **Ajout** : le PDF est envoyé par le compte responsable (interface ou `POST /documents`, format et taille
   vérifiés) ou placé dans `data/pdf/`.
2. **Extraction** : texte par page, tableaux en Markdown, images et figures en PNG avec leur légende ; lecture
   OCR des images riches en texte ; tableaux de dépannage découpés en lignes « cause → vérification ».
3. **Enrichissement** : chaque figure est décrite en français par le modèle de vision ; les lignes de dépannage et
   les consignes de sécurité sont traduites une fois (opus-mt-en-fr), l'original est gardé.
4. **Indexation** : métadonnées du document sur chaque ligne ; ligne de contexte « Reference | Version |
   Equipment | Section » en tête de chaque passage et tableau ; embeddings du texte, des tableaux et des
   descriptions dans PGVector ; vecteurs CLIP des images ; index plein texte.
5. **Question** : le technicien, connecté, écrit en français, avec une photo s'il le souhaite. Son profil
   (technicien moteurs, technicien pompes, responsable) vient du jeton JWT vérifié par l'API. La question est traduite en anglais avec un glossaire de maintenance.
   Chaque recherche porte le filtre du profil dans sa requête SQL, avant le classement ; sans profil, aucun résultat.
6. **Contrôles avant le modèle** : équipement à préciser (« moteur ou pompe ? », parmi les seuls documents
   visibles) ; édition à préciser si deux versions donnent des valeurs différentes ; question hors des manuels
   refusée.
7. **Agent** : le modèle choisit un outil (panne, valeur, procédure, figure) qui interroge l'index ; le code
   prend le relais si le choix manque ou est incohérent.
8. **Réponse** : réponse courte, source `[manuel, p. N]`, extrait du manuel ; contrôle des valeurs chiffrées et
   des citations ; si une valeur n'est pas dans les extraits, l'extrait du manuel est montré à la place.

### Métadonnées, profils et résultats (étape 1, tâche 4)

| Profil (démonstration) | Groupes | Documents visibles |
|---|---|---|
| Technicien moteurs | `moteurs` | 17 |
| Technicien pompes | `pompes` | 14 |
| Responsable | tous, y compris les documents sans groupe | 32 |
| Aucun profil | aucun | 0 |

- Le profil vient du compte connecté (tâche 5 ci-dessous) ; se reconnecter avec un autre compte ouvre une
  nouvelle conversation.
- Le filtre couvre la recherche vectorielle, plein texte, CLIP et dépannage, la liste des documents, le message
  « moteur ou pompe ? », l'ouverture des PDF et des images, les caches Streamlit et la mémoire des conversations.
- Une référence en plusieurs versions est citée `[MTR205 v2, p. N]`.
- **Résultats** : 41 tests d'accès passent. Avec le contexte, K6, K7 et K9 entrent dans les 50 premiers
  résultats (rangs 12, 25 et 6, au lieu de plus de 50). Six questions baissent : 2 (1 → 10), C1 (10 → 21),
  9 (8 → 11), 3, C6 et K1. K10 affiche désormais les deux versions et demande l'édition, au lieu de donner la
  valeur de la v1.

### API et authentification (étape 1, tâche 5, livrable L1.4)

- **API FastAPI** (`api/`, 127.0.0.1:8000) : connexion, questions, conversations, recherche par image, liste et
  PDF des documents, figures, ajout et indexation (responsable seulement, avec suivi de l'avancement). Modèles
  Pydantic en entrée et en sortie ; aucun chemin de fichier local dans les réponses.
- **Authentification** : trois comptes de démonstration (un par profil), mots de passe hachés (bcrypt), jeton
  JWT signé et à durée limitée (60 min par défaut), révoqué à la déconnexion. Le secret et les mots de passe
  viennent de `.env` ; sans secret, l'API ne démarre pas. Le profil vient seulement du jeton vérifié.
- **Droits** : `rag/acces.py` réutilisé. Une conversation appartient à un seul utilisateur. Document, figure ou
  conversation interdits : même 404 qu'un élément inexistant.
- **Limites** : photo 5 Mo (PNG ou JPEG vérifiés), PDF 30 Mo (vérifié), question de 1 000 caractères, une seule
  génération à la fois (503 sinon), délai maximal de 300 s (504), erreurs sans détail interne. Les journaux ne
  contiennent ni question ni photo.
- **Résultats** : 36 tests de l'API (faux modèle) et les 41 tests d'accès passent ; 3 questions posées au vrai
  modèle à travers l'API respectent les droits (pour le technicien pompes, MTR207 n'apparaît nulle part).

## 7. Choix techniques et raisons

| Choix | Raison |
|---|---|
| **PGVector** plutôt que Qdrant | Imposé par l'activité Classroom ; une seule base PostgreSQL pour les vecteurs, le texte intégral et les métadonnées, déjà connue et facile à sauvegarder (`pg_dump`). |
| **Modèle 2B** (`qwen3-vl:2b-instruct`) | PC de 8 Go de RAM sans GPU : un modèle plus grand ne tient pas en mémoire avec CLIP et la base, ou prend plusieurs minutes par réponse. Comparé à `qwen2.5:3b` et `qwen3:4b-instruct` : pas meilleur sur ce PC. |
| **FastAPI**, JWT (PyJWT, HS256), bcrypt | Modèles Pydantic et documentation `/docs` automatiques ; jeton sans état côté serveur, signé et daté ; empreintes de mots de passe lentes à attaquer. Comptes de démonstration dans `.env` : suffisant pour une machine locale. |
| Modèles open source locaux (Ollama) | Les documents ne quittent pas la machine ; pas de coût par requête. |
| LlamaIndex pour l'ingestion, LangChain pour l'agent | Demandés par l'énoncé ; chacun utilisé là où il est le plus simple. |
| `nomic-embed-text`, CLIP ViT-B-32 | Embeddings ouverts, légers, utilisables sur CPU. |
| `opus-mt-en-fr` pour la traduction du dépannage | Modèle dédié à la traduction, plus fiable que le modèle 2B ; consignes de sécurité relues à la main. |

## 8. Risques et mesures

| Risque | Mesures |
|---|---|
| **Réponse fausse** (valeur, page) | Source et extrait du manuel toujours affichés ; contrôle des valeurs chiffrées ; refus hors sujet ; « vérifiez la valeur dans l'extrait » ; scores mesurés sur des questions écrites à l'avance (24 anciennes : 16 justes, 4 partielles, 4 fausses). Aucune action sans validation humaine. |
| **Traduction fausse** | Texte original toujours affiché sous la traduction ; traduction rejetée si un nombre change ; consignes de sécurité relues à la main ; liste à relire dans `docs/traductions_a_verifier.md`. |
| **Droits des documents** | Seuls l'article *Attention* et les documents fictifs sont versionnés ; les manuels réels et la base complète ne sont pas publiés. Droits d'accès par document (`allowed_groups`), filtrés dans chaque requête SQL ; un document interdit est traité comme inexistant ; 41 tests d'accès (`tests/test_acces.py`). Connexion par jeton JWT, profil lu dans le jeton vérifié, même filtre dans l'API, 36 tests de l'API (`tests/test_api.py`). À faire : comptes dans une base, HTTPS et secret hors du poste pour un déploiement (étape 4). |
| **Données personnelles** | Aucune donnée personnelle dans les manuels ; tout reste en local. Le journal de l'API ne contient ni question ni photo (route, code, durée, identifiant du compte) ; les photos envoyées ne sont pas gardées. À faire : durée de conservation du journal. |
| **Injection de prompt** (texte caché dans un PDF ou une question) | Le texte des documents est traité comme des données, pas comme des consignes ; un seul appel d'outil par question ; pas d'outil qui agit sur le monde. À faire : filtrer les documents à l'ajout et tester des attaques connues. |

## 9. Planning

| Étape | Contenu | État |
|---|---|---|
| Activité Classroom, partie 1 | RAG agentique multimodal : extraction, PGVector, CLIP, Qwen via Ollama, Streamlit, agent LangChain | **Terminée**, avec limites connues |
| Étape 1 de la feuille de route | Corpus de 30 à 50 documents, droits d'accès, API FastAPI, tests d'accès | **Terminée** : corpus (32 documents), métadonnées, droits, API FastAPI avec authentification, tests |
| Étape 2 | Photo, sorties structurées et adaptation d'un petit reranker multilingue (le modèle de vision reste inchangé) | À venir |
| Étape 3 | Agent LangGraph et outils MCP | À venir |
| Étape 4 | Clients, sécurité, déploiement | À venir |
