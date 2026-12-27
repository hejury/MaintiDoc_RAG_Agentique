"""Serveur MCP de démonstration (mcp_maintenance/, livrable L3.2), avec un vrai client MCP (SDK Python, streamable
HTTP) contre le vrai serveur lancé dans un processus séparé.

Les tests utilisent un schéma à part (maintenance_test), recréé avec les mêmes données fictives puis supprimé : aucun
ticket n'est laissé dans le schéma de démonstration « maintenance » (vérifié à la fin). Secrets générés pour la
session (conftest.env_test), jamais ceux de .env.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import anyio
import httpx
import pytest
from sqlalchemy import text

from conftest import RACINE, SECRET_APPROBATION_TEST, env_test

SCHEMA_TEST = "maintenance_test"
SECRET_APPROBATION = SECRET_APPROBATION_TEST


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def tickets_demo():
    """Nombre de tickets du schéma de démonstration (None s'il n'existe pas)."""
    from mcp_maintenance.base import moteur
    with moteur().connect() as c:
        if not c.execute(text("SELECT 1 FROM information_schema.schemata WHERE schema_name = 'maintenance'")).first():
            return None
        return c.execute(text("SELECT count(*) FROM maintenance.tickets")).scalar()


@pytest.fixture(scope="module")
def serveur():
    from mcp_maintenance import donnees
    avant = tickets_demo()
    donnees.recreer(SCHEMA_TEST)
    port = port_libre()
    env = {**os.environ, **env_test(), "MAINTIDOC_APPROVAL_SECRET": SECRET_APPROBATION, "MAINTIDOC_MCP_PORT": str(port),
           "MAINTIDOC_MCP_SCHEMA": SCHEMA_TEST, "MAINTIDOC_APPROVAL_SECONDS": "120", "PYTHONIOENCODING": "utf-8"}
    journal = RACINE / ".cache" / "tmp" / f"mcp_test_{port}.log"
    with open(journal, "w", encoding="utf-8") as sortie:
        processus = subprocess.Popen([sys.executable, "-m", "mcp_maintenance"], cwd=RACINE, env=env,
                                     stdout=sortie, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}/mcp"
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(url, timeout=1)
            except urllib.error.HTTPError:          # 401 : le serveur répond
                break
            except OSError:
                if processus.poll() is not None:
                    pytest.fail("le serveur MCP n'a pas démarré :\n" + journal.read_text(encoding="utf-8"))
                time.sleep(0.5)
        yield {"url": url, "journal": journal}
    finally:
        processus.terminate()
        processus.wait(timeout=30)
        donnees.supprimer(SCHEMA_TEST)
        assert tickets_demo() == avant, "un test a laissé un ticket dans le schéma de démonstration"


@pytest.fixture(scope="module")
def auth():
    from api.reglages import charger_reglages
    from api.securite import Authentification
    reglages = charger_reglages(env_test())
    a = Authentification(reglages)
    return lambda identifiant: a.emettre(reglages.comptes[identifiant])[0]


def approuver(identifiant, equipement, titre, description, **autres):
    """Ce que fera l'API après la validation humaine (seule à connaître le secret d'approbation)."""
    from api.approbation import creer_jeton_approbation
    return creer_jeton_approbation(SECRET_APPROBATION, identifiant, equipement, titre, description, **autres)


async def _appeler(url, jeton, outil=None, arguments=None):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    entetes = {"Authorization": f"Bearer {jeton}"} if jeton else {}
    async with httpx.AsyncClient(headers=entetes, timeout=30) as client:
        async with streamable_http_client(url, http_client=client) as (lecture, ecriture, _):
            async with ClientSession(lecture, ecriture) as session:
                await session.initialize()
                if outil is None:
                    return await session.list_tools()
                return await session.call_tool(outil, arguments or {})


def appeler(url, jeton, outil=None, **arguments):
    return anyio.run(_appeler, url, jeton, outil, arguments)


def contenu(resultat):
    assert not resultat.isError, resultat.content[0].text
    return resultat.structuredContent if resultat.structuredContent else json.loads(resultat.content[0].text)


def erreur(resultat):
    """Message d'erreur sans le préfixe du SDK (« Error executing tool <nom>: »)."""
    assert resultat.isError
    return resultat.content[0].text.split(": ", 1)[-1]


