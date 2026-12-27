"""Validation humaine des brouillons de ticket (livrable L3.5) : approuver, modifier, refuser, et les cas limites.

Vrai serveur MCP (processus séparé, schéma maintenance_test), vrai état durable (schéma graphe_test), faux modèle.
Chaque test compte les tickets dans la base avant et après, et supprime ceux qu'il a créés.
"""
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from conftest import SECRET_APPROBATION_TEST, FauxAssistant, jeton as connexion
from test_graphe import (PRINCIPALE, SCHEMA_GRAPHE, FauxAgent, auth, checkpointer, demander,  # noqa: F401
                         serveur, tickets, workflow)
from test_mcp import SCHEMA_TEST, _appeler, port_libre

import anyio


def ids_tickets():
    from mcp_maintenance.base import moteur
    with moteur().connect() as c:
        return {t for (t,) in c.execute(text(f"SELECT ticket_id FROM {SCHEMA_TEST}.tickets"))}


@pytest.fixture(autouse=True)
def sans_ticket_restant():
    """Supprime à la fin de chaque test les tickets qu'il a créés (et seulement ceux-là)."""
    avant = ids_tickets()
    yield
    nouveaux = ids_tickets() - avant
    if nouveaux:
        from mcp_maintenance.base import moteur
        with moteur().begin() as c:
            c.execute(text(f"DELETE FROM {SCHEMA_TEST}.tickets WHERE ticket_id = ANY(:ids)"), {"ids": list(nouveaux)})


class Fabrique:
    """Ce que fait l'API : jeton d'approbation pour la clé et le contenu donnés ; garde les jetons (pour vérifier
    qu'ils ne sont écrits nulle part)."""

    def __init__(self, identifiant="tech.pompes", decalage_s=0):
        self.identifiant, self.decalage_s, self.jetons = identifiant, decalage_s, []

    def __call__(self, cle, b):
        from api.approbation import creer_jeton_approbation
        j = creer_jeton_approbation(SECRET_APPROBATION_TEST, self.identifiant, b["equipment_id"], b["title"],
                                    b["description"], duree_s=60, maintenant=time.time() + self.decalage_s, jti=cle)
        self.jetons.append(j)
        return j


def brouillon(demander, question=PRINCIPALE):
    r, _ = demander(question)
    assert r["brouillon"], r.get("note_ticket")
    return r["demande_id"]


def ticket_en_base(ticket_id):
    from mcp_maintenance.base import moteur
    with moteur().connect() as c:
        return c.execute(text(f"SELECT equipment_id, titre, description, auteur, statut FROM {SCHEMA_TEST}.tickets "
                              "WHERE ticket_id = :t"), {"t": ticket_id}).mappings().first()


# ---------- Approuver, modifier, refuser ----------
def test_approuver_cree_un_ticket_et_le_numero_reel(workflow, demander, auth):  # noqa: F811
    avant = tickets()
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    assert vue["statut"] == "en_attente" and tickets() == avant                 # rien d'écrit avant
    fini = workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                              auth("tech.pompes"), Fabrique())
    assert fini["statut"] == "cree" and tickets() == avant + 1
    en_base = ticket_en_base(fini["ticket"]["ticket_id"])
    assert dict(en_base) == {"equipment_id": "POMPE-001", "titre": vue["brouillon"]["title"],
                             "description": vue["brouillon"]["description"], "auteur": "tech.pompes",
                             "statut": "ouvert"}
    # double clic : même ticket, aucun doublon
    encore = workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                                auth("tech.pompes"), Fabrique())
    assert encore["deja_traite"] and encore["ticket"]["ticket_id"] == fini["ticket"]["ticket_id"]
    assert tickets() == avant + 1
    assert demande_id not in [b["demande_id"] for b in workflow.brouillons_en_attente("tech.pompes")]


