# MaintiDoc — Jeu de données du reranker (livrable L2.3)

Jeu de questions en français avec, pour chacune, un passage pertinent et un passage négatif difficile, tirés des
manuels **fictifs** de la base. Il servira à entraîner puis à évaluer un reranker. **Rien n'est entraîné à cette
étape.**

Généré le 26/12/2026 par `uv run python scripts/jeu_reranker.py` (7 min, base PGVector et Ollama démarrés) ;
contrôles : `uv run pytest tests/test_reranker.py` (sans base) ou `uv run python scripts/jeu_reranker.py --controles`
(contre la base). Graine aléatoire fixe (2026) : la même base redonne le même jeu.

## 1. Fichiers (`data/reranker/`)

| Fichier | Contenu |
|---|---|
| `entrainement.jsonl` | 783 exemples |
| `validation.jsonl` | 158 exemples |
| `test.jsonl` | 160 exemples |
| `candidats_validation.jsonl`, `candidats_test.jsonl` | les 20 premiers candidats de la recherche actuelle pour chaque question, avec leur pertinence |
| `passages.jsonl` | les 359 passages des 27 documents fictifs, tels qu'indexés (copie de la base, pour les contrôles sans base) |
| `statistiques.json` | chiffres ci-dessous, mesures du classement actuel, liste des problèmes (vide) |
| `a_verifier.csv` | 100 exemples pour la vérification humaine (colonne `ok` vide) |

Un exemple (une ligne JSON) :

| Champ | Sens |
|---|---|
| `id` | `ent-0001`, `val-0001`, `tes-0001` |
| `question` | la question en français |
| `passage_pertinent`, `element_id`, `document_id` | le passage qui répond, texte exact de la base (avec sa ligne de contexte) |
| `passage_negatif`, `element_id_negatif`, `document_id_negatif` | le négatif difficile |
| `famille` | `moteur` ou `pompe` |
| `type` | `valeur`, `voyant`, `alarme`, `panne`, `entretien`, `procédure`, `sécurité` |
| `type_negatif` | `autre modèle`, `autre version` ou `recherche` |
| `pertinents` | **tous** les `element_id` qui contiennent la réponse (utile au calcul des mesures) |
| `reponse`, `cle`, `valeurs` | la ligne attendue du manuel, sa forme normalisée et ses nombres avec unité |
| `nomme_equipement`, `modele_phrase`, `partie` | la question nomme-t-elle l'équipement ; modèle de phrase utilisé ; partie |

## 2. Méthode

**Source.** `data/corpus/fiches.json` (le contenu de chaque document fictif, écrit avant de générer les PDF) donne
la réponse attendue ; les passages viennent de la table `data_chunks`, filtrée sur les noms `MTR2xx_vN.pdf` et
`PMP3xx_vN.pdf`. Aucun passage des manuels ABB ou Pentair, aucun texte d'eux : un contrôle le vérifie.

**Un fait = une ligne de manuel connue.** 1 015 faits : 407 caractéristiques (6 tirées au hasard par document sont utilisées, soit 162), 108 tâches
d'entretien, 81 voyants, 108 codes d'alarme, 108 pannes (première cause du symptôme), 135 étapes de procédure,
68 phrases de sécurité. Chaque fait a une **clé** (la ligne normalisée : minuscules, sans accents ni ponctuation) et
ses **valeurs** (nombres avec unité : « 4000 operating hours », « 5 g »).

**Pertinent** = passage du bon document qui contient la clé, ou toutes les valeurs. Le passage montré est celui qui
répond le plus directement : tableau 2-1 pour une valeur, 3-1 pour l'entretien, 4-1 pour un voyant, 4-2 pour un
code, la fiche du symptôme pour une panne, le texte pour une procédure ou la sécurité. Les autres passages qui
contiennent la réponse sont listés dans `pertinents`.

