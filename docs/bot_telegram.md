# Bot Telegram (étape 4, livrables L4.1 et L4.2)

Le bot permet d'utiliser MaintiDoc depuis un téléphone : questions sur les manuels, photo d'un panneau, historique
et tickets ouverts d'un équipement, brouillon de ticket à approuver, modifier ou refuser. Il donne le même contenu
que l'interface Streamlit, avec les mêmes droits.

> ⚠ **Les messages et les photos passent par les serveurs de Telegram.** Une discussion avec un bot n'est pas
> chiffrée de bout en bout. N'envoyez au bot **aucun document confidentiel**.

## 1. Architecture

```mermaid
flowchart LR
    T["Téléphone<br/>(Telegram)"] <-->|serveurs de Telegram| B["Bot<br/>bot_telegram/<br/>long polling"]
    B -->|"HTTP : secret du bot<br/>+ identifiant Telegram"| A["API FastAPI<br/>api/"]
    S["Streamlit<br/>app.py"] -->|"HTTP : jeton JWT"| A
    A --> G["Graphe LangGraph<br/>rag/graphe.py"]
    G -->|"jeton de l'utilisateur"| M["Serveur MCP<br/>mcp_maintenance/"]
    A --> P[("PostgreSQL<br/>PGVector, liaisons,<br/>révocations, tickets")]
```

- **Processus séparé** (`uv run python -m bot_telegram`), écrit avec **python-telegram-bot 22.8**, en **long
  polling** : le bot va chercher les messages chez Telegram ; aucune adresse publique, aucun port ouvert.
- Il n'appelle **que l'API** (`bot_telegram/client_api.py`) : aucun accès direct à la base, aux modèles ni au serveur
  MCP. Il ne garde aucun jeton d'utilisateur.
- Fichiers : `bot.py` (commandes, boutons, filtres), `client_api.py`, `formatage.py` (mise en forme Telegram),
  `etat.py` (état local), `reglages.py`, `__main__.py`. Côté API : `api/liaisons.py` et les routes `/telegram/…`,
  `/bot/…`, `/auth/moi` (`api/main.py`).

## 2. Lancer

Dans `.env` (jamais versionné) :

```bash
MAINTIDOC_TELEGRAM_TOKEN=          # jeton donné par BotFather : chiffres, « : », puis 35 caractères
MAINTIDOC_BOT_SECRET=              # secret partagé par l'API et le bot, 32 caractères au moins, différent des autres
                                   # uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
MAINTIDOC_TELEGRAM_BOT=maintidoc_hajar26_bot   # facultatif : nom affiché dans Streamlit
```

Quatre terminaux (la base PGVector et Ollama tournent déjà) :

```bash
uv run python -m mcp_maintenance                      # serveur MCP : http://127.0.0.1:8765/mcp
uv run python -m api                                  # API : http://127.0.0.1:8000
uv run streamlit run app.py --server.port 8502        # interface : http://127.0.0.1:8502
uv run python -m bot_telegram                         # bot (long polling)
```

Vérifier que le bot se connecte, sans afficher le jeton : `uv run python -m bot_telegram --verifier` (appel `getMe` ;
affiche le nom du bot, attendu : `maintidoc_hajar26_bot`).

## 3. Commandes

