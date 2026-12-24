# Note technique — MaintiDoc, partie 1 : RAG agentique multimodal

## 1. Objectif

Répondre à des questions de maintenance sur un corpus de manuels PDF en exploitant le texte, les tableaux et les
figures, avec des réponses fondées sur les manuels et des citations vérifiables `[manuel, p. N]`. Une photo peut être
jointe : elle est comparée aux figures des manuels.

Corpus : 5 PDF, 115 pages.

| PDF | Contenu | Pages |
|---|---|---|
| `MN403.pdf` | Baldor, moteurs immergeables (washdown / immersible) | 20 |
| `MN408.pdf` | Baldor, moteurs AC (installation, lubrification, dépannage) | 36 |
| `MN414_0224.pdf` | Baldor, moteurs submersibles | 16 |
| `f00637-frame-mounted-centrfugal-pump-iom.pdf` | Pentair Berkeley, pompe centrifuge sur châssis | 32 |
| `attention_is_all_you_need.pdf` | Article *Attention Is All You Need* (document de départ) | 11 |

## 2. Chaîne de traitement

| Étape | Fichier | Traitement |
|---|---|---|
| Extraction | `rag/extraction.py` | Texte par page (`PyMuPDFReader`) ; tableaux (`find_tables`) en Markdown ; images intégrées et figures vectorielles découpées à 150 dpi avec leur légende |
| Indexation | `rag/indexation.py`, `indexer_tout.py` | Texte découpé (`SentenceSplitter`, 512 tokens, chevauchement 64) ; description de chaque image par `qwen3-vl` (mise en cache) ; embeddings `nomic-embed-text` (768 dim.) ; vecteurs CLIP ViT-B-32 (512 dim.) ; stockage PGVector |
| Recherche | `rag/recherche.py` | Similarité cosinus, filtres par type (texte, tableau, image) et par manuel ; CLIP pour chercher une figure par texte ou par photo |
| Réponse | `rag/agent.py` | Agent LangChain (3 outils, mémoire par conversation) et RAG classique en repli ; citations `[manuel, p. N]` construites à partir des métadonnées |
| Interface | `app.py` | Conversations, suggestions, photo jointe, réponses avec citations, sources et figures ; recherche par image ; paramètres (manuels indexés, choix du manuel, ajout de document) |

Base vectorielle (PostgreSQL + PGVector) : table `data_chunks` (texte, tableaux, descriptions d'images) et table
`data_images_clip` (vecteurs CLIP). Métadonnées : `type`, `source` (nom du PDF), `page`, `legende`, `chemin_image`,
`description`.

## 3. Extraction des figures

Les manuels de maintenance posent des problèmes absents de l'article de départ ; `rag/extraction.py` les traite :

- **Figures vectorielles** : beaucoup de schémas sont dessinés (traits PDF), sans image intégrée. Ils sont découpés
  autour de leur légende, en s'arrêtant au premier paragraphe ou à une autre légende.
- **Légendes** : la plus proche, au-dessus ou au-dessous, une seule par figure, partagée par des images côte à côte ;
  reconnue sans tenir compte de la casse (`Figure`, `FIGURE`, `Fig.`, `Table`, `TABLE`).
- **Faux tableaux** : figures détectées à tort comme tableaux, sommaires et cadres décoratifs sont écartés.
- **Figures sans numéro** : légende de secours tirée du titre de section, `Figure (sans numéro) – <titre>`.

Résultat mesuré avec `test_extraction.py` : 44 figures et 19 tableaux sur les 5 PDF, aucune figure sans légende,
4 légendes de secours (1 dans MN408, 3 dans f00637).

## 4. Plusieurs manuels et reprise de l'indexation

- Chaque ligne de la base porte le nom de son PDF (`source`). Réindexer un PDF supprime seulement ses lignes, dans les
  deux tables, et seulement une fois tous ses embeddings calculés : un plantage en cours de route ne vide pas l'index.
- Les descriptions d'images, l'étape la plus lente, sont enregistrées une par une dans `data/descriptions.json`
  (clé : nom du PNG + empreinte SHA-256 du fichier) et réutilisées. Une indexation interrompue reprend sans redécrire
  les images ; une image modifiée est redécrite.
- `indexer_tout.py` ignore les PDF déjà indexés (`--forcer` pour les refaire) et affiche la durée par image et par PDF.
- Les citations `[MN403, p. 9]` sont construites à partir des métadonnées des extraits, et les sources affichées
  aussi : elles ne dépendent pas du texte généré par le modèle.
- Un filtre facultatif limite la recherche (texte et image) à un seul manuel.

## 5. Résultats de l'indexation

| PDF | Passages | Tableaux | Figures |
|---|---|---|---|
| MN403 | 39 | 2 | 3 |
| MN408 | 61 | 12 | 6 |
| MN414_0224 | 27 | 1 | 7 |
| f00637 | 47 | 1 | 25 |
| attention_is_all_you_need | 23 | 3 | 3 |
| **Total** | **197** | **19** | **44** |

Durées mesurées sur CPU, sans GPU :

| Indexation | Durée |
|---|---|
| Attention (première version du projet) | 1 662 s |
| MN403, première indexation (3 images décrites) | 389,8 s ; 92 à 136 s par image |
| MN403 réindexé avec `--forcer` (descriptions reprises du cache) | 63,8 s ; 0,2 s par image après le chargement de CLIP |
| MN408, MN414 et f00637 (38 images) | 3 585 s |

La réindexation de MN403 a remplacé ses 47 lignes sans toucher aux autres manuels ni créer de doublon.

## 6. Tests de bout en bout

`tests_questions.py` pose 10 questions à l'agent réel (vrai index, `qwen3-vl:2b-instruct` via Ollama, tous les
manuels) et teste la recherche par image avec 2 figures modifiées. Les réponses attendues ont été relevées dans les
PDF avant d'interroger l'agent. Résultats complets : `docs/resultats_tests.json`.