def test_modifier_puis_approuver(workflow, demander, auth):  # noqa: F811
    from rag.graphe import BrouillonConflit
    avant = tickets()
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    modifie = workflow.modifier("tech.pompes", demande_id, vue["empreinte"], "Voyant orange clignotant – POMPE-001 "
                                "(contrôle aspiration)", "Contrôler la vanne d'aspiration.\r\nNiveau de la bâche.")
    assert modifie["brouillon"]["description"] == "Contrôler la vanne d'aspiration.\nNiveau de la bâche."
    assert modifie["empreinte"] != vue["empreinte"] and modifie["statut"] == "en_attente"
    with pytest.raises(BrouillonConflit) as conflit:      # l'ancienne validation ne vaut plus
        workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"], auth("tech.pompes"),
                           Fabrique())
    assert conflit.value.vue["empreinte"] == modifie["empreinte"] and tickets() == avant
    fini = workflow.approuver("tech.pompes", "technicien_pompes", demande_id, modifie["empreinte"],
                              auth("tech.pompes"), Fabrique())
    assert fini["statut"] == "cree" and tickets() == avant + 1
    assert ticket_en_base(fini["ticket"]["ticket_id"])["description"] == modifie["brouillon"]["description"]


@pytest.mark.parametrize("titre, description", [("x", "Description assez longue."), ("Titre correct", "court"),
                                                 ("Titre correct", "Avec \x00 caractère de contrôle")])
def test_modification_invalide(workflow, demander, titre, description):
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    with pytest.raises(ValueError):
        workflow.modifier("tech.pompes", demande_id, vue["empreinte"], titre, description)
    assert workflow.brouillon("tech.pompes", demande_id)["empreinte"] == vue["empreinte"]


def test_refuser(workflow, demander, auth):  # noqa: F811
    from rag.graphe import BrouillonConflit
    avant = tickets()
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    assert workflow.refuser("tech.pompes", demande_id)["statut"] == "refuse"
    with pytest.raises(BrouillonConflit):
        workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"], auth("tech.pompes"),
                           Fabrique())
    with pytest.raises(BrouillonConflit):
        workflow.modifier("tech.pompes", demande_id, vue["empreinte"], "Titre correct", "Description correcte.")
    assert tickets() == avant


# ---------- Cas limites ----------
def test_deux_onglets_en_meme_temps(workflow, demander, auth):  # noqa: F811
    avant = tickets()
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    resultats = []

    def onglet():
        resultats.append(workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                                            auth("tech.pompes"), Fabrique()))
    fils = [threading.Thread(target=onglet) for _ in range(3)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert len({r["ticket"]["ticket_id"] for r in resultats}) == 1 and tickets() == avant + 1
    assert sorted(r["deja_traite"] for r in resultats) == [False, True, True]


def test_onglet_avec_un_contenu_perime(workflow, demander, auth):  # noqa: F811
    """Onglet A modifie, onglet B approuve ce qu'il affichait : refus et nouvel affichage."""
    from rag.graphe import BrouillonConflit
    avant = tickets()
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    workflow.modifier("tech.pompes", demande_id, vue["empreinte"], "Titre de l'onglet A", "Description de l'onglet A.")
    with pytest.raises(BrouillonConflit) as conflit:
        workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"], auth("tech.pompes"),
                           Fabrique())
    assert conflit.value.vue["brouillon"]["title"] == "Titre de l'onglet A" and tickets() == avant


def test_approbation_expiree(workflow, demander, auth):  # noqa: F811
    avant = tickets()
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    refuse = workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                                auth("tech.pompes"), Fabrique(decalage_s=-600))
    assert refuse["statut"] == "en_attente" and refuse["ticket"]["raison"] == "approbation"
    assert tickets() == avant
    fini = workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                              auth("tech.pompes"), Fabrique())
    assert fini["statut"] == "cree" and tickets() == avant + 1


def test_brouillon_d_un_autre_utilisateur(workflow, demander, auth):  # noqa: F811
    from rag.graphe import BrouillonIntrouvable
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    avant = tickets()
    assert workflow.brouillon("responsable", demande_id) is None
    for action in (lambda: workflow.approuver("responsable", "responsable", demande_id, vue["empreinte"],
                                              auth("responsable"), Fabrique("responsable")),
                   lambda: workflow.modifier("responsable", demande_id, vue["empreinte"], "Titre", "Description."),
                   lambda: workflow.refuser("responsable", demande_id)):
        with pytest.raises(BrouillonIntrouvable):
            action()
    assert workflow.brouillon("tech.pompes", demande_id)["statut"] == "en_attente" and tickets() == avant