| Commande | Effet |
|---|---|
| `/start` | Présentation, compte relié (ou comment le relier), avertissement de confidentialité ; nouvelle conversation |
| `/ask question` | Question sur les manuels ; **un message simple vaut `/ask`** |
| `/analyze` | Rappelle d'envoyer une photo ; **une photo avec légende vaut `/analyze`** (la légende est la question) |
| `/history POMPE-001` | Historique des interventions (serveur MCP, via l'API) |
| `/tickets POMPE-001` | Tickets ouverts de l'équipement ; `/tickets` seul : le dernier brouillon en attente, avec ses boutons |
| `/create_ticket POMPE-001 voyant orange clignotant` | Demande de brouillon : manuel, historique, tickets ouverts, puis brouillon exact |
| `/approve` | Approuve **le brouillon affiché**, avec l'empreinte de ce qui est affiché |
| `/cancel` | Annule la modification en cours ; sinon refuse le brouillon affiché (aucun ticket) |
| `/link CODE` | Relie ce compte Telegram au compte MaintiDoc qui a affiché le code |
| `/logout` | Délie ce compte Telegram : il ne reçoit plus aucune donnée |
| `/help` | Liste des commandes |

`/history`, `/tickets` et `/create_ticket` envoient une demande en français au même graphe que Streamlit
(« Consulte l'historique de POMPE-001. », « Consulte les tickets ouverts de POMPE-001. », « … Prépare un ticket. ») :
l'équipement, les droits et les appels MCP sont décidés par le code de l'API, comme pour une question écrite.

## 4. Identité

1. Dans Streamlit, après connexion : **Paramètres → « Relier Telegram »**. L'API (`POST /telegram/code`, jeton JWT de
   l'interface) crée un **code de 8 caractères, à usage unique, valable 5 minutes** (`MAINTIDOC_TELEGRAM_CODE_SECONDS`,
   60 à 900). Seule son empreinte SHA-256 est en base ; un nouveau code annule le précédent.
2. Sur le téléphone : `/link CODE`. Le bot appelle `POST /bot/lier` ; le code est consommé par une seule requête
   `UPDATE … RETURNING` (deux essais simultanés : un seul réussit), et le message qui contient le code est supprimé
   de la discussion. Code faux, expiré ou déjà utilisé : la même réponse ; 5 codes faux en 10 minutes pour un compte
   Telegram : refus temporaire (429).
3. **Aucun mot de passe ne passe par Telegram.** L'association (identifiant Telegram → identifiant MaintiDoc) est
   dans PostgreSQL (`securite.liaisons_telegram`) ; aucun nom, numéro ni message n'est gardé. Un compte MaintiDoc a un
   seul compte Telegram relié (en relier un autre remplace le premier).
4. **Révocable** depuis Streamlit (« Délier Telegram », `DELETE /telegram/liaison`) et depuis le bot (`/logout`) ;
   effet à la requête suivante.

Chaque requête du bot porte le **secret du bot** (`X-MaintiDoc-Bot`, comparé en temps constant) et l'**identifiant
Telegram** de l'auteur du message (`X-Telegram-Id`). L'API cherche **à chaque demande** le compte relié et applique
ses droits (filtre des documents, équipements visibles, auteur des brouillons). Compte non relié : 401 et aucune
donnée. Pour le serveur MCP, l'API crée un jeton interne de courte durée au nom de ce compte ; il n'est jamais
renvoyé au bot et il est **révoqué à la fin de la requête**. Les routes de liaison (`/telegram/…`), `/auth/logout`
et l'ajout de documents restent réservés au jeton JWT de l'interface web.

**Discussions privées seulement** : dans un groupe ou un canal, le bot répond « MaintiDoc ne répond qu'en discussion
privée » et quitte la discussion ; un bouton cliqué dans un groupe est refusé.

## 5. Réponses

- **Même contenu que Streamlit** : l'API renvoie le bloc mis en forme par `rag/affichage.py` (`affichage_html`) ;
  `bot_telegram/formatage.py` le convertit en HTML Telegram (gras, italique, citation) sans rien rédiger : réponse
  courte, **source `[manuel, p. N]`**, **extrait** du manuel, historique et tickets ouverts, ce que je vois / ce qui
  manque pour une photo, **question de clarification** si nécessaire (la réponse suivante reprend la même
  conversation). Le volet « Détails » (ligne technique) n'est pas envoyé.
- **Figure** : la figure principale est envoyée en image si la question en demande une (figure, schéma, image…),
  avec sa légende et sa source ; l'image vient de l'API (`GET /figures/{id}`, droits vérifiés).
- **Texte échappé** (aucune balise de l'utilisateur ou du manuel n'est interprétée), **longs messages découpés**
  (moins de 3 800 caractères, sans couper une balise), **indicateur d'attente** (« ⏳ Je cherche dans les
  manuels… » et « en train d'écrire… », retirés à la réponse), **une seule demande à la fois par utilisateur**
  (« Une demande est déjà en cours »).

## 6. Tickets

Le brouillon est affiché à part avec son **contenu exact** (équipement, titre, description, échappés et non
reformatés) et trois boutons : **Approuver**, **Modifier**, **Refuser**. Rien n'est créé sans approbation ; le numéro
affiché est celui renvoyé par le serveur MCP, après sa réponse.

- Chaque bouton porte l'identifiant du brouillon et le début (96 bits) de l'**empreinte du contenu affiché**. Avant
  d'agir, le bot relit le brouillon dans l'API : contenu changé depuis ce message (modifié dans Streamlit, par
  exemple) → aucune action, le contenu actuel est affiché de nouveau avec de nouveaux boutons. L'API vérifie ensuite
  l'empreinte complète, **la même que dans Streamlit** (`POST /brouillons/{id}/approuver`).
- `/approve` n'agit que sur le **dernier brouillon affiché** et avec l'empreinte affichée ; chaque nouvel affichage
  retire les boutons du précédent.
- **Modifier** : le bot demande le nouveau contenu en un message (1re ligne : titre ; lignes suivantes :
  description), l'API l'enregistre et annule toute approbation précédente ; le nouveau contenu doit être approuvé.
- **Double clic** : le second clic arrive pendant le premier (« Action déjà en cours ») ou après (« Ce brouillon a déjà
  donné un ticket ») ; **ancien message** : refusé par l'empreinte ; **bouton d'un autre utilisateur** : l'API répond
  404 pour un brouillon qui n'est pas le sien, aucune action. Dans tous les cas, aucun doublon (contrôlé en base par
  les tests). Les garanties de l'étape 3 (clé d'approbation enregistrée avant l'appel, réutilisée au nouvel essai)
  s'appliquent telles quelles.

