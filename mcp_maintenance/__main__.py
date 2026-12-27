"""uv run python -m mcp_maintenance  →  serveur MCP sur http://127.0.0.1:<MAINTIDOC_MCP_PORT>/mcp (8765 par défaut).

Processus séparé de l'API. Le démarrage échoue si un réglage manque (voir .env.example et docs/mcp.md)."""
import logging
import sys

import uvicorn

from api.reglages import ConfigurationInvalide
from mcp_maintenance.reglages import HOTE, charger
from mcp_maintenance.serveur import creer_serveur


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    for bavard in ("mcp", "httpx", "uvicorn.access"):           # aucun corps de requête dans le journal
        logging.getLogger(bavard).setLevel(logging.WARNING)
    try:
        reglages = charger()
    except ConfigurationInvalide as erreur:
        print(f"Démarrage impossible : {erreur}", file=sys.stderr)
        sys.exit(1)
    app = creer_serveur(reglages).streamable_http_app()
    logging.getLogger("mcp_maintenance").info("serveur MCP sur http://%s:%d/mcp (schéma %s)", HOTE, reglages.port,
                                              reglages.schema)
    uvicorn.run(app, host=HOTE, port=reglages.port, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
