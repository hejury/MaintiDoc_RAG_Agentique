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
| `passages.jsonl` | les 359 passages des 27 documents fictifs, tels que le reranker les lit (avec leur ligne de contexte), pour les contrôles sans base |
| `statistiques.json` | chiffres ci-dessous, mesures du classement actuel, liste des problèmes (vide) |
| `a_verifier.csv` | 100 exemples pour la vérification humaine (colonne `ok` : 20 « oui », 80 vides) |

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

**Chaque passage commence par sa référence.** Tous les passages donnés au reranker commencent par la ligne
« Reference: PMP304 | Version: 1 | Equipment: pump PMP304 | Section: … ». Les tableaux et les textes l'avaient
déjà (ajoutée à l'indexation) ; les fiches de dépannage et les descriptions de figures ne l'avaient pas :
« Troubleshooting – symptom: Insufficient flow or pressure » seul ne dit pas s'il s'agit de PMP304 ou de PMP308.
Une seule fonction écrit cette ligne à partir des métadonnées, sans la doubler si elle est déjà là
(`rag/documents.py` : `ligne_contexte`, `passage_complet`) ; l'indexation l'utilise aussi (lignes identiques pour
les 432 passages qui en avaient une), et le reranker de l'application l'utilisera sur les résultats de la
recherche. Section : celle de l'indexation, « Troubleshooting » pour le dépannage, la légende pour une figure.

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

**Le classement actuel est déjà bon** : MRR@10 d'environ 0,90, le bon passage est le plus souvent premier ou
deuxième. La marge de progrès est donc faible, surtout pour MRR@10 ; nDCG@5 en a un peu plus (0,74 en test), car
plusieurs passages pertinents doivent tenir dans les 5 premiers. **Le reranker peut ne pas améliorer ce
classement** : c'est un résultat possible, que le notebook mesure et écrit tel quel (section 9).

**Test séparé sur les vrais manuels** (`scripts/reranker_reels.py`) : les 14 questions existantes dont la preuve a
été relevée dans les PDF de MN403, MN408, MN414 et f00637 (1 à 8, C1 à C5, N1), avec les 20 premiers candidats de
la recherche actuelle et leur pertinence (bon manuel, bonne page, preuve dans le texte, comme `scripts/rangs.py`).
Les textes restent en local, dans `.cache/reranker_reels/`, **jamais dans git**. Le premier bon passage est au
rang 1 pour 8 questions, 2 ou 3 pour 4, 4 et 6 pour les deux autres, jamais absent des 20. Ce test sert seulement à
vérifier, sur ce PC et en inférence, que le reranker adapté ne dégrade pas les vrais manuels.

## 6. Contrôles automatiques

`tests/test_reranker.py` (13 tests, dans la suite rapide) et le mode `--controles` vérifient :
- 1 000 à 1 200 exemples ; aucun identifiant, question ou triplet (question, positif, négatif) en double ;
- chaque `element_id` existe, et le passage est le texte exact de la base ;
- le positif contient la réponse, **le négatif ne la contient pas** et n'est pas pertinent ;
- aucune fuite : aucun document, aucune question, aucun modèle de phrase commun à deux parties ;
- aucune question protégée dans l'entraînement ; MTR205 v1 et v2 dans la même partie ;
- seulement des documents fictifs, aucun texte ABB ou Pentair ;
- chaque passage (des exemples et de `passages.jsonl`) commence par sa propre référence, une seule fois ;
- équilibre : chaque type entre 8 et 25 % du jeu, chaque famille au moins 40 %, entraînement entre 62 et 78 % ;
- candidats : 20 par question de validation et de test ; les mesures enregistrées sont recalculées ;
- `a_verifier.csv` : 100 lignes, 7 types équilibrés (14 ou 15 chacun), les 3 parties ; colonne `ok` : exactement
  les 20 exemples contrôlés à la main marqués « oui », les 80 autres vides ;
- le défaut connu (section 7) : exactement 13 exemples, toujours les mêmes, et un seul d'entre eux (ent-0422) dans
  l'échantillon relu.

## 7. Vérification humaine

`data/reranker/a_verifier.csv` : 100 exemples tirés au hasard, 14 ou 15 par type, 58 en entraînement, 21 en
validation et 21 en test. UTF-8 avec BOM et séparateur « ; » : Excel l'ouvre directement avec les accents. Colonnes :
id, partie, type, famille, document, question, réponse attendue, passage pertinent, passage négatif, type de
négatif, document du négatif, **ok** (rempli à la main : « oui » pour les 20 exemples contrôlés à la main, vide pour
les 80 autres ; critères : la question est-elle naturelle, le positif répond-il, le négatif est-il proche sans
répondre ?). Une nouvelle génération du fichier (`scripts/jeu_reranker.py`) garde les valeurs déjà saisies.

Vérification. Un échantillon de 100 exemples sur 1 101 a été relu : 98 corrects, 1 incorrect (ent-0422) et 1 douteux
(val-0062). Parmi eux, 20 exemples tirés au hasard et répartis sur les 7 types ont été contrôlés à la main :
20 corrects. Les 1 101 exemples ont aussi passé les contrôles automatiques.

Défaut connu. La relecture a révélé un problème pour la question « comment ouvrir la vanne de refoulement ». Pour
13 exemples sur 1 101 (1,2 %), le passage marqué pertinent contient la valeur du débit, mais pas l'étape demandée.
La règle automatique considérait qu'une valeur identique suffisait. Le jeu et le modèle n'ont pas été modifiés.

Ce que le code vérifie (`tests/test_reranker.py`) : les 13 exemples sont ceux de type procédure dont la réponse est
l'étape « Open the discharge valve slowly; never run the pump below … m3/h » et dont le passage pertinent contient le
débit mais pas cette étape (9 en entraînement, 2 en validation, 2 en test : ent-0385, 0386, 0394, 0395, 0398, 0417,
0422, 0424, 0428, val-0072, 0074, tes-0071, 0082) ; ent-0422 et val-0062 sont bien dans l'échantillon, et ent-0422
est le seul des 13 à y figurer. La colonne `ok` contient 20 « oui » et 80 cases vides ; les 20 exemples contrôlés à
la main, listés par le code, sont : ent-0083, ent-0103, ent-0365, ent-0393, ent-0414, ent-0485, ent-0540, ent-0558,
ent-0583, ent-0725, tes-0032, tes-0043, tes-0052, tes-0132, tes-0145, tes-0152, val-0020, val-0035, val-0062,
val-0128 (10 en entraînement, 4 en validation, 6 en test ; 3 par type, 2 en procédure : les 7 types). ent-0422
(incorrect) n'en fait pas partie. **À signaler :** val-0062, classé douteux dans la relecture des 100, est l'un des
20 marqués « oui ». Les 80 autres exemples de l'échantillon ont été relus, pas contrôlés à la main.
La même règle « toutes les valeurs » rend aussi pertinents 14 passages pour la question « combien de graisse
injecter dans chaque roulement » ; ils contiennent la quantité demandée et répondent donc bien à la question.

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

## 9. Entraînement sur Google Colab (livrable L2.4)

Le reranker n'est **pas entraîné sur ce PC** (8 Go de RAM, pas de GPU). Le notebook
[`notebooks/04_reranker_colab.ipynb`](../notebooks/04_reranker_colab.ipynb) tourne sur Colab avec le GPU T4
gratuit, en 10 à 20 minutes environ :
[ouvrir dans Colab](https://colab.research.google.com/github/hejury/MaintiDoc_RAG_Agentique/blob/main/notebooks/04_reranker_colab.ipynb).

- **Données** : lues dans le dépôt GitHub public, à un commit précis noté avec l'empreinte SHA-256 de chaque
  fichier ; rien à envoyer à la main. Bibliothèques fixées : transformers 5.27.1, huggingface_hub 2.4.0,
  tokenizers 0.23.3, safetensors 0.8.0 ; PyTorch est celui de Colab, sa version est notée.
- **Modèle de départ** : `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, révision
  `1427fd652930e4ba29e8149678df786c240d8825`, 118 millions de paramètres, multilingue (mMARCO, 14 langues dont le
  français), licence **Apache-2.0** (vérifiée par le notebook). Il a été entraîné sur mMARCO, traduction de
  MS MARCO, dont les données sont réservées à un usage non commercial : à vérifier avant tout usage commercial.
- **Entraînement** : paires (question, positif) notées 1 et (question, négatif difficile) notées 0, plus 3 négatifs
  pris **dans les documents d'entraînement seulement** (2 de la même section, 1 au hasard), chacun vérifié sans la
  réponse : environ 3 900 paires. Longueur : sur l'entraînement, médiane 208 tokens, 0,8 % des paires au-delà de 512 ; le
  notebook prend la plus petite limite qui coupe au plus 5 % des paires (512), en coupant le passage, jamais la
  question. Graine fixe 2026, perte BCE, AdamW, lot 16.
- **Robustesse** : si GitHub répond 503 (ou 429, 500, 502, 504, ou coupure réseau), le notebook réessaie jusqu'à
  6 fois (attentes de 5 à 60 s). Avant le téléchargement, une copie sur Google Drive est possible
  (`COPIER_DRIVE = True`), car les fichiers d'une session Colab disparaissent avec elle.
- **Réglages choisis sur la validation** : taux d'apprentissage 1e-5, 2e-5 ou 3e-5 ; jusqu'à 4 époques ; arrêt dès
  qu'une époque n'améliore pas le nDCG@5 de validation ; on garde la meilleure version.
- **Comparaison** sur les mêmes 20 candidats : sans reranker, reranker d'origine, reranker adapté ; nDCG@5 et
  MRR@10, au total et par type de question, avec un intervalle de confiance à 95 % (bootstrap sur les questions).
  Le **test** est mesuré une seule fois, à la fin ; la cellule refuse d'être relancée.
- **Sorties** : `reranker_maintidoc.zip` (modèle, `parametres.json`, `versions.json`, `metriques.json`) et
  `resultats_reranker.json`, téléchargés par la dernière cellule. Publication sur Hugging Face : cellule facultative
  (`PUBLIER = False`), jeton lu dans les secrets de Colab, dépôt privé.
- **Vérifié sur ce PC** avec 10 exemples et 1 étape sur CPU (toutes les cellules passent) ; les sorties de cet essai
  ont été effacées et aucun de ses chiffres n'est gardé.
- **Ensuite, en local** : `uv run python scripts/reranker_reels.py evaluer reranker_maintidoc.zip` compare les trois
  systèmes sur les 14 questions des vrais manuels (inférence sur CPU, aucun entraînement).

Rappel : le classement actuel est déjà bon (MRR@10 d'environ 0,90). **Le reranker peut ne pas l'améliorer** ; si
les intervalles de confiance se chevauchent, l'écart n'est pas démontré et le notebook l'écrit.

Résultats de l'entraînement, des vrais manuels et des réponses finales : [rapport_reranker.md](rapport_reranker.md)
(livrable L2.5).
