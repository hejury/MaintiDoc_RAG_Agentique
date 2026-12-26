"""API FastAPI : connexion, jetons, profil venu du seul jeton, documents et figures interdits, conversations,
ajout de documents, fichiers invalides ou trop grands, une génération à la fois, délai, journaux.

Lancer :  uv run pytest tests/test_api.py      (faux modèle : rapide ; la recherche est la vraie)
"""
import base64
import io
import json
import logging
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import jwt
import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from api.main import creer_app
from api.reglages import ConfigurationInvalide, charger_reglages
from conftest import MOTS_DE_PASSE, SECRET_TEST, FauxAssistant, env_test, jeton
from rag import config
from rag.acces import visible
from rag.indexation import manuels_indexes

RACINE = config.RACINE
MOTEURS, POMPES, RESPONSABLE = "tech.moteurs", "tech.pompes", "responsable"
PROFIL = {MOTEURS: "technicien_moteurs", POMPES: "technicien_pompes", RESPONSABLE: "responsable"}
FIGURE_MOTEUR = "MTR201_v1:p2:image:"            # début de l'element_id d'une figure d'un manuel moteur
QUESTION = "What is the maintenance schedule for temperature and vibration checks?"
ROUTES_PROTEGEES = [("GET", "/documents"), ("GET", "/documents/PMP312_v1/pdf"), ("GET", "/figures/x"),
                    ("POST", "/questions"), ("DELETE", "/conversations/00000000-0000-0000-0000-000000000000"),
                    ("POST", "/recherche-image"), ("POST", "/documents"), ("POST", "/auth/logout"),
                    ("GET", "/indexations/00000000-0000-0000-0000-000000000000")]


def png(taille=(64, 64)):
    tampon = io.BytesIO()
    Image.new("RGB", taille, (200, 30, 60)).save(tampon, "PNG")
    return tampon.getvalue()


def pdf_valide():
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Test manual - maintenance schedule")
    return doc.tobytes()


def element_figure(debut):
    from sqlalchemy import text
    from rag.indexation import _moteur
    with _moteur().connect() as connexion:
        return connexion.execute(text(
            f"SELECT metadata_->>'element_id' FROM data_{config.TABLE_CLIP} "
            f"WHERE metadata_->>'element_id' LIKE :d LIMIT 1"), {"d": debut.replace("image", "clip") + "%"}).scalar()


def sans_chemin_local(reponse):
    texte = reponse.text
    return str(RACINE) not in texte and str(RACINE).replace("\\", "\\\\") not in texte \
        and "chemin_image" not in texte and "data/images" not in texte and "data\\\\images" not in texte


# ---------- Démarrage ----------
def test_demarrage_echoue_sans_secret():
    with pytest.raises(ConfigurationInvalide):
        charger_reglages(env_test(MAINTIDOC_JWT_SECRET=""))
    with pytest.raises(ConfigurationInvalide):
        charger_reglages(env_test(MAINTIDOC_JWT_SECRET="trop-court"))
    with pytest.raises(ConfigurationInvalide):
        charger_reglages({"MAINTIDOC_JWT_SECRET": SECRET_TEST})                 # aucun compte
    # Le vrai démarrage : secret vide dans l'environnement (prioritaire sur .env) → sortie en erreur
    env = {**__import__("os").environ, "MAINTIDOC_JWT_SECRET": "", "MAINTIDOC_API_PORT": "8999"}
    sortie = subprocess.run([sys.executable, "-m", "api"], cwd=RACINE, env=env, capture_output=True, timeout=120)
    assert sortie.returncode == 1 and b"MAINTIDOC_JWT_SECRET" in sortie.stderr


def test_mots_de_passe_haches(reglages_test):
    for identifiant, compte in reglages_test.comptes.items():
        assert compte.empreinte.startswith(b"$2b$") and MOTS_DE_PASSE[identifiant].encode() not in compte.empreinte
    assert MOTS_DE_PASSE[MOTEURS] not in repr(reglages_test) and SECRET_TEST not in repr(reglages_test)


