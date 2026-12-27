"""Serveur MCP MaintiDoc (SDK MCP Python, transport streamable HTTP sur 127.0.0.1). Trois outils, pas un de plus :

  get_equipment_history(equipment_id)                               interventions passées
  get_open_tickets(equipment_id)                                    tickets ouverts ou en cours
  create_ticket(equipment_id, title, description, approval_token)   ticket approuvé, idempotent

Sécurité :
- identité : jeton JWT de l'API dans l'en-tête « Authorization: Bearer », vérifié à chaque requête HTTP par le SDK
  (VerificateurJWT) puis de nouveau dans chaque outil ; jamais un paramètre d'outil. Sans jeton valide : 401 ;
- accès : condition SQL sur le groupe de l'équipement ; interdit = inexistant (même message) ;
- création : jeton d'approbation créé par l'API (api/approbation.py), vérifié ici (mcp_maintenance/approbation.py),
  lié à l'utilisateur, à l'équipement, au titre et à la description exacts ; identifiant unique en base ;
- entrées contrôlées, SQL paramétré, délai maximal, erreurs sans détail interne ; le journal ne contient ni jeton,
  ni titre, ni description.
"""
import logging
import re
import time
import unicodedata

import anyio
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from api.securite import Authentification, AuthentificationRefusee
from mcp_maintenance import approbation
from mcp_maintenance.base import Base
from mcp_maintenance.reglages import HOTE, HOTES_AUTORISES

journal = logging.getLogger("mcp_maintenance")

EQUIPEMENT = re.compile(r"(?:MOTEUR|POMPE)-\d{3}")
TITRE_MIN, TITRE_MAX = 5, 120
DESCRIPTION_MIN, DESCRIPTION_MAX = 10, 2000

INTROUVABLE = "Équipement introuvable."            # inexistant ou interdit : le même message
IDENTIFIANT_INVALIDE = "Identifiant d'équipement invalide (format attendu : MOTEUR-001 ou POMPE-001)."
NON_AUTHENTIFIE = "Authentification refusée."
APPROBATION_REFUSEE = "Approbation refusée : le jeton est absent, expiré, modifié ou ne correspond pas à ce ticket."
ERREUR_INTERNE = "Erreur interne : réessayez plus tard."
DELAI_DEPASSE = "Délai dépassé : réessayez plus tard."


class VerificateurJWT:
    """TokenVerifier du SDK : le jeton de connexion de l'API (signature, expiration, émetteur, compte, profil)."""

    def __init__(self, authentification):
        self.authentification = authentification

    def utilisateur(self, jeton):
        return self.authentification.verifier(jeton)

    async def verify_token(self, token):
        try:
            u = self.utilisateur(token)
        except AuthentificationRefusee:
            return None
        return AccessToken(token=token, client_id=u.identifiant, subject=u.identifiant, scopes=[],
                           expires_at=u.expiration, claims={"profil": u.profil})


def _texte(valeur, nom, minimum, maximum, lignes=False):
    if not isinstance(valeur, str):
        raise ToolError(f"{nom} : texte attendu.")
    # le texte n'est jamais modifié (ni espaces, ni normalisation) : il est lié au jeton d'approbation
    if not minimum <= len(valeur) <= maximum or not valeur.strip():
        raise ToolError(f"{nom} : de {minimum} à {maximum} caractères.")
    autorises = "\n\t" if lignes else ""
    if any(unicodedata.category(c) == "Cc" and c not in autorises for c in valeur):
        raise ToolError(f"{nom} : caractères de contrôle refusés.")
    return valeur


def _equipement(equipment_id):
    if not isinstance(equipment_id, str) or not EQUIPEMENT.fullmatch(equipment_id):
        raise ToolError(IDENTIFIANT_INVALIDE)
    return equipment_id


def _date(valeur):
    return valeur.isoformat() if hasattr(valeur, "isoformat") else valeur


def _securite_transport():
    """Protection contre le rebinding DNS : en-tête Host limité à 127.0.0.1 et localhost, plus les noms donnés
    pour Docker (« mcp:8765 »). None sur 127.0.0.1 sans autre nom : réglage par défaut du SDK (le même)."""
    if HOTE == "127.0.0.1" and not HOTES_AUTORISES:
        return None
    from mcp.server.transport_security import TransportSecuritySettings
    hotes = ["127.0.0.1:*", "localhost:*", *HOTES_AUTORISES]
    return TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hotes,
                                     allowed_origins=[f"http://{h}" for h in hotes])


