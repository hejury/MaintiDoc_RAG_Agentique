# MaintiDoc — Serveur MCP de démonstration (livrable L3.2)

Étape 3, tâche 1. Le serveur `mcp_maintenance/` expose des **données de maintenance fictives** (équipements,
interventions, tickets) par le protocole MCP. Il est appelé par le client MCP du graphe LangGraph
(`rag/client_mcp.py`, L3.3) pour l'historique et les tickets ouverts, et pour créer un ticket seulement après la
validation humaine dans l'interface (L3.5) : voir [workflow.md](workflow.md).

## 1. Rôle

- **Processus séparé** de l'API : `uv run python -m mcp_maintenance`, SDK MCP Python officiel (`mcp` 1.30,
  version `< 2` imposée dans `pyproject.toml`), transport **streamable HTTP**, sur `http://127.0.0.1:<port>/mcp`
  seulement (port `MAINTIDOC_MCP_PORT`, 8765 par défaut). Protection contre le DNS rebinding du SDK active (hôte et
  origine limités à 127.0.0.1 et localhost).
- **Trois outils, pas un de plus** : lire l'historique d'un équipement, lire ses tickets ouverts, créer un ticket
  approuvé.
- **Lecture libre, écriture approuvée** : la lecture suit les droits du profil ; la création exige un jeton
  d'approbation que seule l'API peut produire, après la validation humaine.

## 2. Données fictives (schéma PostgreSQL « maintenance »)

Créées par `uv run python -m mcp_maintenance.donnees` dans la base du projet (port 5434), dans un **schéma séparé**
qui ne touche ni aux tables des manuels ni à `data/ragdb_dump.sql`. Le script recrée le schéma à chaque lancement
(graine et date de référence fixes : mêmes lignes à chaque fois ; les tickets créés entre-temps sont effacés). Le
schéma porte le commentaire « Données fictives de démonstration ».

