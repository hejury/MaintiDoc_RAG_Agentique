"""Tests des droits d'accès : base PGVector (docker compose) et Ollama (embeddings) doivent tourner."""
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))


@pytest.fixture(scope="session", autouse=True)
def base_disponible():
    from sqlalchemy import text
    from rag.indexation import _moteur
    try:
        with _moteur().connect() as connexion:
            connexion.execute(text("SELECT 1"))
    except Exception as erreur:                       # base arrêtée : on le dit au lieu d'échouer partout
        pytest.exit(f"Base PGVector indisponible : {erreur}", returncode=2)
