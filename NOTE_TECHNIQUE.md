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
| Indexation | `rag/indexation.py`, `indexer_tout.py` | Texte découpé (`SentenceSplitter`, 512 tokens, chevauchement 64) ; description de chaque image par `qwen3-vl` (mise en cache) ; OCR RapidOCR des images d'au moins 40 mots ; embeddings `nomic-embed-text` avec le préfixe `search_document:` (768 dim.) ; index plein texte GIN ; vecteurs CLIP ViT-B-32 (512 dim.) ; stockage PGVector |
| Recherche | `rag/recherche.py`, `rag/glossaire.py` | Recherche hybride : similarité cosinus (préfixe `search_query:`) et plein texte PostgreSQL, fusionnées par RRF ; glossaire français-anglais ; filtres par type et par manuel ; CLIP pour chercher une figure par texte ou par photo |
| Réponse | `rag/agent.py`, `rag/garde_fou.py` | Agent LangChain (3 outils, mémoire par conversation) et RAG classique en repli ; citations `[manuel, p. N]` construites à partir des métadonnées ; garde-fou sur les nombres et leurs unités |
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

S'y ajoutent 29 extraits lus par OCR (f00637 : 22, MN408 : 4, MN403 : 2, MN414 : 1), soit 289 lignes dans
`data_chunks` ; 44 lignes dans `data_images_clip`.

Durées mesurées sur CPU, sans GPU :

| Indexation | Durée |
|---|---|
| Attention (première version du projet) | 1 662 s |
| MN403, première indexation (3 images décrites) | 389,8 s ; 92 à 136 s par image |
| MN403 réindexé avec `--forcer` (descriptions reprises du cache) | 63,8 s ; 0,2 s par image après le chargement de CLIP |
| MN408, MN414 et f00637 (38 images) | 3 585 s |
| Réindexation des 5 PDF avec préfixes et OCR (descriptions reprises de `data/descriptions.json`, sauf les 3 figures d'Attention décrites à nouveau) | 885,5 s |

La réindexation de MN403 a remplacé ses 47 lignes sans toucher aux autres manuels ni créer de doublon.

## 6. Tests de bout en bout (avant les corrections de fiabilité)

Cette section décrit l'état avant les corrections de la section 7. `tests_questions.py` pose 10 questions à l'agent réel (vrai index, `qwen3-vl:2b-instruct` via Ollama, tous les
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

## 7. Fiabilité des réponses : corrections et résultats

Objectif : améliorer le résultat de la section 6 par des corrections générales, sans réponse écrite en dur ni
question modifiée. Méthode : 6 questions de contrôle écrites d'abord (réponse et page lues dans les PDF, au moins une
par manuel), jamais utilisées pour le réglage et lancées une seule fois à la fin ; rang du bon extrait mesuré sans LLM
avant et après ; puis un passage complet des 10 questions et un des 6 questions de contrôle, relus un par un.

### Corrections

1. **Préfixes `nomic-embed-text`** : le modèle est entraîné avec `search_document:` devant les textes indexés et
   `search_query:` devant les questions. Ils n'étaient pas utilisés ; ils sont passés à `OllamaEmbedding`
   (`text_instruction`, `query_instruction`), ce qui impose de réindexer.
2. **Recherche hybride** : la recherche vectorielle manque les termes exacts (« seal carrier », « 254-286 »). Une
   recherche plein texte PostgreSQL (`to_tsvector('english')`, index GIN, requête en OU, mots vides français retirés,
   `ts_rank` normalisé par la longueur) est ajoutée. Les classements vectoriel et plein texte de plusieurs
   formulations (question traduite, question d'origine, requête de l'agent) sont fusionnés par Reciprocal Rank
   Fusion : score = Σ 1 / (60 + rang). Le filtre par manuel s'applique aux deux recherches.
3. **Glossaire** : environ 90 termes de maintenance français-anglais (`rag/glossaire.py`). Les termes trouvés dans la
   question sont imposés au traducteur et ajoutés à chaque formulation en français. La question 1 échouait parce que
   la traduction donnait « oil » au lieu de « grease ».
4. **OCR** : RapidOCR (modèles ONNX, CPU) lit les images ; si au moins 40 mots sont lus (tableau ou texte), le texte
   est découpé en extraits séparés, liés à l'image. Vérification sur f00637 p. 30-31 : 81, 238 et 272 mots lus, dont
   « C. Pump not primed | Reprime. Inspect suction system for air leaks ». Les modèles Ollama sont déchargés avant
   l'OCR et CLIP (8 Go de RAM).
5. **Fenêtre d'extrait** : 107 des 289 extraits dépassent 1 200 caractères, et la coupure cachait « Maximum depth is
   30 ft » (caractère 1 668). On transmet désormais la fenêtre de 1 600 caractères qui contient le plus de mots de la
   question.
6. **Garde-fou** (`rag/garde_fou.py`) : chaque nombre suivi d'une unité (pieds, quarts, °C, psi, h, mois…, synonymes
   français et anglais, intervalles) est cherché dans les extraits fournis ; dans un tableau, le nombre dans une
   cellule et l'unité dans le même tableau suffisent. Si une valeur manque, la réponse est régénérée une fois, avec
   les mêmes extraits, la liste des valeurs absentes et l'interdiction de toute conversion d'unité. Si une valeur
   absente reste, l'application affiche « Valeur non vérifiée… » et ouvre les extraits sources.