def test_droits_retires_entre_temps(workflow, demander, auth):  # noqa: F811
    from mcp_maintenance.base import moteur
    from rag.graphe import AccesRetire
    avant = tickets()
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    with moteur().begin() as c:
        c.execute(text(f"UPDATE {SCHEMA_TEST}.equipements SET groupe = 'moteurs' WHERE equipment_id = 'POMPE-001'"))
    try:
        with pytest.raises(AccesRetire):                  # contrôle de l'API, avant tout appel MCP
            workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                               auth("tech.pompes"), Fabrique())
        # même si l'API ne contrôlait pas (profil passé « responsable »), le serveur MCP refuse avec le jeton
        refuse = workflow.approuver("tech.pompes", "responsable", demande_id, vue["empreinte"],
                                    auth("tech.pompes"), Fabrique())
        assert refuse["ticket"]["raison"] == "acces" and refuse["statut"] == "en_attente"
    finally:
        with moteur().begin() as c:
            c.execute(text(f"UPDATE {SCHEMA_TEST}.equipements SET groupe = 'pompes' WHERE equipment_id = 'POMPE-001'"))
    assert tickets() == avant


def test_approbation_apres_redemarrage(workflow, demander, auth, serveur):  # noqa: F811
    from mcp_maintenance.base import Base
    from rag.graphe import Workflow, checkpointer_postgres
    avant = tickets()
    demande_id = brouillon(demander)
    redemarre = Workflow(checkpointer_postgres(SCHEMA_GRAPHE), annuaire=Base(SCHEMA_TEST), url_mcp=serveur["url"])
    try:
        vue = redemarre.brouillon("tech.pompes", demande_id)
        fini = redemarre.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                                   auth("tech.pompes"), Fabrique())
        assert fini["statut"] == "cree" and tickets() == avant + 1
    finally:
        redemarre.checkpointer.conn.close()


def test_serveur_mcp_arrete_puis_relance(workflow, demander, auth):  # noqa: F811
    from rag.graphe import BrouillonConflit, Workflow
    avant = tickets()
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    arrete = Workflow(workflow.checkpointer, annuaire=workflow.annuaire,
                      url_mcp=f"http://127.0.0.1:{port_libre()}/mcp")
    incertain = arrete.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                                 auth("tech.pompes"), Fabrique())
    assert incertain["statut"] == "en_attente" and incertain["creation_non_confirmee"]
    assert incertain["ticket"]["statut"] == "incertain" and tickets() == avant      # jamais de fausse confirmation
    for action in (lambda: workflow.modifier("tech.pompes", demande_id, vue["empreinte"], "Autre titre",
                                             "Autre description."),
                   lambda: workflow.refuser("tech.pompes", demande_id)):
        with pytest.raises(BrouillonConflit):             # rien d'autre tant que le résultat n'est pas connu
            action()
    fini = workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                              auth("tech.pompes"), Fabrique())
    assert fini["statut"] == "cree" and not fini["ticket"]["deja_cree"] and tickets() == avant + 1


def test_reponse_perdue_apres_la_creation(workflow, demander, auth, monkeypatch):  # noqa: F811
    """Le serveur crée le ticket mais la réponse se perd : le nouvel essai vérifie avec la même clé."""
    from rag import graphe
    from rag.client_mcp import ClientMCP, McpIndisponible
    avant = tickets()
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    cles = []

    class ReponsePerdue(ClientMCP):
        def appeler(self, outil, **arguments):
            resultat = super().appeler(outil, **arguments)
            if outil == "create_ticket":
                raise McpIndisponible("réponse perdue")
            return resultat
    fabrique = Fabrique()
    monkeypatch.setattr(graphe, "ClientMCP", ReponsePerdue)
    perdu = workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                               auth("tech.pompes"), fabrique)
    cles.append(workflow.graphe.get_state({"configurable": {"thread_id": workflow._fil("tech.pompes", demande_id)}}
                                          ).values["approbation"]["cle"])
    assert perdu["creation_non_confirmee"] and perdu["statut"] == "en_attente"
    assert tickets() == avant + 1                         # créé, mais pas affiché comme créé
    monkeypatch.setattr(graphe, "ClientMCP", ClientMCP)
    fini = workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"],
                              auth("tech.pompes"), fabrique)
    cles.append(workflow.graphe.get_state({"configurable": {"thread_id": workflow._fil("tech.pompes", demande_id)}}
                                          ).values["approbation"]["cle"])
    assert cles[0] == cles[1] and fini["ticket"]["deja_cree"] and fini["statut"] == "cree"
    assert tickets() == avant + 1                         # aucun doublon


