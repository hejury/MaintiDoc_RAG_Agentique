"""Paramètres du projet, lus depuis le fichier .env."""
import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parent.parent
load_dotenv(RACINE / ".env")

# Dossier temporaire dans le projet : évite un PermissionError
# quand le dossier TEMP de Windows n'est pas accessible en écriture.
CACHE = RACINE / ".cache"
(CACHE / "tmp").mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(CACHE / "tmp")

# Données NLTK du découpage en phrases (SentenceSplitter). uv installe celles de LlamaIndex en
# liens durs, et NLTK >= 3.10 refuse de lire un fichier lié plusieurs fois (PermissionError).
# On en garde donc une copie ordinaire dans .cache ; LlamaIndex lit NLTK_DATA au premier découpage.
NLTK_DATA = CACHE / "nltk_data"
if "NLTK_DATA" not in os.environ:
    if not NLTK_DATA.exists():
        import importlib.util
        import shutil
        spec = importlib.util.find_spec("llama_index.core")
        source = Path(spec.origin).parent / "_static" / "nltk_cache" if spec and spec.origin else None
        if source and source.exists():
            shutil.copytree(source, NLTK_DATA, ignore=shutil.ignore_patterns(".gitignore"))
    os.environ["NLTK_DATA"] = str(NLTK_DATA)

PG_HOST = os.getenv("PG_HOST", "127.0.0.1")
PG_PORT = int(os.getenv("PG_PORT", "5434"))
PG_USER = os.getenv("PG_USER", "rag")
PG_PASSWORD = os.getenv("PG_PASSWORD", "rag")
PG_DB = os.getenv("PG_DB", "ragdb")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
LLM = os.getenv("OLLAMA_LLM", "qwen3-vl:2b-instruct")                 # modèle de vision (descriptions d'images)
LLM_TEXTE = os.getenv("OLLAMA_LLM_TEXTE", LLM)                       # modèle qui rédige les réponses
# Durée pendant laquelle Ollama garde les modèles en mémoire après un appel (défaut d'Ollama : 5 min).
# Plus longue : pas de rechargement (~10 s) entre deux questions espacées ; « 0 » libère tout de suite.
OLLAMA_KEEP_ALIVE = os.getenv("MAINTIDOC_OLLAMA_KEEP_ALIVE", "30m")
EMBED = os.getenv("OLLAMA_EMBED", "nomic-embed-text")
EMBED_DIM = 768                 # dimension des vecteurs de nomic-embed-text
CLIP_DIM = 512                  # dimension des vecteurs CLIP ViT-B-32

TABLE_CHUNKS = "chunks"         # texte, tableaux et descriptions d'images
TABLE_CLIP = "images_clip"      # vecteurs CLIP des images

DOSSIER_PDF = RACINE / "data" / "pdf"
DOSSIER_IMAGES = RACINE / "data" / "images"

# Reranker (rag/reranker.py) : aucun, origine ou adapte. Le modèle adapté est dézippé dans .cache/reranker/.
RERANKER = os.getenv("MAINTIDOC_RERANKER", "adapte")
RERANKER_DOSSIER = Path(os.getenv("MAINTIDOC_RERANKER_DOSSIER", str(CACHE / "reranker")))
