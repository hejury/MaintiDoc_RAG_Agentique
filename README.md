# MaintiDoc — Partie 1 : RAG agentique multimodal

Assistant documentaire destiné aux techniciens de maintenance. Cette première partie construit un RAG agentique
multimodal : il exploite le **texte**, les **tableaux** et les **images** de plusieurs manuels PDF, répond en citant
**le manuel et la page** (`[MN403, p. 9]`), et peut recevoir une **photo** à comparer aux figures des manuels.

## Avancement

| Étape | Contenu | État |
|---|---|---|
| 1 | RAG agentique multimodal | terminé |
| 2 | Fine-tuning | à venir |
| 3 | LangGraph et MCP | à venir |
| 4 | Clients, sécurité, déploiement | à venir |

L'étape 1 est terminée : l'ingestion des 5 PDF, la recherche, les réponses sourcées, la recherche par image et
l'interface fonctionnent (voir [Résultats de l'étape 1](#résultats-de-létape-1)). L'exactitude des réponses reste
limitée par le modèle de 2 milliards de paramètres : 6 justes, 1 partielle, 3 fausses sur 10 questions de test.

## Architecture

```
PDF ──► Extraction (LlamaIndex + PyMuPDF)
          ├─ texte    ──► chunks (SentenceSplitter) ──┐
          ├─ tableaux ──► Markdown ───────────────────┼─► nomic-embed-text ─► PGVector « chunks » (768)
          └─ images   ──► description qwen3-vl ───────┘
                      └──► CLIP ViT-B-32 ───────────────────────────────────► PGVector « images_clip » (512)
          (chaque ligne porte le nom du PDF dans la métadonnée « source »)

Question (+ photo) ──► Agent LangChain ──► outils : chercher_passages / chercher_tableaux / chercher_figures
                   (filtre facultatif sur un manuel)
                                     └──► qwen3-vl (Ollama) ──► réponse sourcée [manuel, p. N] + figures
```

| Rôle | Outil |
|---|---|
| Extraction PDF | LlamaIndex (`PyMuPDFReader`) + PyMuPDF (images, figures vectorielles, tableaux) |
| Embeddings texte | `nomic-embed-text` via Ollama |
| Embeddings image | CLIP `ViT-B-32` (open_clip, `laion2b_s34b_b79k`) |
| Descriptions d'images | `qwen3-vl:2b-instruct` via Ollama |
| Base vectorielle | PostgreSQL 16 + PGVector (Docker) |
| LLM | `qwen3-vl:2b-instruct` via Ollama, température 0 |
| Agent | LangChain `create_agent` + mémoire (`InMemorySaver`) |
| Interface | Streamlit |

## Installation

```bash
ollama pull qwen3-vl:2b-instruct
ollama pull nomic-embed-text
docker compose up -d                       # PGVector sur 127.0.0.1:5434
uv sync                                    # ou uv add ... (voir pyproject.toml)
copy .env.example .env
uv run playwright install chromium         # seulement pour scripts/captures.py (dépendance de développement)
```

## Manuels utilisés

Seul l'article *Attention Is All You Need* est versionné. Les manuels ne le sont pas (`.gitignore`) : téléchargez-les
et placez-les dans `data/pdf/`.

| Manuel | Lien |
|---|---|
| MN403 | https://www.baldor.com/mvc/DownloadCenter/Files/MN403 |
| MN408 | https://www.baldor.com/mvc/DownloadCenter/Files/MN408 |
| MN414 | https://www.baldor.com/mvc/DownloadCenter/Files/MN414 |
| f00637 | https://www.pentair.com/content/dam/extranet/web/nam/berkeley/manuals/f00637-frame-mounted-centrfugal-pump-iom.pdf |

Les images extraites de ces manuels (`data/images/MN*`, `data/images/f00637*`) ne sont pas versionnées non plus :
elles sont recréées à l'extraction.

## Utilisation

| Fichier | Rôle |
|---|---|
| `01_extraction.ipynb` | Extraction texte, tableaux, images |
| `02_indexation.ipynb` | Embeddings, CLIP, descriptions, PGVector |
| `03_rag_agent.ipynb` | RAG classique et agent LangChain |
| `test_extraction.py` | Contrôle de l'extraction sur tous les PDF de `data/pdf/` |
| `indexer_tout.py` | Indexation de tous les PDF de `data/pdf/` (ou de ceux donnés en argument) |
| `tests_questions.py` | 10 questions à l'agent réel et 2 recherches par image, résultats dans `docs/resultats_tests.json` |
| `scripts/captures.py` | Captures de l'application réelle (Playwright) dans `docs/captures/` |
| `app.py` | Interface : `uv run streamlit run app.py --server.port 8502` |

Code : `rag/extraction.py`, `rag/modeles.py`, `rag/indexation.py`, `rag/recherche.py`, `rag/agent.py`.

## Extraction des figures

**Objectif.** Extraire de chaque PDF les figures (images et dessins vectoriels) et les tableaux, chacun avec sa
légende, pour les indexer et les afficher dans les réponses.

**Travail fait** (`rag/extraction.py`) :
- figures vectorielles (schémas dessinés, sans image intégrée) découpées autour de leur légende ;
- légende la plus proche, au-dessus ou au-dessous, une seule par figure, partagée par des images côte à côte ;
- légendes reconnues sans tenir compte de la casse (`Figure`, `FIGURE`, `Fig.`, `FIG.`, `Table`, `TABLE`),
  en gardant le texte original ;
- figures prises à tort pour des tableaux, sommaires et faux tableaux écartés ;
- légende de secours tirée du titre de section quand une figure n'a pas de numéro :
  `Figure (sans numéro) – <titre>`, marquée `[légende auto]`.

**Fichiers** : `rag/extraction.py`, `test_extraction.py`.

**Commande** :

```bash
uv run python test_extraction.py
```

**Sortie** (avertissement `FutureWarning` de PyMuPDF retiré) :

```text
=== MN403.pdf : 20 pages, 2 tableaux, 3 figures ===
p.9   image    Figure 2-1  MN403_p9_fig1.png
p.10  image    Figure 2-2 AC Motor Connection Diagram  MN403_p10_fig1.png
p.13  tableau  Table 3-1 Recommended Lubricant Volume  
p.14  tableau  Table 3-2 Troubleshooting Chart  
p.15  image    Figure 3-1 Cross Section Diagram  MN403_p15_img1.png
Figures sans légende : 0 | légendes de secours : 0

=== MN408.pdf : 36 pages, 12 tableaux, 6 figures ===
p.7   tableau  (tableau sans légende)  
p.7   image    Figure 1-1 IEC Certified Product Markings  MN408_p7_fig1.png
p.8   image    Figure 1-2 Typical Speed vs Torque Curves  MN408_p8_fig1.png
p.9   tableau  Table 2-1 Enclosure Clearance  
p.10  image    Figure 2-1 6 & 8 Hole Motor Frame Mounting  MN408_p10_fig1.png
p.11  tableau  (tableau sans légende)  
p.12  image    Figure 2-2 Accessory Connections  MN408_p12_fig1.png
p.14  image    Figure (sans numéro) – Connection Diagrams  MN408_p14_img1.png  [légende auto]
p.15  image    Figure 2-3 Typical Motor Performance VS Voltage Variations  MN408_p15_fig1.png
p.22  tableau  Table 3-1 Relubrication Intervals *  
p.22  tableau  Table 3-2 Service Conditions  
p.22  tableau  Table 3-3 Relubrication Interval Multiplier  
p.23  tableau  Table 3-4 Bearings Sizes and Types  
p.24  tableau  Table 3-5 Lubrication Volume  
p.25  tableau  Table 3-6 Troubleshooting Chart  
p.26  tableau  Table 3-7 Winding RTDs − Temperature Limit In ºC (40 ºC Maximum Ambient)  
p.26  tableau  Table 3-8 Bearing RTDs − Temperature Limit In oC (40 ºC Maximum Ambient)  
p.30  tableau  Table 4-1 Table to Address Permissible Radial and Axial Shaft Loads  
Figures sans légende : 0 | légendes de secours : 1

=== MN414_0224.pdf : 16 pages, 1 tableaux, 7 figures ===
p.7   image    Figure 2-1  MN414_0224_p7_fig1.png
p.9   image    Figure 2-2 Thermal Protection Circuit  MN414_0224_p9_fig1.png
p.10  image    Figure 2-3 Moisture Sensing Circuit IMPORTANT: Failure to properly connect and use this leakage detector system voids motor warranty.  MN414_0224_p10_fig1.png
p.11  tableau  Table 2-1 Oil Amount by Frame Size  
p.12  image    Figure 3-1 Thermal Protection Circuit  MN414_0224_p12_img1.png
p.12  image    Figure 3-2 Receptacle notch for mating with the cable  MN414_0224_p12_img2.png
p.13  image    Figure 3-3 Cable receptacle  MN414_0224_p13_img1.png
p.13  image    Figure 3-4 Set screw, nut and cable  MN414_0224_p13_img2.png
Figures sans légende : 0 | légendes de secours : 0

=== f00637-frame-mounted-centrfugal-pump-iom.pdf : 32 pages, 1 tableaux, 25 figures ===
p.4   image    FIGURE 1  f00637-frame-mounted-centrfugal-pump-iom_p4_fig1.png
p.6   image    FIGURE 2: FOUNDATION  f00637-frame-mounted-centrfugal-pump-iom_p6_fig1.png
p.7   image    FIGURE 3  f00637-frame-mounted-centrfugal-pump-iom_p7_fig1.png
p.9   image    FIGURE 4  f00637-frame-mounted-centrfugal-pump-iom_p9_fig1.png
p.9   image    FIGURE 5  f00637-frame-mounted-centrfugal-pump-iom_p9_fig2.png
p.10  image    FIGURE 6  f00637-frame-mounted-centrfugal-pump-iom_p10_fig1.png
p.11  image    FIGURE 7  f00637-frame-mounted-centrfugal-pump-iom_p11_fig1.png
p.12  image    FIGURE 8  f00637-frame-mounted-centrfugal-pump-iom_p12_fig1.png
p.13  image    FIGURE 9  f00637-frame-mounted-centrfugal-pump-iom_p13_fig1.png
p.14  image    FIGURE 10  f00637-frame-mounted-centrfugal-pump-iom_p14_fig1.png
p.15  image    FIGURE 11  f00637-frame-mounted-centrfugal-pump-iom_p15_fig1.png
p.16  image    FIGURE 12: Electrical Motor  f00637-frame-mounted-centrfugal-pump-iom_p16_fig1.png
p.18  image    FIGURE 13  f00637-frame-mounted-centrfugal-pump-iom_p18_fig1.png
p.19  image    FIGURE 14  f00637-frame-mounted-centrfugal-pump-iom_p19_fig1.png
p.21  image    FIGURE 15  f00637-frame-mounted-centrfugal-pump-iom_p21_fig1.png
p.21  image    FIGURE 17  f00637-frame-mounted-centrfugal-pump-iom_p21_fig2.png
p.22  image    FIGURE 18  f00637-frame-mounted-centrfugal-pump-iom_p22_fig1.png
p.22  image    FIGURE 19  f00637-frame-mounted-centrfugal-pump-iom_p22_fig2.png
p.23  image    FIGURE 20  f00637-frame-mounted-centrfugal-pump-iom_p23_fig1.png
p.24  image    FIGURE 21  f00637-frame-mounted-centrfugal-pump-iom_p24_fig1.png
p.28  image    FIGURE 22  f00637-frame-mounted-centrfugal-pump-iom_p28_fig1.png
p.29  image    FIGURE 23  f00637-frame-mounted-centrfugal-pump-iom_p29_fig1.png
p.30  image    Figure (sans numéro) – Troubleshooting  f00637-frame-mounted-centrfugal-pump-iom_p30_img1.png  [légende auto]
p.30  image    Figure (sans numéro) – Troubleshooting  f00637-frame-mounted-centrfugal-pump-iom_p30_img2.png  [légende auto]
p.31  image    Figure (sans numéro) – Troubleshooting  f00637-frame-mounted-centrfugal-pump-iom_p31_img1.png  [légende auto]
p.32  tableau  (tableau sans légende)  
Figures sans légende : 0 | légendes de secours : 3

=== attention_is_all_you_need.pdf : 11 pages, 3 tableaux, 3 figures ===
p.3   image    Figure 1: The Transformer - model architecture.  attention_is_all_you_need_p3_img1.png
p.4   image    Figure 2: (left) Scaled Dot-Product Attention. (right) Multi-Head Attention consists of several attention layers running in parallel.  attention_is_all_you_need_p4_img1.png
p.4   image    Figure 2: (left) Scaled Dot-Product Attention. (right) Multi-Head Attention consists of several attention layers running in parallel.  attention_is_all_you_need_p4_img2.png
p.6   tableau  Table 1: Maximum path lengths, per-layer complexity and minimum number of sequential operations for different layer types. n is the sequence length, d is the representation dimension, k is the kernel size of convolutions and r the size of the neighborhood in restricted self-attention.  
p.8   tableau  Table 2: The Transformer achieves better BLEU scores than previous state-of-the-art models on the English-to-German and English-to-French newstest2014 tests at a fraction of the training cost.  
p.9   tableau  Table 3: Variations on the Transformer architecture. Unlisted values are identical to those of the base model. All metrics are on the English-to-German translation development set, newstest2013. Listed perplexities are per-wordpiece, according to our byte-pair encoding, and should not be compared to per-word perplexities.  
Figures sans légende : 0 | légendes de secours : 0
```

Bilan : 44 figures et 19 tableaux sur les 5 PDF, aucune figure sans légende, 4 légendes de secours.

## Plusieurs manuels

**Objectif.** Interroger plusieurs manuels dans le même index, ajouter un manuel sans effacer les autres, et
citer le manuel et la page dans chaque réponse.

**Travail fait** :
- `rag/indexation.py` : chaque ligne porte le nom du PDF (`source`). Réindexer un PDF remplace seulement ses
  lignes, dans la table du texte comme dans celle de CLIP ; la suppression n'a lieu qu'une fois tous les embeddings
  calculés. `vider_index()` existe toujours mais n'est plus appelé automatiquement.
- Descriptions d'images enregistrées au fur et à mesure dans `data/descriptions.json` (clé : nom du PNG + empreinte
  du fichier) et réutilisées : une indexation interrompue reprend sans redécrire les images.
