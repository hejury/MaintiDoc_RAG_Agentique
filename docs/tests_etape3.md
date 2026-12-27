# MaintiDoc — Rapport de tests de l'étape 3 (LangGraph, MCP, validation humaine)

Étape 3 de la feuille de route : livrables L3.1 à L3.6. Documentation : [workflow.md](workflow.md) (graphe,
validation humaine) et [mcp.md](mcp.md) (serveur MCP).

## 1. Lancer les 3 services

Base PostgreSQL (Docker `rag-pgvector`) et Ollama démarrés ; `.env` rempli (voir `.env.example`), dont
`MAINTIDOC_APPROVAL_SECRET`, lu par l'API **et** par le serveur MCP. Trois terminaux :

```bash
uv run python -m mcp_maintenance.donnees               # une fois : données fictives de maintenance
uv run python -m mcp_maintenance                       # 1. serveur MCP : http://127.0.0.1:8765/mcp
uv run python -m api                                   # 2. API : http://127.0.0.1:8000 (/docs)
uv run streamlit run app.py --server.port 8502         # 3. interface : http://127.0.0.1:8502
```

Démonstration de bout en bout (démarre les services qui ne tournent pas, puis les arrête) :
`uv run python scripts/demo_etape3.py`.

## 2. Tests rapides

`uv run pytest -m "not modele"` : **299 tests, tous passés** (3 min 37 s), dont ceux de l'étape 3 :

| Fichier | Tests | Ce qui est vérifié |
|---|---|---|
| `tests/test_mcp.py` | 25 | serveur MCP : 3 outils, identité par l'en-tête, accès, approbation, idempotence, journal |
| `tests/test_graphe.py` | 30 | transitions, équipement, serveur arrêté, identité du jeton, limites (3 MCP, 6 modèle, 60 s), état durable, injection, code absent du manuel |
| `tests/test_validation.py` | 21 | approuver, modifier, refuser et chaque cas limite, au niveau du graphe et de l'API |
| `tests/test_interface_brouillon.py` | 3 | interface réelle (Playwright) : approuver, modifier puis approuver, refuser |

Conditions : faux modèle (LangChain `FakeListChatModel`, compté comme le vrai) ; **vrai serveur MCP** lancé dans un
processus séparé avec un schéma de test (`maintenance_test`) ; vrai état durable (`graphe_test`) ; révocations dans
`securite_test`. Ces schémas sont supprimés à la fin. Chaque test de validation compte les tickets **dans la base**
avant et après, et supprime les tickets qu'il a créés ; le schéma de démonstration n'est jamais touché (vérifié).

### Cas limites de la validation humaine

| Cas | Test | Résultat attendu et vérifié |
|---|---|---|
| Approuver | `test_approuver_cree_un_ticket_et_le_numero_reel`, `test_api_approuver_modifier_refuser`, interface | +1 ticket ; contenu en base identique au brouillon ; numéro affiché = numéro en base |
| Modifier puis approuver | `test_modifier_puis_approuver`, interface | l'ancienne empreinte est refusée ; le ticket porte le texte modifié |
| Modification invalide | `test_modification_invalide` (3 cas) | titre trop court, description trop courte, caractère de contrôle : refusés, brouillon inchangé |
| Refuser | `test_refuser`, `test_api_refuser_et_autre_utilisateur`, interface | aucun ticket ; brouillon clos ; approuver ensuite : 409 |
| Double clic | `test_approuver_…` (second appel), API | même numéro, « déjà créé », +1 ticket seulement |
| Deux onglets en même temps | `test_deux_onglets_en_meme_temps` (3 fils) | un seul ticket, les trois reçoivent le même numéro |
| Onglet avec un contenu périmé | `test_onglet_avec_un_contenu_perime` | refus et nouveau contenu renvoyé ; aucun ticket |
| Approbation expirée | `test_approbation_expiree`, `test_api_approbation_expiree` | refus du serveur MCP, 409, aucun ticket ; une nouvelle approbation crée un ticket |
| Brouillon d'un autre utilisateur | `test_brouillon_d_un_autre_utilisateur`, API | 404 pour lire, modifier, approuver, refuser |
| Droits retirés entre-temps | `test_droits_retires_entre_temps`, API | 403 par l'API ; et refus du serveur MCP même si l'API ne contrôlait pas |
| Redémarrage de l'API | `test_approbation_apres_redemarrage` | nouveau checkpointer : le brouillon est relu et approuvé |
| Serveur MCP arrêté | `test_serveur_mcp_arrete_puis_relance`, API (503) | aucun numéro affiché ; modifier et refuser bloqués ; après relance, un seul ticket |
| Réponse perdue après la création | `test_reponse_perdue_apres_la_creation` | ticket créé mais non affiché ; nouvel essai avec **la même clé** : « déjà créé », aucun doublon |
| Jeton d'approbation | `test_jeton_d_approbation_jamais_dans_l_etat`, `test_api_approuver_…` | absent des tables de l'état, des réponses de l'API et des journaux |
| Déconnexion | `test_jeton_revoque_refuse_par_mcp` | après `/auth/logout`, le serveur MCP refuse le jeton (401) |