TITRE, DESCRIPTION = "Bruit au palier côté ventilateur", "Bruit métallique intermittent depuis ce matin.\nÀ vérifier."


# ---------- Outils ----------
def test_exactement_trois_outils(serveur, auth):
    outils = appeler(serveur["url"], auth("tech.moteurs")).tools
    assert sorted(o.name for o in outils) == ["create_ticket", "get_equipment_history", "get_open_tickets"]
    parametres = {o.name: list(o.inputSchema["properties"]) for o in outils}
    assert parametres == {"get_equipment_history": ["equipment_id"], "get_open_tickets": ["equipment_id"],
                          "create_ticket": ["equipment_id", "title", "description", "approval_token"]}


def test_historique(serveur, auth):
    r = contenu(appeler(serveur["url"], auth("tech.pompes"), "get_equipment_history", equipment_id="POMPE-005"))
    assert r["equipement"]["modele"] == "PMP310" and r["equipement"]["document_id"] == "PMP310_v1"
    assert r["donnees"] == "fictives" and len(r["interventions"]) == 4
    dates = [i["date_intervention"] for i in r["interventions"]]
    assert dates == sorted(dates, reverse=True) and all(d >= r["equipement"]["mise_en_service"] for d in dates)


def test_tickets_ouverts(serveur, auth):
    r = contenu(appeler(serveur["url"], auth("responsable"), "get_open_tickets", equipment_id="POMPE-002"))
    assert [t["statut"] for t in r["tickets"]] == ["en_cours"]
    r = contenu(appeler(serveur["url"], auth("responsable"), "get_open_tickets", equipment_id="MOTEUR-002"))
    assert r["tickets"] == []                                       # ticket clos : pas dans la liste


def test_les_donnees_sont_celles_attendues():
    from mcp_maintenance import donnees
    equipements, interventions, tickets = donnees.generer()
    assert len(equipements) == 12 and len(interventions) == 42 and sum(t["statut"] != "clos" for t in tickets) == 8
    assert (equipements, interventions, tickets) == donnees.generer()           # reproductible


# ---------- Accès ----------
def test_acces_interdit_comme_inexistant(serveur, auth):
    jeton = auth("tech.moteurs")
    interdit = erreur(appeler(serveur["url"], jeton, "get_equipment_history", equipment_id="POMPE-001"))
    inexistant = erreur(appeler(serveur["url"], jeton, "get_equipment_history", equipment_id="POMPE-999"))
    assert interdit == inexistant and "introuvable" in interdit and "PMP" not in interdit
    assert erreur(appeler(serveur["url"], jeton, "get_open_tickets", equipment_id="POMPE-005")) == inexistant
    approbation = approuver("tech.moteurs", "POMPE-001", TITRE, DESCRIPTION)
    assert erreur(appeler(serveur["url"], jeton, "create_ticket", equipment_id="POMPE-001", title=TITRE,
                          description=DESCRIPTION, approval_token=approbation)) == inexistant


def test_sans_jeton_ou_jeton_faux_refuse(serveur):
    r = httpx.post(serveur["url"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"Accept": "application/json, text/event-stream"})
    assert r.status_code == 401
    for jeton in (None, "pas-un-jeton"):
        with pytest.raises(BaseException):
            appeler(serveur["url"], jeton)


def test_jeton_de_connexion_expire(serveur):
    import jwt
    maintenant = int(time.time())
    expire = jwt.encode({"sub": "tech.moteurs", "profil": "technicien_moteurs", "iat": maintenant - 7200,
                         "exp": maintenant - 3600, "iss": "maintidoc", "jti": "x" * 32},
                        env_test()["MAINTIDOC_JWT_SECRET"], algorithm="HS256")
    r = httpx.post(serveur["url"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"Authorization": f"Bearer {expire}", "Accept": "application/json, text/event-stream"})
    assert r.status_code == 401