- `indexer_tout.py` : indexe les PDF de `data/pdf/`, ignore ceux déjà indexés (`--forcer` pour les refaire,
  `--sans-description` pour ne pas décrire les images), affiche la durée par image et par PDF.
- `rag/recherche.py` et `rag/agent.py` : citation `[nom du manuel, p. N]` dans le contexte, la consigne et les
  sources ; les sources affichées viennent des métadonnées, pas du texte du LLM ; filtre facultatif sur un manuel.
- `app.py` : dans Paramètres, liste des manuels indexés avec leurs chiffres et choix entre « Tous les manuels » et
  un seul manuel ; « Ajouter un document » n'efface plus les autres ; la recherche par image suit le même filtre et
  affiche le nom du manuel. Les questions suggérées portent sur MN403.

**Fichiers** : `rag/indexation.py`, `rag/recherche.py`, `rag/agent.py`, `app.py`, `indexer_tout.py`,
`data/descriptions.json`.

**Commandes** :

```bash
uv run python indexer_tout.py                    # tous les PDF de data/pdf/
uv run python indexer_tout.py MN403.pdf          # un seul PDF
uv run python indexer_tout.py MN403.pdf --forcer # le réindexer
```

**Sortie** : test sur MN403 avec l'article Attention déjà indexé (journaux HTTP et de chargement de CLIP retirés).