7. **Consignes** : le N de « p. N » est un numéro de page, pas de figure ; aucune conversion d'unité, même entre
   parenthèses.
8. **Délais** : 60 s par requête SQL (`statement_timeout`), 15 min par question (processus séparé, verdict
   « échec »), reprise d'un test interrompu. Un passage précédent avait été bloqué par une mise en veille du PC.

### Rang du bon extrait (sans LLM, question en français, 50 premiers résultats)

| Question | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | C1 | C2 | C3 | C4 | C5 | C6 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Avant | 10 | > 50 | > 50 | 2 | 1 | 8 | > 50 | 1 | 13 | 17 | 4 | 26 | > 50 | > 50 | 1 |
| Après | 5 | 1 | 24 | 1 | 1 | 1 | 10 | 1 | 6 | 3 | 1 | 1 | 2 | 1 | 6 |

Dans les 6 premiers : 5 sur 15 avant, 13 sur 15 après. Pour les questions 3 et 7, l'agent retrouve quand même le bon
extrait grâce à la fusion de ses formulations.

### Résultats

Règle de verdict commune : juste = valeur attendue et page attendue citée, sans valeur ni source fausse ; partiel =
valeur attendue avec une erreur (conversion ou valeur inventée, valeur d'un autre élément, citation fausse, page non
citée) ; faux = valeur absente. Relu avec cette règle, l'état d'avant donne 5 / 2 / 3 (la question 5, qui mêlait
« 250 à 449 T » à la distance, passe de juste à partiel).

| | Justes | Partiels | Faux | Échecs | Durée |
|---|---|---|---|---|---|
| 10 questions, avant | 5 | 2 | 3 | – | 16 min |
| 10 questions, après | 5 | 4 | 1 | 0 | 1 073 s |
| 6 questions de contrôle, après | 4 | 2 | 0 | 0 | 585 s |