def test_jeton_d_approbation_jamais_dans_l_etat(workflow, demander, auth):  # noqa: F811
    from mcp_maintenance.base import moteur
    demande_id = brouillon(demander)
    vue = workflow.brouillon("tech.pompes", demande_id)
    fabrique = Fabrique()
    workflow.approuver("tech.pompes", "technicien_pompes", demande_id, vue["empreinte"], auth("tech.pompes"),
                       fabrique)
    with moteur().connect() as c:
        contenu = "".join(str(l) for t in ("checkpoints", "checkpoint_writes", "checkpoint_blobs")
                          for l in c.execute(text(f"SELECT t::text FROM {SCHEMA_GRAPHE}.{t} t")).scalars())
        blobs = b"".join(bytes(b or b"") for b in c.execute(text(
            f"SELECT blob FROM {SCHEMA_GRAPHE}.checkpoint_blobs")).scalars())
    assert fabrique.jetons
    for j in fabrique.jetons:
        for partie in j.split("."):
            assert partie not in contenu and partie.encode() not in blobs


# ---------- Déconnexion : jeton révoqué refusé aussi par le serveur MCP ----------
def test_jeton_revoque_refuse_par_mcp(client, serveur):  # noqa: F811
    entete = connexion(client, "tech.pompes")
    jeton = entete["Authorization"].split()[1]
    ok = anyio.run(_appeler, serveur["url"], jeton, "get_open_tickets", {"equipment_id": "POMPE-001"})
    assert not ok.isError
    assert client.post("/auth/logout", headers=entete).status_code == 204
    with pytest.raises(Exception):                        # 401 du serveur MCP : la session MCP ne s'ouvre pas
        anyio.run(_appeler, serveur["url"], jeton, "get_open_tickets", {"equipment_id": "POMPE-001"})
    from rag.client_mcp import ClientMCP, McpIndisponible
    with pytest.raises(McpIndisponible):
        ClientMCP(jeton, url=serveur["url"]).appeler("get_open_tickets", equipment_id="POMPE-001")


# ---------- API ----------
class AssistantGraphe(FauxAssistant):
    """Faux modèle, mais le vrai graphe, le vrai serveur MCP et le vrai état durable."""

    def __init__(self, workflow):
        super().__init__()
        self._w = workflow

    def workflow(self):
        return self._w

    def brouillons(self, auteur):
        return self._w.brouillons_en_attente(auteur)

    def demander(self, question, fil, source, profil, mode, photo=None, auteur=None, jeton=None):
        return self._w.demander(question, auteur, profil, fil.split(":", 1)[1], FauxAgent(), jeton=jeton,
                                source=source)


@pytest.fixture
def api(reglages_test, workflow):
    from api.main import creer_app
    with TestClient(creer_app(reglages_test, AssistantGraphe(workflow))) as c:
        yield c


def poser(api, identifiant="tech.pompes", question=PRINCIPALE):
    entete = connexion(api, identifiant)
    r = api.post("/questions", json={"question": question}, headers=entete)
    assert r.status_code == 200, r.text
    return r.json(), entete


def test_api_approuver_modifier_refuser(api, monkeypatch, caplog):
    import api.approbation as module
    jetons = []
    original = module.creer_jeton_approbation
    monkeypatch.setattr(module, "creer_jeton_approbation", lambda *a, **k: jetons.append(original(*a, **k))
                        or jetons[-1])
    avant = tickets()
    r, entete = poser(api)
    assert r["sortie"]["proposed_action"]["status"] == "awaiting_approval" and r["brouillon_empreinte"]
    assert "<!--brouillon-->" in r["affichage_html"]
    chemin = f"/brouillons/{r['demande_id']}"
    lu = api.get(chemin, headers=entete).json()
    assert lu["empreinte"] == r["brouillon_empreinte"] and lu["statut"] == "en_attente"
    # modification : l'ancienne empreinte ne vaut plus
    m = api.post(chemin + "/modifier", headers=entete, json={"empreinte": lu["empreinte"], "titre": "Titre modifié",
                                                            "description": "Description modifiée."})
    assert m.status_code == 200 and m.json()["empreinte"] != lu["empreinte"]
    perime = api.post(chemin + "/approuver", headers=entete, json={"empreinte": lu["empreinte"]})
    assert perime.status_code == 409 and perime.json()["brouillon"]["titre"] == "Titre modifié"
    assert tickets() == avant
    a = api.post(chemin + "/approuver", headers=entete, json={"empreinte": m.json()["empreinte"]})
    assert a.status_code == 200, a.text
    ticket_id = a.json()["ticket_id"]
    assert a.json()["statut"] == "cree" and ticket_en_base(ticket_id)["titre"] == "Titre modifié"
    assert tickets() == avant + 1 and f"Ticket {ticket_id} créé." == a.json()["message"]
    deux = api.post(chemin + "/approuver", headers=entete, json={"empreinte": m.json()["empreinte"]})
    assert deux.json()["ticket_id"] == ticket_id and deux.json()["deja_cree"] and tickets() == avant + 1
    # le jeton d'approbation n'est ni renvoyé ni journalisé
    assert jetons
    tout = json.dumps([lu, m.json(), perime.json(), a.json(), deux.json()]) + caplog.text
    for j in jetons:
        assert j not in tout and j.split(".")[2] not in tout