## 3. Demandes au vrai modèle (tâche 2)

4 demandes au graphe avec `qwen3-vl:2b-instruct` sur CPU et le serveur MCP de démonstration
([resultats_workflow.json](resultats_workflow.json), détail dans [workflow.md](workflow.md#mesures-avec-le-vrai-modèle)) :
voyant de POMPE-001 avec historique et brouillon (1,6 s), question documentaire sur le MTR201 (**104 s, au-delà de
60 s**, affiché), alarme P11 sur POMPE-002, accès interdit (0,1 s). Depuis la tâche 3, P11 sur POMPE-002 reçoit
« Le code P11 n'existe pas dans le manuel PMP304 » et la liste de ses codes [PMP304, p. 2].

## 4. Démonstration de bout en bout (L3.6)

`scripts/demo_etape3.py` avec les vrais services (API, serveur MCP sur le schéma de démonstration, interface,
agent réel), dans la vraie interface ; résumé : [resultats_demo_etape3.json](resultats_demo_etape3.json).

| Étape | Résultat |
|---|---|
| 1. Voyant orange clignotant de POMPE-001, historique, brouillon | réponse sourcée [PMP301, p. 2], historique et ticket ouvert lus par MCP, brouillon avec ses trois boutons (6,2 s) |
| 2. Modification du titre, puis approbation | ticket **TCK-1014** créé par le serveur MCP, titre modifié |
| 3. Ticket dans l'historique | TCK-1014 visible dans les tickets ouverts de POMPE-001 (nouvelle demande) |
| 4. Refus d'un autre brouillon (voyant rouge fixe de POMPE-003) | « Brouillon refusé », aucun ticket |
| 5. Accès interdit | le technicien moteurs ne trouve pas POMPE-001 ; le brouillon du technicien pompes lui répond 404 |
| Fin | le ticket créé par la démonstration est supprimé (lui seul) ; la base revient à 12 tickets |

Une première exécution avait créé TCK-1013 (supprimé de même) ; elle a été relancée pour enregistrer le contrôle
d'accès sur un vrai brouillon au lieu d'un identifiant inexistant.

Captures (secrets de session, aucun mot de passe visible) :

![Brouillon et ses trois actions](captures/18_brouillon_boutons.png)

![Ticket créé](captures/19_ticket_cree.png)

![Brouillon refusé](captures/20_refus.png)

## 5. Bilan de l'étape 3 et limites

Livrables **L3.1 à L3.6 terminés**. Limites connues :

- **Données de maintenance fictives** (12 équipements, 42 interventions, 12 tickets) dans un schéma PostgreSQL ;
  aucun lien avec une vraie GMAO.
- **Secret d'approbation partagé** avec le serveur MCP (HS256) : le serveur pourrait en théorie créer des jetons
  d'approbation ; aucun de ses outils ne le fait. Une signature asymétrique (clé privée dans l'API) l'empêcherait.
- **Même jeton de connexion** pour l'API et le serveur MCP (pas de destinataire distinct).
- **Un seul processus d'API** : le verrou contre le double clic est en mémoire ; avec plusieurs processus, la
  contrainte unique de la base empêcherait encore un doublon pour une même clé, mais deux clés pourraient naître
  d'approbations simultanées du même brouillon.
- **Réponse perdue** : le résultat n'est connu qu'au nouvel essai de l'utilisateur (pas de vérification automatique
  en arrière-plan) ; en attendant, modifier et refuser sont bloqués.
- **Révocations** : une requête en base à chaque vérification de jeton ; base injoignable : tous les jetons refusés.
- **Demande lue par des expressions régulières** (ticket, historique, équipement) : une autre formulation peut ne
  pas être reconnue.
- **Durée** : une réponse rédigée par le modèle 2B dépasse souvent 60 s sur ce PC (104 s mesurées) ; la limite est
  affichée, pas appliquée par une coupure.
- Les questions sur un voyant ou un code n'appellent pas le modèle (tableau lu par le code) : la démonstration est
  rapide pour cette raison.