| Table | Lignes | Contenu |
|---|---:|---|
| `equipements` | 12 | `MOTEUR-001` à `006` (MTR201, MTR203, MTR205 v2, MTR207, MTR210, MTR201) et `POMPE-001` à `006` (PMP301, PMP304, PMP306, PMP308, PMP310, PMP310) ; deux modèles ont deux équipements, pour que le modèle seul puisse être ambigu : modèle, `document_id` du manuel fictif, famille, **groupe** d'accès (`moteurs` ou `pompes`, repris de `data/corpus/documents.json`), site, numéro de série, mise en service (2021 à 2023) |
| `interventions` | 42 | 3 ou 4 par équipement, entre la mise en service et le 1er décembre 2026 : préventive (tâche du plan d'entretien du manuel), corrective (symptôme, cause et action du tableau de dépannage), alarme (code du manuel de ce modèle) ; intervenant : un code d'équipe (« Équipe M1 »), jamais un nom |
| `tickets` | 12 | 8 ouverts ou en cours, 4 clos ; auteur : un compte de démonstration (`tech.moteurs`, `tech.pompes`, `responsable`) ; `approval_id` **UNIQUE** (vide pour les tickets d'origine) |

Identifiants des tickets : `TCK-1001`, `TCK-1002`… (séquence du schéma).

## 3. Outils

| Outil | Paramètres | Résultat |
|---|---|---|
| `get_equipment_history` | `equipment_id` | `equipement` (fiche), `interventions` (de la plus récente à la plus ancienne), `donnees: "fictives"` |
| `get_open_tickets` | `equipment_id` | `tickets` ouverts ou en cours (`ticket_id`, `titre`, `statut`, `auteur`, `cree_le`) |
| `create_ticket` | `equipment_id`, `title`, `description`, `approval_token` | `ticket_id`, `statut`, `cree_le`, `deja_cree` (vrai si ce jeton avait déjà créé le ticket) |

Aucun paramètre ne porte l'identité : un argument de plus (« profil », « user ») ne change rien.

Contrôles des entrées : `equipment_id` au format `MOTEUR-123` ou `POMPE-123` ; titre de 5 à 120 caractères,
description de 10 à 2 000 (retours à la ligne permis), sans caractère de contrôle ; jeton de 2 048 caractères au
plus. Le titre et la description ne sont jamais modifiés (pas même les espaces) : ils sont liés à l'approbation.

## 4. Sécurité

**Identité.** Elle vient de l'en-tête `Authorization: Bearer <jeton>`, le jeton de connexion de l'API
(`POST /auth/login`). Le SDK le vérifie à **chaque requête HTTP** (`VerificateurJWT`, qui réutilise
`api/securite.py` : signature HS256, expiration, émetteur, compte existant, profil du compte) ; chaque outil le
vérifie encore avant d'agir. Sans jeton, ou avec un jeton faux, expiré ou **révoqué** : **401**, aucun outil
n'est appelé.

**Déconnexion.** `POST /auth/logout` enregistre la révocation du jeton (son identifiant unique `jti` et son
expiration, jamais le jeton) dans PostgreSQL, schéma `securite` (`api/revocations.py`,
`MAINTIDOC_REVOCATIONS_SCHEMA`). Le serveur MCP vérifie les jetons avec le même code (`api/securite.py`) : un jeton
révoqué y est refusé aussitôt, et le reste après un redémarrage. Base injoignable : jeton refusé.

**Accès.** Le groupe de l'équipement est une condition de la requête SQL (`groupe = ANY(:groupes)`), comme pour les
manuels : un technicien moteurs ne lit jamais une pompe. Un équipement interdit reçoit exactement le même message
qu'un équipement inexistant : « Équipement introuvable. ».

**Approbation.** `approval_token` est un JWT HS256 signé avec `MAINTIDOC_APPROVAL_SECRET`, **distinct** du secret
des jetons de connexion (le serveur refuse de démarrer s'ils sont égaux). Il contient l'utilisateur (`sub`),
l'équipement, l'empreinte SHA-256 du titre et de la description **exacts**, un identifiant unique (`jti`), une
durée courte (`MAINTIDOC_APPROVAL_SECONDS`, 300 s par défaut, 30 à 900), un émetteur (`maintidoc-api`) et un
destinataire (`maintidoc-mcp:create_ticket`). Le serveur MCP le vérifie : un caractère changé dans le titre, la
description, l'équipement ou le jeton, un autre utilisateur, un jeton expiré ou signé avec un autre secret →
« Approbation refusée », sans dire quel point a échoué.
- La fonction qui le crée, `creer_jeton_approbation`, est dans `api/approbation.py`, **côté API seulement** ;
  `mcp_maintenance/approbation.py` ne fait que vérifier (un test contrôle qu'il n'importe pas la fonction de
  création). Aucun outil MCP ne crée, ne renvoie ni ne décode ce jeton ; le modèle ne le recevra pas (il sera
  transmis par le code de l'API : `POST /brouillons/{id}/approuver`, voir [workflow.md](workflow.md)).
- Le jeton n'est pas chiffré : son contenu (identifiant, équipement, empreintes) est lisible par qui le détient,
  mais il ne contient ni le titre ni la description, et il ne peut pas être produit sans le secret.

**Idempotence.** L'identifiant unique de l'approbation est enregistré dans `tickets.approval_id`, colonne
**UNIQUE** ; l'insertion est `INSERT … ON CONFLICT (approval_id) DO NOTHING`. Le même jeton envoyé deux fois, ou dix
fois en même temps, crée un seul ticket et renvoie toujours le même `ticket_id`. Le graphe garde la même clé
(`jti`) pour un même contenu approuvé et l'enregistre avant l'appel : après un serveur arrêté ou une réponse perdue,
le nouvel essai reçoit le ticket déjà créé (`deja_cree: true`) au lieu d'un doublon.

**Robustesse.** Requêtes SQL paramétrées (seul le nom du schéma, validé au démarrage, est dans le texte) ; délai
maximal de 5 s par requête SQL (`SET LOCAL statement_timeout`) et de 10 s par appel d'outil ; une erreur imprévue
(base arrêtée…) donne « Erreur interne : réessayez plus tard. », sans détail. Le journal ne contient que l'outil,
le compte, l'équipement, l'issue et la durée, jamais un jeton, un titre ni une description :

```
INFO mcp_maintenance : outil=create_ticket utilisateur=tech.moteurs equipement=MOTEUR-001 issue=créé duree_ms=15
INFO mcp_maintenance : outil=create_ticket utilisateur=tech.moteurs equipement=MOTEUR-001 issue=déjà créé duree_ms=16
INFO mcp_maintenance : outil=get_equipment_history utilisateur=tech.moteurs equipement=POMPE-001 issue=introuvable duree_ms=0
```

## 5. Commandes

```bash
uv run python -m mcp_maintenance.donnees          # (re)crée les données fictives
uv run python -m api                              # API : délivre le jeton de connexion
uv run python -m mcp_maintenance                  # serveur MCP : http://127.0.0.1:8765/mcp
uv run pytest tests/test_mcp.py                   # 25 tests, environ 30 s, vrai client MCP
```

Réglages (`.env`, voir `.env.example`) : `MAINTIDOC_MCP_PORT`, `MAINTIDOC_APPROVAL_SECRET` (obligatoire),
`MAINTIDOC_APPROVAL_SECONDS`, `MAINTIDOC_MCP_SCHEMA` (facultatif). Le serveur lit aussi `MAINTIDOC_JWT_SECRET` et
les comptes `MAINTIDOC_MDP_*`, comme l'API.

**Tests** (`tests/test_mcp.py`) : le serveur est lancé dans un processus séparé, sur un port libre, avec des secrets
générés pour la session et un schéma de test (`maintenance_test`) recréé puis supprimé ; le test final vérifie que
le nombre de tickets du schéma de démonstration n'a pas changé. Ils couvrent : la liste des 3 outils et de leurs
paramètres, l'historique, les tickets ouverts, l'accès interdit identique à l'inexistant, l'absence de jeton, un
jeton faux ou expiré, un paramètre d'identité ajouté, le format de l'identifiant (dont des injections SQL), le
contenu modifié d'un caractère, un jeton d'approbation expiré, d'un autre utilisateur ou signé avec le secret JWT,
le double envoi, 10 créations simultanées (un seul ticket), 10 lectures simultanées, le journal sans jeton ni
description, et les réglages (secret distinct obligatoire).

## 6. Exemple avec MCP Inspector

Exemple écrit, **pas exécuté sur ce PC** (l'inspecteur demande Node.js et un navigateur) ; les mêmes appels sont
faits par le vrai client MCP de `tests/test_mcp.py`. Les intitulés de l'interface peuvent varier selon la version
de l'inspecteur.

1. Démarrer l'API et le serveur MCP (section 5), puis obtenir un jeton de connexion :

   ```bash
   curl -s -X POST http://127.0.0.1:8000/auth/login -H "Content-Type: application/json" \
        -d '{"identifiant": "tech.pompes", "mot_de_passe": "<mot de passe du compte>"}'
   ```

2. Lancer l'inspecteur : `npx @modelcontextprotocol/inspector` (Node.js), puis dans la page qui s'ouvre :
   - Transport Type : **Streamable HTTP** ; URL : `http://127.0.0.1:8765/mcp` ;
   - Authentication → Header Name `Authorization`, Bearer Token : le `access_token` reçu ;
   - **Connect**, onglet **Tools** → **List Tools** : les 3 outils.
3. `get_equipment_history` avec `equipment_id = POMPE-005` : la fiche (PMP310, Station 3) et 4 interventions.
   Avec `MOTEUR-001`, le même compte reçoit « Équipement introuvable. ».
4. `create_ticket` sans jeton d'approbation valide : « Approbation refusée… ». Un jeton valide ne peut venir que de
   l'API (`api/approbation.py`) ; pour un essai à la main :

   ```bash
   uv run python -c "import os; from api.approbation import creer_jeton_approbation as c; import rag.config; \
     print(c(os.environ['MAINTIDOC_APPROVAL_SECRET'], 'tech.pompes', 'POMPE-005', 'Titre exact', 'Description exacte.'))"
   ```

   Le ticket créé reste dans le schéma de démonstration : `uv run python -m mcp_maintenance.donnees` le remet à zéro.

## 7. Limites

- **Données fictives** seulement ; pas de lien avec une vraie GMAO.
- **Révocations** : vérifiées dans PostgreSQL à chaque appel (une requête de plus) ; si la base est injoignable,
  tous les jetons sont refusés.
- **Même jeton de connexion** pour l'API et le serveur MCP (pas de destinataire distinct) : un jeton volé donne
  aussi l'accès en lecture au serveur MCP ; la création reste protégée par l'approbation.
- **Approbation** : signée avec un secret **partagé avec le serveur MCP** (HS256) ; le serveur MCP détient donc le secret qui permettrait
  d'en créer. Aucun de ses outils ne le fait ; une signature asymétrique (clé privée dans l'API seulement) le
  rendrait impossible.
- **Ordre des contrôles** de `create_ticket` : un jeton d'approbation invalide est refusé avant la vérification
  de l'équipement ; dans les deux cas, rien n'indique si un équipement interdit existe.
- **Délai** : au bout de 10 s, la réponse est « Délai dépassé », mais une requête déjà lancée se termine dans la base
  (5 s au plus).