Première indexation :

```text
[1/1] MN403.pdf
  MN403.pdf : extraction du texte, des tableaux et des images…
  Image 1/3 (p. 15) : décrite, 135.8 s
  Image 2/3 (p. 9) : décrite, 106.1 s
  Image 3/3 (p. 10) : décrite, 92.2 s
  Calcul des embeddings de 44 éléments…
  MN403.pdf indexé en 389.8 s : 39 passages, 2 tableaux, 3 images

Bilan (389.9 s au total) :
  MN403.pdf                                          39 passages, 2 tableaux, 3 images  (389.8 s)
```

Deuxième lancement, sans option :

```text
[1/1] MN403.pdf
  déjà indexé {'texte': 39, 'image': 3, 'tableau': 2, 'clip': 3} : ignoré (--forcer pour le refaire)

Bilan (0.0 s au total) :
  MN403.pdf                                          ignoré
```

Avec `--forcer` (descriptions reprises de `data/descriptions.json`) :

```text
[1/1] MN403.pdf
  MN403.pdf : extraction du texte, des tableaux et des images…
  Image 1/3 (p. 15) : déjà décrite, 14.0 s
  Image 2/3 (p. 9) : déjà décrite, 0.2 s
  Image 3/3 (p. 10) : déjà décrite, 0.2 s
  Calcul des embeddings de 44 éléments…
  MN403.pdf indexé en 63.8 s : 39 passages, 2 tableaux, 3 images (47 anciennes lignes remplacées)

Bilan (63.8 s au total) :
  MN403.pdf                                          39 passages, 2 tableaux, 3 images  (63.8 s)
```