**Question qui ne nomme pas l'équipement** (62, « Que signifie le code A10 ? », « Mon moteur vibre trop, que
vérifier ? ») : tous les passages valables de tous les documents fictifs concernés sont marqués pertinents (A10 :
10 passages dans 5 documents). Ces questions ne portent que sur une réponse commune à plusieurs manuels : un voyant
orange, qui change de sens selon le modèle, n'en fait pas partie.

**Négatif difficile**, dans cet ordre :
1. **autre version** : même passage dans l'autre édition de MTR205 (70 % des cas quand il en existe un valide) ;
2. **autre modèle** : même tableau ou même section dans un autre modèle de la même famille (voyant orange de MTR203
   contre celui de MTR207) ;
3. **recherche** : passage bien classé par la recherche actuelle mais qui ne répond pas.

Le choix entre 2 et 3 est tiré au hasard. **Le code vérifie qu'un négatif ne contient ni la clé ni toutes les
valeurs de la réponse** et qu'il n'est pas dans `pertinents` ; sinon, il est refusé. C'est pourquoi un seul négatif
est « autre version » : MTR205 v1 et v2 ne diffèrent que par l'intervalle de regraissage (3 000 h contre 2 000 h),
donc l'autre édition contient la réponse pour toutes les autres questions. De même, une cause de panne commune à
tous les modèles ne peut pas avoir de négatif « autre modèle ».

**Questions variées.** 10 modèles de phrases par type (et 5 pour les questions sans équipement) : courtes
(« MTR203 voyant orange »), longues (« En arrivant sur site, je vois le témoin lumineux orange clignotant… »), façon
technicien (« Alarme A20 sur le moteur MTR201, que faire ? »), avec les mots du manuel (« Signification du voyant
Orange », « Maintenance Schedule… Every month ») ou sans (« le moteur chauffe trop »). Les noms des paramètres, des
tâches, des symptômes et des étapes sont traduits à la main.

## 3. Séparation

| Partie | Références | Exemples | Part |
|---|---|---|---|
| Entraînement | MTR201, 203, 204, **205 (v1 et v2)**, 207, 208, 210, 212, 213 ; PMP301, 302, 303, 305, 306, 307, 309, 311, 312 | 783 | 71 % |
| Validation | MTR209, MTR211, PMP304, PMP308 | 158 | 14 % |
| Test | MTR202, MTR206, PMP310, PMP313 | 160 | 15 % |

- **Par équipement** : 9 / 2 / 2 références par famille, tirées au hasard. Un document n'est que dans une partie,
  ses passages aussi (positifs et négatifs). MTR205 v1 et v2 sont dans la même partie.
- **Modèles de phrases disjoints** : 6 modèles par type pour l'entraînement, 2 pour la validation, 2 autres pour
  le test (3 / 1 / 1 pour les questions sans équipement). Les formulations du test ne reprennent donc pas celles de
  l'entraînement.
- **Questions protégées** : les 25 questions du classement de l'étape 1 (dont les questions de contrôle), les
  questions inédites, nouvelles et celles des 12 photos ne sont jamais dans l'entraînement, ni à l'identique ni
  presque (60 % de mots en commun ou plus) : 30 questions ont été écartées pour cette raison.

## 4. Chiffres

| Type | Entraînement | Validation | Test | Total |
|---|---|---|---|---|
| valeur | 110 | 24 | 24 | 158 |
| voyant | 102 | 24 | 25 | 151 |
| alarme | 160 | 21 | 26 | 207 |
| panne | 109 | 22 | 21 | 152 |
| entretien | 111 | 26 | 22 | 159 |
| procédure | 95 | 21 | 21 | 137 |
| sécurité | 96 | 20 | 21 | 137 |
| **Total** | **783** | **158** | **160** | **1 101** |

Moteurs 592, pompes 509. Négatifs : 633 « recherche », 467 « autre modèle », 1 « autre version ». Écartés pendant la
construction : 30 questions protégées, 22 questions sans négatif valide, 5 questions sans passage pertinent dans leur
partie.