| # | Question (manuel) | Attendu | Obtenu | Verdict | Durée |
|---|---|---|---|---|---|
| 1 | Graisse, moteur 254-286 (MN403) | 1.0 cu. in. [MN403, p. 13] | « 1.4 gallons » [MN408, p. 23] | faux | 176 s |
| 2 | Graissage du seal carrier (MN403) | 6 mois [MN403, p. 14] | 6 mois [MN403, p. 14] | juste | 47 s |
| 3 | Profondeur maximale d'immersion (MN403) | 30 pieds [MN403, p. 9 ou 13] | « Je ne trouve pas » | faux | 39 s |
| 4 | Fréquence d'inspection (MN408) | 500 h ou 3 mois [MN408, p. 21] | 500 h ou 3 mois [MN408, p. 21] | juste | 49 s |
| 5 | Dégagement d'entrée d'air, carcasse 250-449T (MN408, tableau) | 4" (100 mm) [MN408, p. 9] | 4" (100 mm) [MN408, p. 9], formulation confuse | juste | 97 s |
| 6 | Huile, carcasse 210TY (MN414, tableau) | 2,0 à 2,5 quarts [MN414_0224, p. 11] | 2,0 à 2,5 « gallons » [MN414_0224, p. 11] | partiel | 136 s |
| 7 | Pompe non amorcée (f00637, tableau de dépannage) | Réamorcer, vérifier les fuites d'air à l'aspiration [p. 30-31] | Procédure générique, p. 17-19 | faux | 153 s |
| 8 | Schéma de la fondation (f00637, figure) | Figure 2 affichée [p. 6] | Figure 2 [p. 6] affichée en premier | juste | 110 s |
| 9 | Couches de l'encodeur (Attention) | 6 [attention_is_all_you_need, p. 3] | 6 [p. 3] | juste | 85 s |
| 10 | Pneus de chariot élévateur (hors manuels) | « Je ne trouve pas » | « Je ne trouve pas cette information dans les manuels » | juste | 65 s |

Bilan : 6 justes, 1 partiel, 3 faux ; 16 minutes au total. Le verdict automatique du script donnait la question 6
juste ; à la relecture, l'unité est fausse (gallons au lieu de quarts) et une conversion en litres est inventée.

Recherche par image (CLIP) : la figure d'origine arrive en premier dans les deux cas.

| Photo | Figure d'origine | Résultat |
|---|---|---|
| MN408 Figure 2-2, recadrée au centre (70 %) | [MN408, p. 12] | 1re, ressemblance 0,819 (suivante : 0,442) |
| f00637 Figure 12, réduite à 50 % puis JPEG qualité 60 | [f00637, p. 16] | 1re, ressemblance 0,951 (suivante : 0,694) |