Contenu de l'index après les deux indexations, mesuré dans PGVector au moment de ce test (avant l'indexation
des autres manuels) :

| Manuel | Passages | Tableaux | Images | Images CLIP |
|---|---|---|---|---|
| MN403.pdf | 39 | 2 | 3 | 3 |
| attention_is_all_you_need.pdf | 23 | 3 | 3 | 3 |

73 lignes dans la table du texte, 6 dans celle de CLIP, aucun doublon. Le temps de l'image 1 comprend le
chargement de CLIP. Une image se décrit en 92 à 136 s avec `qwen3-vl:2b-instruct` sur cette machine.

## Résultats de l'étape 1

### Indexation des 5 PDF

| PDF | Pages | Passages | Tableaux | Figures |
|---|---|---|---|---|
| MN403 | 20 | 39 | 2 | 3 |
| MN408 | 36 | 61 | 12 | 6 |
| MN414_0224 | 16 | 27 | 1 | 7 |
| f00637 | 32 | 47 | 1 | 25 |
| attention_is_all_you_need | 11 | 23 | 3 | 3 |
| **Total** | **115** | **197** | **19** | **44** |

Durées sur CPU : 3 585 s pour MN408, MN414 et f00637 (38 images décrites) ; 389,8 s pour MN403 (3 images) ;
1 662 s pour l'article Attention lors de la première version du projet.