def test_identite_jamais_un_parametre(serveur, auth):
    """Un paramètre de plus (« user », « profil ») est refusé ou ignoré : l'identité reste celle de l'en-tête."""
    r = appeler(serveur["url"], auth("tech.moteurs"), "get_equipment_history", equipment_id="POMPE-001",
                profil="responsable", user="responsable")
    assert r.isError and "introuvable" in r.content[0].text


@pytest.mark.parametrize("valeur", ["moteur-001", "MOTEUR-1", "MOTEUR-001; DROP TABLE x", "' OR 1=1 --", "", "X" * 500])
def test_identifiant_controle(serveur, auth, valeur):
    assert "invalide" in erreur(appeler(serveur["url"], auth("responsable"), "get_equipment_history",
                                        equipment_id=valeur))


# ---------- Approbation ----------
def test_creation_puis_double_envoi(serveur, auth):
    jeton, approbation = auth("tech.moteurs"), approuver("tech.moteurs", "MOTEUR-001", TITRE, DESCRIPTION)
    args = dict(equipment_id="MOTEUR-001", title=TITRE, description=DESCRIPTION, approval_token=approbation)
    premier = contenu(appeler(serveur["url"], jeton, "create_ticket", **args))
    second = contenu(appeler(serveur["url"], jeton, "create_ticket", **args))
    assert premier["ticket_id"] == second["ticket_id"] and not premier["deja_cree"] and second["deja_cree"]
    ouverts = contenu(appeler(serveur["url"], jeton, "get_open_tickets", equipment_id="MOTEUR-001"))["tickets"]
    assert [t["titre"] for t in ouverts].count(TITRE) == 1
    assert next(t for t in ouverts if t["ticket_id"] == premier["ticket_id"])["auteur"] == "tech.moteurs"


def test_contenu_modifie_d_un_caractere(serveur, auth):
    jeton, approbation = auth("tech.moteurs"), approuver("tech.moteurs", "MOTEUR-002", TITRE, DESCRIPTION)
    for modifie in (dict(title=TITRE + " "), dict(description=DESCRIPTION.replace("À", "A")),
                    dict(equipment_id="MOTEUR-003"), dict(approval_token=approbation[:-1] + ("A" if approbation[-1] != "A" else "B"))):
        args = {"equipment_id": "MOTEUR-002", "title": TITRE, "description": DESCRIPTION,
                "approval_token": approbation, **modifie}
        assert "Approbation refusée" in erreur(appeler(serveur["url"], jeton, "create_ticket", **args))
    assert contenu(appeler(serveur["url"], jeton, "get_open_tickets", equipment_id="MOTEUR-002"))["tickets"] == []


def test_approbation_expiree(serveur, auth):
    approbation = approuver("tech.moteurs", "MOTEUR-002", TITRE, DESCRIPTION, duree_s=60, maintenant=time.time() - 120)
    assert "Approbation refusée" in erreur(appeler(
        serveur["url"], auth("tech.moteurs"), "create_ticket", equipment_id="MOTEUR-002", title=TITRE,
        description=DESCRIPTION, approval_token=approbation))


def test_approbation_d_un_autre_utilisateur(serveur, auth):
    approbation = approuver("responsable", "MOTEUR-004", TITRE, DESCRIPTION)
    assert "Approbation refusée" in erreur(appeler(
        serveur["url"], auth("tech.moteurs"), "create_ticket", equipment_id="MOTEUR-004", title=TITRE,
        description=DESCRIPTION, approval_token=approbation))


def test_approbation_signee_avec_le_secret_jwt_refusee(serveur, auth):
    from api.approbation import creer_jeton_approbation
    faux = creer_jeton_approbation(env_test()["MAINTIDOC_JWT_SECRET"], "tech.moteurs", "MOTEUR-004", TITRE, DESCRIPTION)
    assert "Approbation refusée" in erreur(appeler(
        serveur["url"], auth("tech.moteurs"), "create_ticket", equipment_id="MOTEUR-004", title=TITRE,
        description=DESCRIPTION, approval_token=faux))


