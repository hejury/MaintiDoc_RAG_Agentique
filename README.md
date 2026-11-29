# MaintiDoc — Partie 1 : RAG agentique multimodal

Assistant documentaire destiné aux techniciens de maintenance. Cette première partie construit un RAG agentique
multimodal : il exploite le **texte**, les **tableaux** et les **images** d'un PDF, répond avec des **références de
pages**, et peut recevoir une **photo** à comparer aux figures du document.

Document de départ (recommandé par l'énoncé) : *Attention Is All You Need* (`data/pdf/`).

## Architecture

```
PDF ──► Extraction (LlamaIndex + PyMuPDF)
          ├─ texte    ──► chunks (SentenceSplitter) ──┐
          ├─ tableaux ──► Markdown ───────────────────┼─► nomic-embed-text ─► PGVector « chunks » (768)
          └─ images   ──► description qwen3-vl ───────┘
                      └──► CLIP ViT-B-32 ───────────────────────────────────► PGVector « images_clip » (512)

Question (+ photo) ──► Agent LangChain ──► outils : chercher_passages / chercher_tableaux / chercher_figures
                                     └──► qwen3-vl (Ollama) ──► réponse sourcée [p. N] + figures
```

| Rôle | Outil |
|---|---|
| Extraction PDF | LlamaIndex (`PyMuPDFReader`) + PyMuPDF (images, tableaux) |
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
```

## Utilisation

| Fichier | Étape |
|---|---|
| `01_extraction.ipynb` | Étape 2 — extraction texte, tableaux, images |
| `02_indexation.ipynb` | Étape 3 — embeddings, CLIP, descriptions, PGVector |
| `03_rag_agent.ipynb` | Étape 4 — RAG classique et agent LangChain |
| `app.py` | Étape 5 — interface : `uv run streamlit run app.py --server.port 8502` |

Code : `rag/extraction.py`, `rag/modeles.py`, `rag/indexation.py`, `rag/recherche.py`, `rag/agent.py`.

## Livrer la base vectorielle

```bash
docker exec rag-pgvector pg_dump -U rag ragdb > data/ragdb_dump.sql
```

Restaurer : `docker exec -i rag-pgvector psql -U rag -d ragdb < data/ragdb_dump.sql`

## Note technique

Voir [`NOTE_TECHNIQUE.md`](NOTE_TECHNIQUE.md) : choix, outils, limites, exemples et améliorations.