### Tests de l'agent

`uv run python tests_questions.py` : 10 questions posées à l'agent réel (vrai index, vrai modèle, tous les manuels),
réponses attendues relevées dans les PDF avant les tests. Détail complet : [`docs/resultats_tests.json`](docs/resultats_tests.json).

| # | Question (manuel) | Attendu | Obtenu | Verdict | Durée |
|---|---|---|---|---|---|
| 1 | Graisse, moteur 254-286 (MN403) | 1.0 cu. in. [MN403, p. 13] | « 1.4 gallons » [MN408, p. 23] | faux | 176 s |
| 2 | Graissage du seal carrier (MN403) | 6 mois [MN403, p. 14] | 6 mois [MN403, p. 14] | juste | 47 s |
| 3 | Profondeur maximale d'immersion (MN403) | 30 pieds [MN403, p. 9 ou 13] | « Je ne trouve pas » | faux | 39 s |
| 4 | Fréquence d'inspection (MN408) | 500 h ou 3 mois [MN408, p. 21] | 500 h ou 3 mois [MN408, p. 21] | juste | 49 s |
| 5 | Dégagement d'entrée d'air, 250-449T (MN408, tableau) | 4" (100 mm) [MN408, p. 9] | 4" (100 mm) [MN408, p. 9] | juste | 97 s |
| 6 | Huile, carcasse 210TY (MN414, tableau) | 2,0 à 2,5 quarts [MN414_0224, p. 11] | 2,0 à 2,5 « gallons » | partiel | 136 s |
| 7 | Pompe non amorcée (f00637, tableau de dépannage) | Réamorcer, vérifier l'aspiration [p. 30-31] | Procédure générique, p. 17-19 | faux | 153 s |
| 8 | Schéma de la fondation (f00637, figure) | Figure 2 affichée [p. 6] | Figure 2 [p. 6] affichée | juste | 110 s |
| 9 | Couches de l'encodeur (Attention) | 6 [p. 3] | 6 [p. 3] | juste | 85 s |
| 10 | Pneus de chariot élévateur (hors manuels) | « Je ne trouve pas » | « Je ne trouve pas » | juste | 65 s |