## 7. Sécurité

| Mesure | Valeur |
|---|---|
| Taille d'une question | 1 000 caractères (comme l'API) |
| Taille d'une photo | 5 Mo, JPEG ou PNG (photo, ou image envoyée en fichier) ; tout autre fichier est refusé |
| Fréquence | 8 messages par minute et par utilisateur |
| Message ancien | Plus de 10 minutes (bot arrêté entre-temps) : non traité, l'utilisateur est prévenu |
| Messages déjà traités | Identifiant de chaque mise à jour Telegram noté **avant** son traitement dans `.cache/bot_telegram/etat.json` : après un redémarrage, une mise à jour renvoyée par Telegram est ignorée (aucune action rejouée) |
| Jeton du bot | Masqué dans toutes les lignes de journal (le bot, python-telegram-bot, httpx), y compris le texte des exceptions ; les lignes INFO de httpx, qui contiennent l'URL, sont coupées ; une erreur imprévue n'envoie à l'utilisateur qu'un message générique |
| Photos | Gardées en mémoire le temps de la requête : le bot n'écrit aucun fichier ; l'API supprime sa copie temporaire après l'analyse (vérifié par les tests) |
| État local | Conversation en cours, dernier brouillon affiché (identifiant et empreinte), modification en attente : ni message, ni photo, ni jeton |

## 8. Tests

`tests/test_bot_telegram.py` : **18 tests, tous passés** (environ 2 min). Le faux Telegram remplace seulement la
couche HTTP de python-telegram-bot ; les messages passent par les vrais gestionnaires du bot, la **vraie API**
(uvicorn), le **vrai serveur MCP** (schéma `maintenance_test`) et le vrai état durable du graphe ; faux modèle de
rédaction. Chaque test qui touche aux tickets compte les tickets en base.

| Test | Vérifie |
|---|---|
| `test_compte_non_relie_ne_recoit_aucune_donnee` | /start, /ask, message simple, /history, /tickets, /create_ticket, /approve sans compte relié : aucune source, aucun ticket |
| `test_link_code_usage_unique_expire_et_logout` | /link (message du code supprimé), code réutilisé, code expiré, /logout, déliaison depuis l'API web |
| `test_api_liaison_securite` | Routes web refusées au bot, mauvais secret, identifiant invalide, 429 après 5 codes faux, jeton interne révoqué |
| `test_ask_message_simple_figure_et_clarification` | Source `[PMP301, p. N]`, extrait, indicateur d'attente retiré, figure envoyée, clarification |
| `test_acces_interdit` | Technicien moteurs sur POMPE-001 : « Je ne trouve pas l'équipement », aucun brouillon, aucun ticket |
| `test_history_et_tickets` | Historique et tickets ouverts par MCP, commandes sans équipement |
| `test_photo_floue_et_photo_supprimee` | Photo floue : la réponse le dit ; photo sans légende ; copie temporaire de l'API supprimée |
| `test_approuver_double_clic_et_ancien_message` | Deux clics simultanés : **1 ticket exactement**, numéro du serveur, ancien bouton sans effet |
| `test_modifier_puis_approuver` | Modification (contenu exact échappé), ancien bouton refusé, /approve : ticket avec le titre et la description modifiés |
| `test_refuser_bouton_et_cancel` | Refus par bouton et par /cancel, annulation d'une modification : aucun ticket |
| `test_bouton_d_un_autre_utilisateur` | Boutons cliqués par un autre compte ou un compte non relié : aucune action, brouillon intact |
| `test_groupe_refuse` | Message et bouton dans un groupe : refus, le bot quitte le groupe |
| `test_api_arretee` | « Le service MaintiDoc ne répond pas » |
| `test_limites_doublons_et_redemarrage` | Question trop longue, message ancien, fréquence, mise à jour en double, redémarrage du bot |
| `test_une_demande_a_la_fois` | Deux questions simultanées : une seule traitée |
| `test_jeton_du_bot_absent_des_journaux` | Jeton et secret absents des journaux (y compris dans une exception) et des messages |
| `test_mise_en_forme_echappee_et_decoupee` | Script, « Détails » et brouillon retirés, texte échappé, découpage avec balises équilibrées |
| `test_relier_depuis_streamlit` | Playwright : code affiché dans Paramètres, /link, « Compte Telegram relié », « Délier Telegram » |