## 5. Classement actuel (validation et test)

Pour chaque question de validation et de test, la recherche actuelle de l'agent (traduction anglaise par le modèle,
puis recherche hybride avec la question et sa traduction) donne ses candidats ; les 20 premiers des documents
fictifs sont enregistrés avec leur pertinence (`pertinents`).

| Partie | Questions | nDCG@5 | MRR@10 | Bon passage absent des 20 |
|---|---|---|---|---|
| Validation | 158 | 0,821 | 0,906 | 0 |
| Test | 160 | 0,743 | 0,902 | 1 |

nDCG@5 compte tous les passages pertinents (une question sans équipement en a souvent plus de 5) ; MRR@10 regarde
le premier. Le bon passage est presque toujours dans les 20 : un reranker pourra seulement le remonter, ce qui est
son rôle.

## 6. Contrôles automatiques

`tests/test_reranker.py` (9 tests, dans la suite rapide) et le mode `--controles` vérifient :
- 1 000 à 1 200 exemples ; aucun identifiant, question ou triplet (question, positif, négatif) en double ;
- chaque `element_id` existe, et le passage est le texte exact de la base ;
- le positif contient la réponse, **le négatif ne la contient pas** et n'est pas pertinent ;
- aucune fuite : aucun document, aucune question, aucun modèle de phrase commun à deux parties ;
- aucune question protégée dans l'entraînement ; MTR205 v1 et v2 dans la même partie ;
- seulement des documents fictifs, aucun texte ABB ou Pentair ;
- équilibre : chaque type entre 8 et 25 % du jeu, chaque famille au moins 40 %, entraînement entre 62 et 78 % ;
- candidats : 20 par question de validation et de test ; les mesures enregistrées sont recalculées ;
- `a_verifier.csv` : 100 lignes, colonne `ok` vide, 7 types équilibrés (14 ou 15 chacun), les 3 parties.

## 7. Vérification humaine

`data/reranker/a_verifier.csv` : 100 exemples tirés au hasard, 14 ou 15 par type, 58 en entraînement, 21 en
validation et 21 en test. UTF-8 avec BOM et séparateur « ; » : Excel l'ouvre directement avec les accents. Colonnes :
id, partie, type, famille, document, question, réponse attendue, passage pertinent, passage négatif, type de
négatif, document du négatif, **ok** (vide, à remplir : la question est-elle naturelle, le positif répond-il, le
négatif est-il proche sans répondre ?).

## 8. Limites

- **Documents fictifs** : 27 manuels générés, très réguliers (mêmes sections, mêmes tableaux, phrases de procédure
  et de sécurité identiques d'un modèle à l'autre à un nombre près). Un reranker entraîné ici apprendra cette
  structure ; il devra être évalué sur de vrais manuels avant tout usage.
- **Phrases construites à partir de modèles** : 95 modèles de phrases écrits à la main, avec des champs traduits à
  la main. La variété est réelle mais limitée ; il n'y a ni fautes de frappe, ni abréviations, ni questions mal
  posées de vrais techniciens.
- **Négatifs « autre version »** : un seul, car les deux éditions de MTR205 ne diffèrent que sur une valeur.
- **Pertinence par correspondance de texte** : un passage est pertinent s'il contient la ligne attendue. Un passage
  qui répond par une paraphrase (description d'une figure, par exemple) n'est pas compté pertinent ; la vérification
  humaine sert aussi à le repérer.
- **Candidats filtrés** : la recherche actuelle porte sur toute la base ; seuls les candidats des documents fictifs
  sont gardés, pour qu'aucun texte réel n'entre dans le jeu. Les mesures du classement sont donc un peu optimistes.
- **Questions sans équipement** : 62 seulement, presque toutes en entraînement (56), car il y a peu de réponses
  communes à plusieurs manuels.