Bilan : 6 justes, 1 partiel, 3 faux. Le verdict calculé par le script donnait la question 6 juste ; à la relecture,
l'unité est fausse. Causes des erreurs : recherche (questions 1 et 3 : le bon extrait n'arrive pas parmi ceux
transmis au modèle), tableau de dépannage indexé seulement comme image (question 7), modèle (question 6). Le détail
et les trois passages de test sont dans la [note technique](NOTE_TECHNIQUE.md).

Recherche par image avec 2 figures modifiées (pas les PNG de l'index) : la figure d'origine arrive en premier dans
les deux cas (MN408 Figure 2-2 recadrée : ressemblance 0,819 ; f00637 Figure 12 réduite à 50 % en JPEG : 0,951).

### Captures

Captures de l'application réelle avec `uv run python scripts/captures.py` (réponses réelles de l'agent).

![Question de maintenance](docs/captures/04_question_reponse.png)

*Question de maintenance sur MN408 : réponse juste (500 h ou 3 mois), en 95 s. Le texte cite [MN408, p. 25] alors que la
bonne page est la p. 21, présente dans les sources affichées sous la réponse.*

![Réponse avec figure](docs/captures/05_figure.png)

*« Montre-moi le schéma de la fondation de la pompe » : la Figure 2 Foundation [f00637, p. 6] est affichée en premier,
suivie de figures moins pertinentes.*

![Recherche par image](docs/captures/06_recherche_image.png)

*Recherche par image avec la Figure 2-2 de MN408 recadrée : la figure d'origine arrive en premier (85 %).*

![Paramètres](docs/captures/07_parametres.png)

*Paramètres : manuels indexés (5, liste déroulante) avec leurs chiffres, choix du manuel interrogé et du mode de réponse.*

## Livrer la base vectorielle

La base complète des 5 manuels est remise séparément : elle n'est pas versionnée, car elle contient le texte complet
des manuels. Elle a été exportée ainsi :

```bash
docker exec rag-pgvector pg_dump -U rag -d ragdb -f /tmp/ragdb_manuels.sql
docker cp rag-pgvector:/tmp/ragdb_manuels.sql .cache/ragdb_manuels.sql
```

Restaurer : `docker exec -i rag-pgvector psql -U rag -d ragdb < ragdb_manuels.sql`

Le fichier versionné `data/ragdb_dump.sql` ne contient que l'article Attention.

## Note technique

Voir [`NOTE_TECHNIQUE.md`](NOTE_TECHNIQUE.md) : choix, outils, limites, exemples et améliorations.
