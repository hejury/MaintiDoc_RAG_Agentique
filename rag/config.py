"""Paramètres du projet, lus depuis le fichier .env."""
import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parent.parent
load_dotenv(RACINE / ".env")

# Dossier temporaire et cache du tokenizer dans le projet : évite un PermissionError
# quand le dossier TEMP de Windows n'est pas accessible en écriture.
CACHE = RACINE / ".cache"
(CACHE / "tmp").mkdir(parents=True, exist_ok=True)
os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(CACHE / "tiktoken"))
tempfile.tempdir = str(CACHE / "tmp")

PG_HOST = os.getenv("PG_HOST", "127.0.0.1")
PG_PORT = int(os.getenv("PG_PORT", "5433"))
PG_USER = os.getenv("PG_USER", "rag")
PG_PASSWORD = os.getenv("PG_PASSWORD", "rag")
PG_DB = os.getenv("PG_DB", "ragdb")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
LLM = os.getenv("OLLAMA_LLM", "qwen3-vl:2b-instruct")
EMBED = os.getenv("OLLAMA_EMBED", "nomic-embed-text")
EMBED_DIM = 768                 # dimension des vecteurs de nomic-embed-text
CLIP_DIM = 512                  # dimension des vecteurs CLIP ViT-B-32

TABLE_CHUNKS = "chunks"         # texte, tableaux et descriptions d'images
TABLE_CLIP = "images_clip"      # vecteurs CLIP des images

DOSSIER_PDF = RACINE / "data" / "pdf"
DOSSIER_IMAGES = RACINE / "data" / "images"