## 9. Essai manuel depuis un téléphone

Les quatre services lancés (section 2), le compte `tech.pompes` :

1. Dans Streamlit, se connecter avec `tech.pompes`, ouvrir **Paramètres → « Relier Telegram »** et noter la commande
   `/link CODE` affichée.
2. Dans Telegram, ouvrir `@maintidoc_hajar26_bot`, envoyer `/start` (réponse : compte non relié), puis `/link CODE`
   dans les 5 minutes. Attendu : « Compte relié : tech.pompes (Technicien pompes) » et le message du code supprimé.
   Renvoyer le même code : « Code invalide, expiré ou déjà utilisé ».
3. Envoyer en message simple : « Quelle est la pression maximale de la pompe PMP301 ? ». Attendu : réponse courte,
   « Source : [PMP301, p. N] », extrait du manuel. Puis envoyer une photo d'un panneau (par exemple
   `tests/photos/simulee_04_pmp301_recadrage.jpg` ouverte sur l'ordinateur et photographiée) avec la légende « Que
   signifie ce voyant sur POMPE-001 ? ».
4. Envoyer `/create_ticket POMPE-001 voyant orange clignotant`. Attendu : historique et tickets ouverts, puis le
   brouillon exact avec **Approuver / Modifier / Refuser**. Appuyer sur **Modifier**, envoyer un nouveau titre sur la
   1re ligne et une description sur les lignes suivantes ; vérifier le nouveau contenu, puis **Approuver** deux fois
   de suite rapidement. Attendu : un seul « Ticket créé » avec le numéro TCK-…, puis « déjà donné un ticket ».
   `/tickets POMPE-001` montre ce ticket.
5. Envoyer `/create_ticket POMPE-003 voyant rouge fixe`, puis `/cancel`. Attendu : « Brouillon refusé », aucun
   ticket. Ajouter le bot à un groupe : il répond « discussion privée » et quitte le groupe.
6. Dans Streamlit, Paramètres → **« Délier Telegram »** ; dans Telegram, poser une question. Attendu : « Votre compte
   Telegram n'est pas relié ». (Pour nettoyer : supprimer dans la base le ticket créé à l'étape 4.)

### Essai réel (27 décembre 2026)

Essai fait depuis un téléphone avec le compte `tech.pompes` : liaison, accès interdit, question, brouillon et ticket
ont fonctionné comme attendu. Le ticket créé pendant l'essai (TCK-1015) a ensuite été retiré de la base de
démonstration ; les 12 autres tickets sont inchangés. Deux défauts ont été relevés puis corrigés :

| Question | Avant | Après |
|---|---|---|
| « Quelle est la pression maximale de la pompe PMP301 ? » | 10 bar, juste, 166,8 s dans Telegram (premier appel) | 0,3 s, aucun modèle |
| « Quelle est la température maximale du fluide de la pompe PMP301 ? » | 90 °C, juste, 89,1 s, extrait sans 90 °C | 0,1 s, aucun modèle |

Temps de chaque étape mesurés avec `scripts/mesure_etapes.py` (l'essai dans Telegram ajoute l'attente et le
réseau) : 86,7 s à froid pour la première question, dont 32,9 s de chargement du reranker, 9,5 s de chargement du
modèle et trois appels au modèle (traduction 14,6 s, choix de l'outil 10,8 s, rédaction 21,8 s, dont 17,2 s à lire
1 501 tokens de contexte) ; 49,3 s pour la seconde, modèles déjà chargés, dont 24,7 s de rédaction. Cause : les appels
au modèle de 2 B sur CPU (lecture du contexte à environ 70 tokens/s) et, au premier appel, le chargement des modèles.