| # | Avant | Après | Constat après |
|---|---|---|---|
| 1 | faux | partiel | 1.0 cu. in. [MN403, p. 13], mais aussi attribué au tableau 3-5 de MN408 |
| 2 | juste | partiel | 6 mois juste, puis des fréquences de roulements de MN408 p. 24 (2 mois, 1 mois ou 700 h) |
| 3 | faux | partiel | 30 pieds juste ; « 9 mètres » inventé, gardé après la régénération, avertissement affiché |
| 4 | juste | juste | Avertissement à tort sur « 1200 RPM », présent dans [MN408, p. 22] |
| 5 | partiel | partiel | 4" (100 mm) juste, page 31 citée au lieu de 9 |
| 6 | partiel | juste | 2,0 à 2,5 quarts [MN414_0224, p. 11], sans conversion |
| 7 | faux | faux | Procédure d'amorçage générique ; l'extrait OCR [p. 30] est transmis mais ignoré |
| 8 | juste | juste | Figure 2 affichée ; dernière phrase « Je ne trouve pas… » contradictoire |
| 9 | juste | juste | |
| 10 | juste | juste | |
| C1 | – | partiel | Black Pearl EP N-2 [MN403, p. 13], puis répété avec 3 citations MN408 inventées |
| C2 | – | juste | Polyrex EM [MN408, p. 21] ; dernière phrase contradictoire |
| C3 | – | juste | 10 °C (50 °F) à 49 °C (120 °F) [MN408, p. 5] |
| C4 | – | juste | 160 ft (49 m) ou 100 PSI [MN414_0224, p. 8] |
| C5 | – | partiel | Plus de 0,020" : juste, aucune page citée |
| C6 | – | juste | h = 8 [p. 5] |

Le garde-fou a déclenché deux régénérations (questions 3 et 4) : aucune n'a supprimé la valeur signalée. Bilan :
moins de réponses fausses (3 → 1) et une seule valeur inventée, signalée. En revanche, le nombre de réponses
entièrement justes ne change pas (5) : les réponses sont plus longues et le modèle ajoute des erreurs autour de la
bonne valeur. Biais à connaître : le glossaire a été écrit après les questions de contrôle et contient quelques-uns
de leurs mots, qui sont aussi des termes courants de maintenance.

## 8. Limites observées

- **Modèle de 2 milliards de paramètres** : c'est la limite principale après les corrections. Avec le bon extrait
  sous les yeux, il ajoute des conversions inventées (question 3, même après régénération), mélange des valeurs
  d'un autre élément (question 2), invente ou décale des citations (C1, question 5), ignore un tableau de dépannage
  (question 7), conclut parfois par « Je ne trouve pas… » après une bonne réponse et répète des paragraphes.
- **Garde-fou** : il vérifie qu'un nombre et son unité existent dans les extraits, pas qu'ils s'appliquent à
  l'élément demandé (question 2) ; il donne aussi des avertissements à tort quand le nombre et l'unité sont éloignés
  dans l'extrait (« 1200 RPM », question 4). Il ne vérifie pas les numéros de page cités.
- **Traduction et glossaire** : le glossaire couvre environ 90 termes ; un terme absent peut encore être mal traduit.
- **OCR** : seules les images d'au moins 40 mots sont lues ; la mise en page des tableaux est perdue (lignes de texte).
- **Vitesse** : sans GPU, 92 à 136 s pour décrire une image, 59 à 222 s par réponse (une régénération ajoute environ
  une minute).
- **Mémoire** : sur cette machine (7,7 Go de RAM, souvent moins de 1 Go libre), les modèles Ollama doivent être
  déchargés avant CLIP ou l'OCR ; un passage de test a été bloqué par une mise en veille du PC, d'où les délais
  maximaux ajoutés.

## 9. Améliorations possibles

- Modèle plus grand ou fine-tuné sur des documents de maintenance (étape 2 du projet) pour la fidélité aux chiffres,
  aux unités et aux citations.
- Reranking des extraits fusionnés par un modèle de reranking (cross-encoder).
- Vérifier aussi les citations : page citée présente parmi les sources, valeur trouvée dans l'extrait de cette page.
- Réponse en deux temps pour un petit modèle : extraire d'abord la valeur et sa ligne de tableau, puis rédiger.
- GPU pour l'indexation et les réponses.
