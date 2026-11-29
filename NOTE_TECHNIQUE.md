# Note technique — MaintiDoc, partie 1 : RAG agentique multimodal

## 1. Objectif

Répondre à des questions techniques sur un document PDF en exploitant le texte, les tableaux et les figures, avec des
réponses fondées sur le document et des références de pages vérifiables. Une photo peut être jointe : elle est
comparée aux figures du document. Document de test : *Attention Is All You Need* (11 pages), recommandé par l'énoncé.

## 2. Chaîne de traitement

| Étape | Fichier | Traitement |
|---|---|---|
| Extraction | `rag/extraction.py` | Texte par page (`PyMuPDFReader` de LlamaIndex) ; tableaux (`find_tables` de PyMuPDF) en Markdown, séparés du texte ; images découpées à 150 dpi avec leur légende |
| Indexation | `rag/indexation.py` | Texte découpé (`SentenceSplitter`, 512 tokens, chevauchement 64) ; description de chaque image par `qwen3-vl` ; embeddings `nomic-embed-text` (768 dim.) ; vecteurs CLIP ViT-B-32 (512 dim.) ; stockage PGVector |
| Recherche | `rag/recherche.py` | Similarité cosinus, filtre par type (texte, tableau, image) ; CLIP pour chercher une figure par texte ou par photo |
| Réponse | `rag/agent.py` | RAG classique et agent LangChain (3 outils, mémoire par conversation) ; question traduite en anglais pour la recherche ; consigne de citer `[p. N]` et de ne pas inventer |
| Interface | `app.py` | Conversations, suggestions, photo jointe, réponses avec pages, sources et figures ; paramètres (mode, statistiques, ajout de document) |

Base vectorielle (PostgreSQL + PGVector) : table `data_chunks` (texte, tableaux, descriptions) et table
`data_images_clip` (vecteurs CLIP). Métadonnées : `type`, `source`, `page`, `legende`, `chemin_image`, `description`.
Sauvegarde livrée : `data/ragdb_dump.sql`.

## 3. Résultats de l'indexation

| Élément | Nombre |
|---|---|
| Pages | 11 |
| Passages de texte | 23 |
| Tableaux | 3 (Tables 1, 2 et 3) |
| Figures | 3 (Figure 1, Figure 2 gauche et droite) |
| Durée totale (CPU, sans GPU) | 1 662 s, dont environ 12 min pour les descriptions d'images |

Recherche CLIP « diagram of the Transformer encoder and decoder architecture » : Figure 1 en premier (score 0,285).
Recherche « BLEU score English to German » dans les tableaux : Table 2 en premier (score 0,554).

## 4. Exemples de questions-réponses

| Question | Réponse obtenue | Pages | Correcte ? |
|---|---|---|---|
| Combien de couches comporte l'encodeur du Transformer ? | 6 couches | p. 3 | Oui |
| Quel score BLEU obtient le Transformer (big) en anglais-allemand ? | 28,4 | p. 9 (attendu p. 8) | Oui, citation imprécise |
| Montre-moi le schéma de l'architecture du Transformer. | Figure 1, p. 3, avec l'image | p. 3 | Oui, explication approximative |
| Et combien de têtes d'attention utilise le modèle de base ? (suivi) | 8 têtes | p. 5 | Oui |
| Photo de la Figure 2 : « Que représente ce schéma ? » | Figure 1 (avant correction) | p. 3 | Non, corrigé ensuite (voir 6) |
| Quelle est l'accuracy de GPT-4 sur MMLU ? (hors document) | « Je ne trouve pas cette information dans le document » | — | Oui, pas d'invention |

Temps de réponse sur CPU : 20 s à 170 s selon la question (plusieurs appels au modèle).

## 5. Limites observées

- **Appel des outils** : `qwen3-vl:2b` n'appelle presque jamais les outils de l'agent ; le repli vers le RAG classique
  répond à leur place. Le comportement agentique dépend donc de la taille du modèle.
- **Descriptions d'images** : le modèle vision de 2 milliards de paramètres décrit les schémas de façon vague et
  répétitive (par exemple « deux blocs de trois étapes » pour la Figure 1).
- **Langue** : le document est en anglais et les questions en français ; sans traduction de la requête, la recherche
  trouvait le mauvais passage (« 2 couches » au lieu de 6).
- **Contexte** : avec la fenêtre par défaut d'Ollama (4 096 tokens), les grands tableaux faisaient échouer la requête.
- **Vitesse** : sans GPU, l'indexation prend près de 30 minutes et chaque réponse de 20 s à 3 min.
- **Citations** : la page citée peut être celle d'un extrait voisin (BLEU cité p. 9 au lieu de p. 8).

## 6. Corrections apportées

| Problème | Correction |
|---|---|
| Mauvais passage retrouvé (question en français) | Traduction de la requête en anglais avant la recherche |
| `prompt is longer than the context` | `num_ctx=8192` et extraits limités à 1 200 caractères |
| Phrases répétées | `repeat_penalty=1.15` |
| Image non affichée quand le RAG classique répond | Figures retrouvées dans les sources, ou figure la plus proche avec CLIP pour une question visuelle |
| Photo associée à la mauvaise figure | La figure reconnue par CLIP est placée en tête du contexte |
| `PermissionError` sous Windows | Dossier temporaire dans le projet (`.cache/tmp`) |

## 7. Améliorations possibles

- Modèle plus grand ou fine-tuné sur des documents de maintenance (partie 2 du projet), pour un vrai appel d'outils.
- GPU pour l'indexation et les réponses.
- Recherche hybride (mots-clés + vecteurs) et reranking pour des citations plus précises.
- Plusieurs documents dans l'index, avec le nom du document dans chaque citation.
- Mémoire persistante (PostgreSQL) et jeu de questions-réponses pour une évaluation automatique.
- Document réel de maintenance (manuel de machine) à la place de l'article.