def creer_serveur(reglages):
    """FastMCP configuré : authentification, trois outils, délais."""
    verificateur = VerificateurJWT(Authentification(reglages.api))
    base = Base(reglages.schema, reglages.delai_sql_ms)
    adresse = f"http://{HOTE}:{reglages.port}"
    serveur = FastMCP(
        "maintidoc-maintenance",
        instructions="Données FICTIVES de maintenance MaintiDoc : historique, tickets ouverts, création d'un ticket "
                     "approuvé par l'utilisateur dans l'API (jeton d'approbation).",
        host=HOTE, port=reglages.port, stateless_http=True, json_response=True, log_level="WARNING",
        token_verifier=verificateur, transport_security=_securite_transport(),
        auth=AuthSettings(issuer_url="http://127.0.0.1:8000", resource_server_url=f"{adresse}/mcp",
                          validate_token_resource=False))

    def utilisateur():
        """Identité de CET appel : le jeton de l'en-tête, vérifié encore (il peut avoir expiré depuis)."""
        acces = get_access_token()
        if acces is None:
            raise ToolError(NON_AUTHENTIFIE)
        try:
            return verificateur.utilisateur(acces.token)
        except AuthentificationRefusee:
            raise ToolError(NON_AUTHENTIFIE) from None

    async def executer(outil, equipment_id, travail):
        """Délai maximal, journal sans contenu, toute erreur imprévue remplacée par un message générique."""
        debut, qui, issue = time.monotonic(), "?", "erreur"
        try:
            u = utilisateur()
            qui = u.identifiant
            with anyio.fail_after(reglages.delai_s):
                resultat = await anyio.to_thread.run_sync(travail, u)
            issue = resultat.pop("_issue", "ok")
            return resultat
        except ToolError as erreur:
            issue = "introuvable" if str(erreur) == INTROUVABLE else "refus"
            raise
        except TimeoutError:
            issue = "délai"
            raise ToolError(DELAI_DEPASSE) from None
        except Exception as erreur:                     # base indisponible, bogue : rien de l'erreur au client
            journal.error("outil=%s erreur=%s", outil, type(erreur).__name__)
            raise ToolError(ERREUR_INTERNE) from None
        finally:
            journal.info("outil=%s utilisateur=%s equipement=%s issue=%s duree_ms=%d", outil, qui,
                         equipment_id if isinstance(equipment_id, str) and EQUIPEMENT.fullmatch(equipment_id) else "?",
                         issue, 1000 * (time.monotonic() - debut))

    @serveur.tool()
    async def get_equipment_history(equipment_id: str) -> dict:
        """Historique des interventions d'un équipement (données fictives), de la plus récente à la plus ancienne.
        equipment_id : MOTEUR-001 … ou POMPE-001 …"""
        equipment_id = _equipement(equipment_id)

        def travail(u):
            equipement, lignes = base.historique(equipment_id, u.profil)
            if equipement is None:
                raise ToolError(INTROUVABLE)
            return {"equipement": {k: _date(v) for k, v in equipement.items()},
                    "interventions": [{**l, "date_intervention": _date(l["date_intervention"]),
                                       "duree_h": float(l["duree_h"])} for l in lignes],
                    "donnees": "fictives"}
        return await executer("get_equipment_history", equipment_id, travail)

    @serveur.tool()
    async def get_open_tickets(equipment_id: str) -> dict:
        """Tickets ouverts ou en cours d'un équipement (données fictives)."""
        equipment_id = _equipement(equipment_id)

        def travail(u):
            equipement, lignes = base.tickets_ouverts(equipment_id, u.profil)
            if equipement is None:
                raise ToolError(INTROUVABLE)
            return {"equipment_id": equipment_id,
                    "tickets": [{**l, "cree_le": _date(l["cree_le"])} for l in lignes], "donnees": "fictives"}
        return await executer("get_open_tickets", equipment_id, travail)

    @serveur.tool()
    async def create_ticket(equipment_id: str, title: str, description: str, approval_token: str) -> dict:
        """Crée un ticket approuvé par l'utilisateur. approval_token vient de l'API après validation humaine ; il
        n'est valable que pour cet utilisateur, cet équipement, ce titre et cette description exacts. Le même jeton
        envoyé deux fois renvoie le même ticket."""
        equipment_id = _equipement(equipment_id)
        titre = _texte(title, "title", TITRE_MIN, TITRE_MAX)
        texte = _texte(description, "description", DESCRIPTION_MIN, DESCRIPTION_MAX, lignes=True)

        def travail(u):
            try:
                approval_id = approbation.verifier(approval_token, reglages.secret_approbation, u.identifiant,
                                                   equipment_id, titre, texte)
            except approbation.ApprobationRefusee:
                raise ToolError(APPROBATION_REFUSEE) from None
            ticket, cree = base.creer_ticket(equipment_id, u.profil, u.identifiant, titre, texte, approval_id)
            if ticket is None:
                raise ToolError(INTROUVABLE)
            return {"ticket_id": ticket["ticket_id"], "statut": ticket["statut"], "cree_le": _date(ticket["cree_le"]),
                    "deja_cree": not cree, "equipment_id": equipment_id, "_issue": "créé" if cree else "déjà créé"}
        return await executer("create_ticket", equipment_id, travail)

    return serveur