### Causes des erreurs et corrections

Trois passages complets ont été faits ; seules des causes générales ont été corrigées, sans changer les questions.

| Passage | Justes / partiels / faux | Constat | Correction pour le passage suivant |
|---|---|---|---|
| 1 | 3 / 1 / 6 | L'agent n'appelle jamais d'outil : 10 réponses sur 10 viennent du repli RAG classique. La bonne page arrive souvent au rang 5 à 7, au-delà des 4 extraits gardés. | Consigne système de l'agent en anglais et sans la phrase « Je ne trouve pas… » (voir ci-dessous) ; 6 extraits au lieu de 4 |
| 2 | 2 / 2 / 6 | Les outils sont appelés, mais l'agent écrit sa requête en français et les tableaux ne sont jamais cherchés. | La question traduite en anglais passe en premier, la requête de l'agent ajoute 2 extraits ; `chercher_passages` cherche aussi dans les tableaux et les descriptions de figures |
| 3 | 7 / 0 / 3 (6 / 1 / 3 relu) | Résultat retenu. | — |

Cause de l'absence d'appel d'outils, vérifiée par des essais isolés : avec `qwen3-vl:2b`, dès que la consigne système
contient la phrase de repli « Si l'information n'est pas dans les extraits, réponds "Je ne trouve pas…" », le modèle
répond cette phrase sans appeler d'outil (0 appel sur 10 essais) ; sans elle et en anglais, il appelle l'outil (6 essais sur 6). Une
consigne d'outil en français n'est pas suivie non plus. La phrase de repli et la règle de citation sont donc ajoutées
à la fin du résultat de chaque outil.

Causes des 3 erreurs restantes :

- **Question 1 (recherche)** : la traduction automatique de la question a donné « oil » au lieu de « grease » ;
  [MN403, p. 13] n'arrive qu'au 9e rang et n'est pas transmise au modèle, qui invente une valeur.
- **Question 3 (recherche)** : l'extrait de [MN403, p. 9] retrouvé ne contient que des avertissements ; la phrase
  « Maximum depth is 30 ft » est dans un autre extrait, classé 13e ou 21e.
- **Question 7 (indexation)** : le tableau de dépannage de f00637 (p. 30-31) est une image. Sa description par le
  modèle vision ne recopie pas le texte du tableau (« Reprime. Inspect suction system for air leaks ») ; aucun extrait de
  ces pages n'est retrouvé parmi les 30 premiers.
- **Question 6 (modèle)** : bon extrait et bonnes valeurs, mais le modèle change l'unité.

## 7. Limites observées

- **Modèle de 2 milliards de paramètres** : il invente des valeurs quand le bon extrait manque (question 1), change
  des unités (question 6), cite parfois la page d'un extrait voisin et répète des phrases dans les réponses longues.
  Il n'appelle pas toujours un outil : 2 des 10 réponses du passage 3 viennent encore du repli RAG classique.
- **Tableaux en image** : les tableaux scannés (dépannage de f00637) ne sont pas lisibles par la recherche ; la
  description du modèle vision résume l'image au lieu de recopier son texte.
- **Traduction de la requête** : elle peut changer un terme technique (grease → oil) et faire perdre le bon passage.
- **Découpage du texte** : une valeur isolée dans un schéma (« Maximum depth is 30 ft ») tombe dans un extrait mal
  classé.
- **Vitesse** : sans GPU, 92 à 136 s pour décrire une image, 39 à 176 s par réponse.
- **Mémoire** : sur cette machine (7,7 Go de RAM), un test a planté au chargement de CLIP quand il ne restait que
  0,7 Go libres ; il a réussi après déchargement des modèles Ollama.

## 8. Améliorations possibles

- Modèle plus grand ou fine-tuné sur des documents de maintenance (étape 2 du projet) pour l'appel d'outils et la
  fidélité aux chiffres.
- OCR des tableaux et figures en image (texte indexé en plus de la description).
- Recherche hybride (mots-clés + vecteurs) et reranking : les termes exacts (« seal carrier », « 254-286 »)
  compenseraient une traduction imprécise.
- Garder le terme technique d'origine dans la requête traduite, ou chercher avec la question en français et en anglais.
- Contrôle automatique des unités et des valeurs citées par rapport à l'extrait.
- GPU pour l'indexation et les réponses.
