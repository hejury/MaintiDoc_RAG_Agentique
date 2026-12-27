"""uv run python -m api  →  API sur http://127.0.0.1:8000 (documentation : http://127.0.0.1:8000/docs).

Le démarrage échoue si MAINTIDOC_JWT_SECRET manque (voir .env.example)."""
import logging
import os
import sys

import uvicorn

from api.main import creer_app
from api.reglages import ConfigurationInvalide

# 127.0.0.1 : jamais exposée au réseau. Dans Docker Compose, 0.0.0.0 dans le conteneur, port publié sur
# 127.0.0.1 de la machine seulement (docker-compose.yml).
HOTE = os.getenv("MAINTIDOC_API_HOTE", "127.0.0.1")
PORT = int(os.getenv("MAINTIDOC_API_PORT", "8000"))


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    try:
        app = creer_app()
    except ConfigurationInvalide as erreur:
        print(f"Démarrage impossible : {erreur}", file=sys.stderr)
        sys.exit(1)
    # Journal d'accès d'uvicorn désactivé : le journal de l'API (route, code, durée, identifiant) le remplace
    uvicorn.run(app, host=HOTE, port=PORT, access_log=False, log_level="info")


if __name__ == "__main__":
    main()