def test_api_refuser_et_autre_utilisateur(api):
    avant = tickets()
    r, entete = poser(api)
    chemin = f"/brouillons/{r['demande_id']}"
    autre = connexion(api, "responsable")
    assert api.get(chemin, headers=autre).status_code == 404
    assert api.post(chemin + "/approuver", headers=autre, json={"empreinte": r["brouillon_empreinte"]}
                    ).status_code == 404
    assert api.post(chemin + "/refuser", headers=autre).status_code == 404
    refuse = api.post(chemin + "/refuser", headers=entete)
    assert refuse.status_code == 200 and refuse.json()["statut"] == "refuse"
    assert "Brouillon refusé" in refuse.json()["brouillon_html"]
    assert api.post(chemin + "/approuver", headers=entete, json={"empreinte": r["brouillon_empreinte"]}
                    ).status_code == 409
    assert tickets() == avant
    assert r["demande_id"] not in [b["demande_id"] for b in api.get("/brouillons", headers=entete).json()]


def test_api_approbation_expiree(api, monkeypatch):
    import api.approbation as module
    avant = tickets()
    r, entete = poser(api)
    chemin = f"/brouillons/{r['demande_id']}/approuver"
    original = module.creer_jeton_approbation
    monkeypatch.setattr(module, "creer_jeton_approbation",
                        lambda *a, **k: original(*a, **{**k, "maintenant": time.time() - 3600}))
    expire = api.post(chemin, headers=entete, json={"empreinte": r["brouillon_empreinte"]})
    assert expire.status_code == 409 and "expirée" in expire.json()["detail"] and tickets() == avant
    monkeypatch.setattr(module, "creer_jeton_approbation", original)
    ok = api.post(chemin, headers=entete, json={"empreinte": r["brouillon_empreinte"]})
    assert ok.status_code == 200 and tickets() == avant + 1


def test_api_droits_retires_et_serveur_arrete(api, workflow, monkeypatch):
    from mcp_maintenance.base import moteur
    avant = tickets()
    r, entete = poser(api)
    chemin = f"/brouillons/{r['demande_id']}/approuver"
    with moteur().begin() as c:
        c.execute(text(f"UPDATE {SCHEMA_TEST}.equipements SET groupe = 'moteurs' WHERE equipment_id = 'POMPE-001'"))
    try:
        assert api.post(chemin, headers=entete, json={"empreinte": r["brouillon_empreinte"]}).status_code == 403
    finally:
        with moteur().begin() as c:
            c.execute(text(f"UPDATE {SCHEMA_TEST}.equipements SET groupe = 'pompes' WHERE equipment_id = 'POMPE-001'"))
    monkeypatch.setattr(workflow, "url_mcp", f"http://127.0.0.1:{port_libre()}/mcp")
    arrete = api.post(chemin, headers=entete, json={"empreinte": r["brouillon_empreinte"]})
    assert arrete.status_code == 503 and "n'a pas confirmé" in arrete.json()["detail"]
    assert arrete.json()["brouillon"]["creation_non_confirmee"] and arrete.json()["brouillon"]["ticket_id"] is None
    assert tickets() == avant
    monkeypatch.undo()
    ok = api.post(chemin, headers=entete, json={"empreinte": r["brouillon_empreinte"]})
    assert ok.status_code == 200 and tickets() == avant + 1


def test_api_brouillons_sans_graphe(client):
    entete = connexion(client, "tech.pompes")
    assert client.get("/brouillons/" + "0" * 32, headers=entete).status_code == 503