def test_entrees_du_ticket_controlees(serveur, auth):
    approbation = approuver("tech.moteurs", "MOTEUR-004", "abc", DESCRIPTION)
    texte = erreur(appeler(serveur["url"], auth("tech.moteurs"), "create_ticket", equipment_id="MOTEUR-004",
                           title="abc", description=DESCRIPTION, approval_token=approbation))
    assert "title" in texte and "caractères" in texte
    texte = erreur(appeler(serveur["url"], auth("tech.moteurs"), "create_ticket", equipment_id="MOTEUR-004",
                           title=TITRE, description="x" * 2001, approval_token=approbation))
    assert "description" in texte


def test_dix_envois_simultanes_un_seul_ticket(serveur, auth):
    jeton = auth("tech.pompes")
    titre, description = "Fuite à la bride d'aspiration", "Goutte à goutte constaté lors de la ronde."
    approbation = approuver("tech.pompes", "POMPE-003", titre, description)
    args = dict(equipment_id="POMPE-003", title=titre, description=description, approval_token=approbation)

    async def dix():
        resultats = [None] * 10

        async def un(i):
            resultats[i] = await _appeler(serveur["url"], jeton, "create_ticket", args)
        async with anyio.create_task_group() as groupe:
            for i in range(10):
                groupe.start_soon(un, i)
        return resultats
    resultats = [contenu(r) for r in anyio.run(dix)]
    assert len({r["ticket_id"] for r in resultats}) == 1
    assert sum(not r["deja_cree"] for r in resultats) == 1
    ouverts = contenu(appeler(serveur["url"], jeton, "get_open_tickets", equipment_id="POMPE-003"))["tickets"]
    assert [t["titre"] for t in ouverts].count(titre) == 1


def test_dix_lectures_simultanees(serveur, auth):
    jeton = auth("responsable")
    ids = [f"MOTEUR-00{i}" for i in range(1, 6)] + [f"POMPE-00{i}" for i in range(1, 6)]

    async def dix():
        resultats = {}

        async def un(e):
            resultats[e] = await _appeler(serveur["url"], jeton, "get_equipment_history", {"equipment_id": e})
        async with anyio.create_task_group() as groupe:
            for e in ids:
                groupe.start_soon(un, e)
        return resultats
    resultats = anyio.run(dix)
    assert all(contenu(resultats[e])["equipement"]["equipment_id"] == e for e in ids)


def test_le_journal_ne_contient_ni_jeton_ni_description(serveur, auth):
    jeton = auth("tech.moteurs")
    approbation = approuver("tech.moteurs", "MOTEUR-005", TITRE, DESCRIPTION)
    contenu(appeler(serveur["url"], jeton, "create_ticket", equipment_id="MOTEUR-005", title=TITRE,
                    description=DESCRIPTION, approval_token=approbation))
    time.sleep(0.5)
    journal = serveur["journal"].read_text(encoding="utf-8")
    assert "outil=create_ticket utilisateur=tech.moteurs equipement=MOTEUR-005 issue=créé" in journal
    for secret in (jeton, approbation, DESCRIPTION.splitlines()[0], TITRE, SECRET_APPROBATION):
        assert secret not in journal


# ---------- Côté API : création du jeton ----------
def test_aucun_outil_ne_cree_ni_ne_lit_l_approbation():
    import inspect
    from mcp_maintenance import approbation, serveur as module
    assert not hasattr(approbation, "creer_jeton_approbation")
    assert "creer_jeton_approbation" not in inspect.getsource(module)
    assert "api.approbation" not in inspect.getsource(module) and "api.approbation" not in inspect.getsource(approbation)


def test_secret_d_approbation_distinct_obligatoire():
    from api.reglages import ConfigurationInvalide
    from mcp_maintenance.reglages import charger
    env = env_test()
    with pytest.raises(ConfigurationInvalide):
        charger({**env, "MAINTIDOC_APPROVAL_SECRET": env["MAINTIDOC_JWT_SECRET"]})
    with pytest.raises(ConfigurationInvalide):
        charger({**env, "MAINTIDOC_APPROVAL_SECRET": "court"})
    assert charger({**env, "MAINTIDOC_APPROVAL_SECRET": SECRET_APPROBATION}).schema == "maintenance"
