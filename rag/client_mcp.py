"""Client MCP du graphe (livrable L3.3) : appelle le serveur mcp_maintenance avec l'identité de l'utilisateur connecté.

- L'identité est le jeton de connexion de l'API de CET utilisateur, transmis par le code du graphe (contexte
  d'exécution, jamais l'état enregistré) dans l'en-tête Authorization. Le modèle ne choisit ni l'outil, ni
  l'équipement, ni l'identité : le graphe décide par le code.
- Au plus LIMITE appels par demande (compteur du client) ; délai maximal par appel.
- Serveur arrêté ou injoignable : McpIndisponible (le graphe répond avec les manuels et dit que l'historique est
  indisponible). Refus du serveur (équipement introuvable, approbation refusée) : McpRefus avec son message.
- Ce que renvoie le serveur est une DONNÉE : il n'est jamais donné au modèle ni suivi comme une consigne.
"""
import json
import os

import anyio
import httpx

LIMITE = 3
DELAI_S = 15.0


class McpIndisponible(Exception):
    pass


class McpRefus(Exception):
    pass


class LimiteMcp(Exception):
    pass


def url_par_defaut():
    return os.getenv("MAINTIDOC_MCP_URL") or f"http://127.0.0.1:{os.getenv('MAINTIDOC_MCP_PORT', '8765')}/mcp"


class ClientMCP:
    """Un client par demande : le jeton de l'utilisateur et le compteur d'appels ne sont pas partagés."""

    def __init__(self, jeton, url=None, limite=LIMITE, delai_s=DELAI_S):
        self._jeton, self.url, self.limite, self.delai_s = jeton, url or url_par_defaut(), limite, delai_s
        self.appels = []                              # (outil, issue) : pour la trace, sans contenu

    def __repr__(self):                               # le jeton n'apparaît jamais dans une trace
        return f"ClientMCP(url={self.url!r}, appels={len(self.appels)})"

    async def _appeler(self, outil, arguments):
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client
        entetes = {"Authorization": f"Bearer {self._jeton}"}
        async with httpx.AsyncClient(headers=entetes, timeout=self.delai_s) as client:
            async with streamable_http_client(self.url, http_client=client) as (lecture, ecriture, _):
                async with ClientSession(lecture, ecriture) as session:
                    await session.initialize()
                    return await session.call_tool(outil, arguments)

    def appeler(self, outil, **arguments):
        """Résultat structuré de l'outil ; McpIndisponible, McpRefus ou LimiteMcp sinon."""
        if len(self.appels) >= self.limite:
            raise LimiteMcp(f"limite de {self.limite} appels MCP atteinte")
        if not self._jeton:
            self.appels.append((outil, "sans identité"))
            raise McpIndisponible("aucune identité pour le serveur MCP")
        try:
            resultat = anyio.run(self._appeler, outil, arguments)     # délai : celui du client httpx
        except BaseException as erreur:               # connexion refusée, 401, délai : rien du détail
            if isinstance(erreur, (KeyboardInterrupt, SystemExit)):
                raise
            self.appels.append((outil, "indisponible"))
            raise McpIndisponible(type(erreur).__name__) from None
        if resultat.isError:
            self.appels.append((outil, "refus"))
            raise McpRefus(resultat.content[0].text.split(": ", 1)[-1] if resultat.content else "refus")
        self.appels.append((outil, "ok"))
        if resultat.structuredContent:
            return resultat.structuredContent
        try:                                          # « -> dict » sans schéma de sortie : le JSON est dans le texte
            contenu = json.loads(resultat.content[0].text) if resultat.content else {}
        except (AttributeError, ValueError):
            contenu = None
        if not isinstance(contenu, dict):
            raise McpRefus("réponse du serveur illisible")
        return contenu