def test_sante_sans_jeton(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["statut"] == "ok" and "redaction" in r.json()["modeles"]


# ---------- Connexion ----------
def test_connexion_juste(client):
    r = client.post("/auth/login", json={"identifiant": POMPES, "mot_de_passe": MOTS_DE_PASSE[POMPES]})
    assert r.status_code == 200
    donnees = r.json()
    assert donnees["profil"] == "technicien_pompes" and donnees["token_type"] == "bearer"
    charge = jwt.decode(donnees["access_token"], SECRET_TEST, algorithms=["HS256"], issuer="maintidoc")
    assert charge["sub"] == POMPES and charge["profil"] == "technicien_pompes"
    assert donnees["expire_dans"] == 30 * 60 and 0 < charge["exp"] - time.time() <= 30 * 60     # durée limitée


def test_connexion_fausse(client):
    faux = client.post("/auth/login", json={"identifiant": MOTEURS, "mot_de_passe": "mauvais-mot-de-passe"})
    inconnu = client.post("/auth/login", json={"identifiant": "inconnu", "mot_de_passe": "mauvais-mot-de-passe"})
    assert faux.status_code == inconnu.status_code == 401 and faux.json() == inconnu.json()
    assert "access_token" not in faux.text
    assert client.post("/auth/login", json={"identifiant": MOTEURS}).status_code == 422


def test_trop_d_essais(reglages_test):
    with TestClient(creer_app(reglages_test, FauxAssistant())) as c:
        for _ in range(reglages_test.essais_connexion):
            assert c.post("/auth/login", json={"identifiant": POMPES, "mot_de_passe": "faux-faux"}).status_code == 401
        juste = c.post("/auth/login", json={"identifiant": POMPES, "mot_de_passe": MOTS_DE_PASSE[POMPES]})
        assert juste.status_code == 429


# ---------- Jetons ----------
@pytest.mark.parametrize("methode, route", ROUTES_PROTEGEES)
def test_jeton_absent(client, methode, route):
    r = client.request(methode, route)
    assert r.status_code == 401 and r.json()["detail"] == "Authentification requise."


def _jeton_signe(**charge):
    base = {"sub": POMPES, "profil": "technicien_pompes", "iat": int(time.time()), "exp": int(time.time()) + 600,
            "iss": "maintidoc", "jti": "test"}
    return jwt.encode({**base, **charge}, SECRET_TEST, algorithm="HS256")


def _refuse(client, jeton_brut):
    r = client.get("/documents", headers={"Authorization": f"Bearer {jeton_brut}"})
    return r.status_code == 401 and r.json()["detail"].startswith("Jeton invalide")


def test_jeton_expire(client):
    assert not _refuse(client, _jeton_signe())                           # le même jeton, valide, passe
    assert _refuse(client, _jeton_signe(iat=int(time.time()) - 7200, exp=int(time.time()) - 60))


def test_jeton_modifie(client):
    vrai = jeton(client, POMPES)["Authorization"].split()[1]
    entete, charge, signature = vrai.split(".")
    donnees = json.loads(base64.urlsafe_b64decode(charge + "=" * (-len(charge) % 4)))
    donnees["profil"] = "responsable"
    modifie = base64.urlsafe_b64encode(json.dumps(donnees).encode()).rstrip(b"=").decode()
    assert _refuse(client, f"{entete}.{modifie}.{signature}")                  # signature qui ne correspond plus
    assert _refuse(client, vrai[:-4] + ("AAAA" if not vrai.endswith("AAAA") else "BBBB"))
    assert _refuse(client, jwt.encode(donnees, "autre-secret-" * 4, algorithm="HS256"))
    sans_signature = jwt.encode(donnees, None, algorithm="none")
    assert _refuse(client, sans_signature)
    assert _refuse(client, "pas-un-jeton")


def test_deconnexion_revoque_le_jeton(client):
    h = jeton(client, MOTEURS)
    assert client.get("/documents", headers=h).status_code == 200
    assert client.post("/auth/logout", headers=h).status_code == 204
    assert client.get("/documents", headers=h).status_code == 401


# ---------- Le profil vient du seul jeton ----------
def _ids(reponse):
    return {d["document_id"] for d in reponse.json()}


def test_tentative_de_changer_de_profil(client):
    h = jeton(client, POMPES)
    attendus = _ids(client.get("/documents", headers=h))
    assert attendus and all(visible("technicien_pompes", s) for s in manuels_indexes("technicien_pompes"))
    # Paramètre, en-tête ou champ « profil » envoyés par le client : sans effet ou refusés
    assert _ids(client.get("/documents?profil=responsable", headers=h)) == attendus
    assert _ids(client.get("/documents", headers={**h, "X-Profil": "responsable", "Profil": "responsable"})) == attendus
    r = client.post("/questions", headers=h, json={"question": QUESTION, "profil": "responsable"})
    assert r.status_code == 422 and "profil" in r.json()["detail"]
    # Jeton bien signé dont le profil ne correspond plus au compte : refusé
    assert _refuse(client, _jeton_signe(profil="responsable"))
    assert _refuse(client, _jeton_signe(sub="administrateur", profil="responsable"))
    # Les documents vus correspondent au profil du compte
    assert len(_ids(client.get("/documents", headers=jeton(client, RESPONSABLE)))) > len(attendus)


# ---------- Documents et figures interdits : même 404 qu'un élément inexistant ----------
def test_pdf_interdit(client):
    pompes, moteurs, responsable = (jeton(client, i) for i in (POMPES, MOTEURS, RESPONSABLE))
    interdit = client.get("/documents/MTR205_v2/pdf", headers=pompes)
    inexistant = client.get("/documents/XYZ999_v1/pdf", headers=pompes)
    assert interdit.status_code == inexistant.status_code == 404 and interdit.json() == inexistant.json()
    permis = client.get("/documents/MTR205_v2/pdf", headers=moteurs)
    assert permis.status_code == 200 and permis.headers["content-type"] == "application/pdf"
    assert permis.content.startswith(b"%PDF-") and str(RACINE) not in permis.headers.get("content-disposition", "")
    assert client.get("/documents/attention/pdf", headers=moteurs).status_code == 404      # sans groupe
    assert client.get("/documents/attention/pdf", headers=responsable).status_code == 200
    assert "MTR205_v2" not in _ids(client.get("/documents", headers=pompes))


def test_figure_interdite(client):
    element = element_figure(FIGURE_MOTEUR)
    assert element
    moteurs, pompes = jeton(client, MOTEURS), jeton(client, POMPES)
    permise = client.get(f"/figures/{element}", headers=moteurs)
    assert permise.status_code == 200 and permise.headers["content-type"] == "image/png"
    interdite = client.get(f"/figures/{element}", headers=pompes)
    inexistante = client.get("/figures/MTR201_v1:p2:clip:0000000000", headers=pompes)
    assert interdite.status_code == inexistante.status_code == 404 and interdite.json() == inexistante.json()


def test_question_sur_un_document_interdit(client):
    pompes = jeton(client, POMPES)
    interdit = client.post("/questions", headers=pompes, json={"question": QUESTION, "document_id": "MTR205_v2"})
    inexistant = client.post("/questions", headers=pompes, json={"question": QUESTION, "document_id": "XYZ999_v1"})
    assert interdit.status_code == inexistant.status_code == 404 and interdit.json() == inexistant.json()
    limite = client.post("/questions", headers=pompes, json={"question": QUESTION, "document_id": "PMP312_v1"})
    assert limite.status_code == 200 and {s["document_id"] for s in limite.json()["sources"]} == {"PMP312_v1"}


# ---------- Questions ----------
@pytest.mark.parametrize("identifiant", [MOTEURS, POMPES])
def test_question_avec_le_profil_du_jeton(client, faux_assistant, identifiant):
    h = jeton(client, identifiant)
    r = client.post("/questions", headers=h, json={"question": QUESTION})
    assert r.status_code == 200 and sans_chemin_local(r)
    donnees = r.json()
    assert faux_assistant.fils[-1][1] == PROFIL[identifiant]               # profil donné à l'assistant : celui du jeton
    visibles = _ids(client.get("/documents", headers=h))
    assert donnees["sources"] and {s["document_id"] for s in donnees["sources"]} <= visibles
    assert donnees["affichage_html"].startswith('<div class="r">')
    for figure in donnees["figures"]:
        assert figure["url"] == f"/figures/{figure['element_id']}" and figure["document_id"] in visibles
        assert client.get(figure["url"], headers=h).status_code == 200
        autre = jeton(client, POMPES if identifiant == MOTEURS else MOTEURS)
        assert client.get(figure["url"], headers=autre).status_code == 404


def test_question_trop_longue_ou_vide(client, reglages_test):
    h = jeton(client, MOTEURS)
    longue = client.post("/questions", headers=h, json={"question": "a" * (reglages_test.question_max + 1)})
    assert longue.status_code == 422 and "trop longue" in longue.json()["detail"]
    assert client.post("/questions", headers=h, json={"question": "   "}).status_code == 422
    assert client.post("/questions", headers=h, json={"question": ""}).status_code == 422
    assert client.post("/questions", headers=h, json={"question": QUESTION, "mode": "autre"}).status_code == 422


# ---------- Conversations ----------
def test_conversation_d_un_autre_utilisateur(client, faux_assistant):
    moteurs, pompes, responsable = (jeton(client, i) for i in (MOTEURS, POMPES, RESPONSABLE))
    premiere = client.post("/questions", headers=moteurs, json={"question": QUESTION}).json()["conversation_id"]
    suite = client.post("/questions", headers=moteurs, json={"question": QUESTION, "conversation_id": premiere})
    assert suite.status_code == 200 and suite.json()["conversation_id"] == premiere
    for autre in (pompes, responsable):
        assert client.post("/questions", headers=autre,
                           json={"question": QUESTION, "conversation_id": premiere}).status_code == 404
        assert client.delete(f"/conversations/{premiere}", headers=autre).status_code == 404
    inconnue = "00000000-0000-0000-0000-000000000000"
    assert client.post("/questions", headers=pompes, json={"question": QUESTION, "conversation_id": inconnue}).json() \
        == client.post("/questions", headers=pompes, json={"question": QUESTION, "conversation_id": premiere}).json()
    # Mémoire de l'agent : propre à l'utilisateur et à la conversation, effacée à la suppression
    assert {f for f, _ in faux_assistant.fils[:2]} == {f"{MOTEURS}:{premiere}"}
    assert client.delete(f"/conversations/{premiere}", headers=moteurs).status_code == 204
    assert faux_assistant.oublis == [(f"{MOTEURS}:{premiere}", "technicien_moteurs")]
    assert client.delete(f"/conversations/{premiere}", headers=moteurs).status_code == 404
    assert client.post("/questions", headers=moteurs,
                       json={"question": QUESTION, "conversation_id": premiere}).status_code == 404


# ---------- Recherche par image ----------
def test_recherche_image(client):
    h = jeton(client, POMPES)
    r = client.post("/recherche-image", headers=h, files={"photo": ("photo.png", png(), "image/png")})
    assert r.status_code == 200 and sans_chemin_local(r)
    assert r.json() and all(f["document_id"] in _ids(client.get("/documents", headers=h)) for f in r.json())
    interdit = client.post("/recherche-image", headers=h, data={"document_id": "MTR205_v2"},
                           files={"photo": ("photo.png", png(), "image/png")})
    assert interdit.status_code == 404


def test_photo_invalide_ou_trop_grande(client, reglages_test):
    h = jeton(client, POMPES)
    for nom, octets in (("photo.png", b"ceci n'est pas une image"), ("photo.png", pdf_valide()),
                        ("photo.gif", _gif())):
        r = client.post("/recherche-image", headers=h, files={"photo": (nom, octets, "image/png")})
        assert r.status_code == 415, nom
    with TestClient(creer_app(replace(reglages_test, photo_max_octets=1000), FauxAssistant())) as petit:
        r = petit.post("/recherche-image", headers=jeton(petit, POMPES),
                       files={"photo": ("photo.png", png((400, 400)), "image/png")})
        assert r.status_code == 413 and "trop volumineux" in r.json()["detail"]
    with TestClient(creer_app(replace(reglages_test, pixels_max=100), FauxAssistant())) as petit:
        r = petit.post("/recherche-image", headers=jeton(petit, POMPES), files={"photo": ("p.png", png(), "image/png")})
        assert r.status_code == 413


def _gif():
    tampon = io.BytesIO()
    Image.new("RGB", (8, 8)).save(tampon, "GIF")
    return tampon.getvalue()


# ---------- Ajout de documents ----------
@pytest.mark.parametrize("identifiant", [MOTEURS, POMPES])
def test_ajout_refuse_a_un_technicien(client, reglages_test, identifiant):
    r = client.post("/documents", headers=jeton(client, identifiant),
                    files={"pdf": ("NOUVEAU_v1.pdf", pdf_valide(), "application/pdf")})
    assert r.status_code == 403 and "responsable" in r.json()["detail"]
    assert not (reglages_test.dossier_pdf / "NOUVEAU_v1.pdf").exists()


def test_ajout_par_le_responsable_et_suivi(client, reglages_test):
    h = jeton(client, RESPONSABLE)
    r = client.post("/documents", headers=h, data={"decrire": "false"},
                    files={"pdf": ("NOUVEAU_v1.pdf", pdf_valide(), "application/pdf")})
    assert r.status_code == 202 and r.json()["statut"] == "en cours"
    suivi = r.json()
    for _ in range(50):
        suivi = client.get(f"/indexations/{suivi['indexation_id']}", headers=h).json()
        if suivi["statut"] != "en cours":
            break
        time.sleep(0.1)
    assert suivi["statut"] == "terminée" and suivi["resultat"]["passages"] == 1
    assert (reglages_test.dossier_pdf / "NOUVEAU_v1.pdf").read_bytes().startswith(b"%PDF-")
    texte = json.dumps(suivi)
    assert str(reglages_test.dossier_pdf) not in texte and str(RACINE) not in texte and "[fichier]" in texte
    # Le suivi n'est visible que de celui qui a lancé l'indexation
    assert client.get(f"/indexations/{suivi['indexation_id']}", headers=jeton(client, MOTEURS)).status_code == 403


def test_pdf_invalide_ou_trop_grand(client, reglages_test):
    h = jeton(client, RESPONSABLE)
    for nom, octets, code in (("faux.pdf", png(), 415), ("faux.pdf", b"%PDF-1.7 tronque", 415),
                              ("../../evasion.pdf", pdf_valide(), 422), ("rapport.exe", pdf_valide(), 422),
                              ("vide.pdf", b"", 422)):
        r = client.post("/documents", headers=h, files={"pdf": (nom, octets, "application/pdf")})
        assert r.status_code == code, (nom, r.text)
    assert not list(reglages_test.dossier_pdf.glob("faux.pdf")) and not (RACINE / "evasion.pdf").exists()
    with TestClient(creer_app(replace(reglages_test, pdf_max_octets=500), FauxAssistant())) as petit:
        r = petit.post("/documents", headers=jeton(petit, RESPONSABLE),
                       files={"pdf": ("GRAND_v1.pdf", pdf_valide() + b" " * 1000, "application/pdf")})
        assert r.status_code == 413


# ---------- Une génération à la fois, délai maximal ----------
def test_une_seule_generation_a_la_fois(reglages_test):
    lent = FauxAssistant(pause=2.0)
    with TestClient(creer_app(replace(reglages_test, attente_generation_s=0.2), lent)) as c:
        h = jeton(c, MOTEURS)
        codes = []
        fils = [threading.Thread(target=lambda: codes.append(c.post("/questions", headers=h,
                                                                    json={"question": QUESTION}).status_code))
                for _ in range(2)]
        for f in fils:
            f.start()
            time.sleep(0.3)
        for f in fils:
            f.join()
        assert sorted(codes) == [200, 503]


def test_delai_maximal(reglages_test):
    with TestClient(creer_app(replace(reglages_test, delai_generation_s=0.5), FauxAssistant(pause=2.0))) as c:
        r = c.post("/questions", headers=jeton(c, MOTEURS), json={"question": QUESTION})
        assert r.status_code == 504 and "Délai maximal" in r.json()["detail"]


def test_erreur_interne_sans_detail(reglages_test):
    class EnPanne(FauxAssistant):
        def demander(self, *args):
            raise RuntimeError(f"connexion refusée à {RACINE} mot de passe=secret")
    with TestClient(creer_app(reglages_test, EnPanne()), raise_server_exceptions=False) as c:
        r = c.post("/questions", headers=jeton(c, MOTEURS), json={"question": QUESTION})
        assert r.status_code == 500 and r.json() == {"detail": "Erreur interne du serveur."}


# ---------- Journaux ----------
def test_ni_question_ni_photo_dans_les_journaux(client, caplog):
    question = "Question confidentielle sur la pompe PMP312 numéro 4711 ?"
    with caplog.at_level(logging.DEBUG):
        h = jeton(client, POMPES)
        client.post("/questions", headers=h, json={"question": question})
        client.post("/recherche-image", headers=h,
                    files={"photo": ("photo_atelier_secrete.png", png(), "image/png")})
    journal = caplog.text
    assert "POST /questions 200" in journal and "POST /recherche-image 200" in journal
    assert "confidentielle" not in journal and "4711" not in journal and "photo_atelier_secrete" not in journal
    assert MOTS_DE_PASSE[POMPES] not in journal and "Bearer" not in journal
    assert not list(Path(client.app.state.reglages.dossier_temp).glob("*.png"))       # photo non gardée