Corrections (mêmes réponses dans Streamlit et Telegram, le bot affichant le bloc HTML de l'API) :

- **Valeur lue dans le tableau** (`rag/valeurs.py`) : si la question nomme un modèle précis et qu'une seule ligne
  d'un tableau de son manuel correspond au paramètre (glossaire français-anglais, racines anglaises de PostgreSQL)
  avec une seule valeur, cette ligne est la réponse, écrite par le code. Plusieurs lignes (« débit » : nominal ou
  minimal) ou plusieurs conditions (« 230 V triangle / 400 V étoile »), mot inconnu ou paramètre absent : chemin
  habituel. Les tableaux sont lus avec la condition d'accès du profil dans la requête SQL.
- **Extrait** : celui qui contient chaque valeur de la réponse ; pour un tableau, titre, en-têtes et ligne utile.
  Si aucun extrait consulté ne contient la valeur, l'affichage indique qu'elle n'est pas vérifiée. Le titre de
  tableau collé à la fin d'une réponse (« 10 bar. Table 2-1 Technical Data ») est retiré.
- **Modèles préchargés** au démarrage de l'API, gardés 30 min en mémoire, vecteurs de requête réutilisés.

**Photo d'un appareil réel** (photo personnelle, non publiée) : un climatiseur mural, absent des manuels. Le
composant a été bien reconnu et l'équipement signalé comme non identifié, mais le modèle de vision a annoncé un
voyant bleu allumé alors qu'aucun voyant allumé n'était visible (seulement des autocollants bleus et un spot au
plafond). Correction : quand l'équipement n'est pas identifié, les voyants vus par le modèle sont présentés « à
vérifier (non confirmés) » et aucune conclusion n'en est tirée ; seule une couleur écrite par l'utilisateur est
utilisée (`test_equipement_non_identifie_voyants_a_verifier`).

Banc de 42 questions (`scripts/banc_temps.py`, mêmes questions qu'aux étapes précédentes, un seul passage) :

| | Avant | Après |
|---|---|---|
| Verdicts (juste / partiel / faux) | 27 / 10 / 5 | 28 / 9 / 5 |
| Durée totale | 2 025 s | 1 563 s (+ 37 s de préchargement au démarrage) |
| Médiane | 45,3 s | 28,8 s |
| Réponses au-delà de 60 s | 15 / 42 (36 %) | 9 / 42 (21 %) |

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

## 10. Limites

- **Messages chez Telegram** : questions, réponses, photos et brouillons passent par ses serveurs et y restent
  (discussion non chiffrée de bout en bout) ; ne pas envoyer de document confidentiel.
- **Secret du bot** : qui le connaît peut parler à l'API au nom de n'importe quel compte Telegram relié ; il doit
  rester dans `.env`, sur la machine du bot.
- **Un seul processus de bot** : le verrou « une demande à la fois », la limite de fréquence et l'état local sont
  propres à ce processus (fichier `.cache/bot_telegram/etat.json`).
- **Conversations de l'API en mémoire** : après un redémarrage de l'API, le bot recommence une conversation (une
  clarification en cours est perdue) ; les brouillons, eux, sont dans l'état durable du graphe.
- **Figures** : seule la figure principale est envoyée ; les autres figures proches restent dans Streamlit.
- **Réponses lentes** : une réponse rédigée par le modèle dépasse encore une minute 9 fois sur 42 (jusqu'à 113 s) ;
  l'indicateur d'attente reste affiché, sans délai propre au bot (330 s, comme Streamlit). Seules les valeurs lues
  directement dans un tableau (3 questions sur 42 du banc) échappent au modèle. Un contexte plus court ou une
  sortie plus courte n'ont pas été essayés.
- **Photos** : sans référence lisible (ou référence hors des manuels du compte), réponse en 6 à 9 s (arrêt après la
  lecture du texte) ; avec une référence lisible, le modèle de vision prend encore 110 à 160 s sur ce PC (essai réel
  sans référence : 184,5 s avant la correction). 60 s ne sont pas atteignables sur CPU pour une photo lue par le
  modèle de vision.
- **Données de maintenance fictives** (étape 3) : historique et tickets sont des données de démonstration.
