"""Tests : base PGVector (docker compose) et Ollama (embeddings) doivent tourner.

Les tests de l'API utilisent leurs propres réglages (secret et mots de passe générés pour la session de test),
jamais ceux du fichier .env, et un faux modèle (FauxAssistant) : la recherche est la vraie, filtrée par
profil, mais aucune réponse n'est rédigée par un modèle. Seuls les tests marqués « modele » appellent le vrai.
"""
import secrets
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

MOTS_DE_PASSE = {"tech.moteurs": secrets.token_urlsafe(12), "tech.pompes": secrets.token_urlsafe(12),
                 "responsable": secrets.token_urlsafe(12)}
SECRET_TEST = secrets.token_urlsafe(48)


def pytest_configure(config):
    config.addinivalue_line("markers", "modele: appelle le vrai modèle de rédaction (lent)")


@pytest.fixture(scope="session", autouse=True)
def base_disponible():
    from sqlalchemy import text
    from rag.indexation import _moteur
    try:
        with _moteur().connect() as connexion:
            connexion.execute(text("SELECT 1"))
    except Exception as erreur:                       # base arrêtée : on le dit au lieu d'échouer partout
        pytest.exit(f"Base PGVector indisponible : {erreur}", returncode=2)


def env_test(**autres):
    return {"MAINTIDOC_JWT_SECRET": SECRET_TEST, "MAINTIDOC_JWT_MINUTES": "30",
            "MAINTIDOC_MDP_MOTEURS": MOTS_DE_PASSE["tech.moteurs"],
            "MAINTIDOC_MDP_POMPES": MOTS_DE_PASSE["tech.pompes"],
            "MAINTIDOC_MDP_RESPONSABLE": MOTS_DE_PASSE["responsable"], **autres}


@pytest.fixture(scope="session")
def reglages_test(tmp_path_factory):
    """Réglages de test ; les PDF ajoutés vont dans un dossier temporaire, jamais dans data/pdf."""
    from api.reglages import charger_reglages
    return charger_reglages(env_test(), dossier_pdf=tmp_path_factory.mktemp("pdf"),
                            dossier_temp=tmp_path_factory.mktemp("temp"))


def fausse_vision(allume="orange"):
    """Faux modèle de vision : panneau à trois voyants, celui de la couleur donnée allumé."""
    import json
    return lambda image: json.dumps({"composant": "panneau de commande", "voyants": [
        {"couleur": c, "etat": "allumé" if c == allume else "éteint", "libelle": l}
        for c, l in (("vert", "RUN"), ("orange", "WARNING"), ("rouge", "FAULT"))]})


def fausse_redaction(prompt):
    """Faux modèle de rédaction pour une photo : reprend la première ligne d'extrait du prompt (avec sa citation)."""
    extraits = prompt.split("Extraits du manuel :\n", 1)[1].split("\n\nQuestion", 1)[0]
    return f"D'après le manuel : {extraits.splitlines()[0]}"


class FauxAssistant:
    """Faux modèle de rédaction : la vraie recherche filtrée par le profil reçu de l'API, une phrase fixe à la
    place de la rédaction, et aucune écriture dans la base à « l'indexation ». Une photo passe par le vrai
    pipeline (rag/photo.py : contrôle, OCR, décision, recherche) avec une fausse vision (voyant orange allumé),
    une fausse rédaction et sans CLIP."""

    def __init__(self, pause=0.0):
        self.pause = pause
        self.oublis, self.fils, self.photos_recues = [], [], []
        self.photos = {}

    def _photo(self, question, fil, source, profil, photo):
        from rag import photo as module_photo
        cle = (fil, profil)
        if photo is not None:
            self.photos_recues.append(Path(photo).exists())
            r = module_photo.repondre_photo(photo, question, profil, source, vision=fausse_vision(),
                                            redaction=fausse_redaction, clip=lambda *a: [])
        else:
            r = module_photo.reprendre(self.photos[cle], question, profil, source, redaction=fausse_redaction,
                                       clip=lambda *a: [])
            if r is None:
                self.photos.pop(cle)
                return None
        analyse = r.pop("analyse")
        if r["photo"]["status"] == "needs_clarification":
            self.photos[cle] = analyse
        else:
            self.photos.pop(cle, None)
        return {**r, "citations": [], "choix": f"faux modèle (photo {r['photo']['status']})", "duree": 0.1}

    def demander(self, question, fil, source, profil, mode, photo=None):
        from rag.recherche import citations, rechercher
        time.sleep(self.pause)
        self.fils.append((fil, profil))
        if photo is not None or (fil, profil) in self.photos:
            r = self._photo(question, fil, source, profil, photo)
            if r is not None:
                return r
        sources = rechercher(question, k=4, source=source, profil=profil)
        figures = rechercher(question, k=2, type_="image", source=source, profil=profil)
        return {"reponse": "Réponse du faux modèle.", "sources": sources, "citations": citations(sources),
                "figures": figures, "type": "valeur", "choix": f"faux modèle ({mode})", "extrait_direct": False,
                "avertissement": "", "duree": 0.1, "duree_recherche": 0.1, "duree_redaction": 0.0}

    def oublier(self, fil, profil):
        self.oublis.append((fil, profil))
        self.photos.pop((fil, profil), None)

    def figures_par_photo(self, chemin, source, profil, k=3):
        from rag.recherche import rechercher
        time.sleep(self.pause)
        assert Path(chemin).exists()
        return [{**f, "score": 0.9} for f in rechercher("figure", k=k, type_="image", source=source, profil=profil)]

    def indexer(self, chemin, decrire, progression):
        progression(f"{chemin.name} : extraction du texte, des tableaux et des images…")
        progression(f"Image 1/1 enregistrée dans {chemin.parent}")             # chemin local : masqué par l'API
        return {"passages": 1, "tableaux": 0, "images": 0, "duree": 0.1}

    def base_disponible(self):
        return True

    @staticmethod
    def modeles():
        from api.assistant import Assistant
        return Assistant.modeles()


@pytest.fixture
def faux_assistant():
    return FauxAssistant()


@pytest.fixture
def client(reglages_test, faux_assistant):
    from fastapi.testclient import TestClient
    from api.main import creer_app
    with TestClient(creer_app(reglages_test, faux_assistant)) as c:
        yield c


def jeton(client, identifiant):
    r = client.post("/auth/login", json={"identifiant": identifiant, "mot_de_passe": MOTS_DE_PASSE[identifiant]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def api_en_ligne(reglages_test):
    """API servie en HTTP sur un port libre (pour l'interface Streamlit), avec le faux modèle."""
    import uvicorn
    from api.main import creer_app
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    serveur = uvicorn.Server(uvicorn.Config(creer_app(reglages_test, FauxAssistant()), host="127.0.0.1",
                                            port=port, log_level="warning", access_log=False))
    fil = threading.Thread(target=serveur.run, daemon=True)
    fil.start()
    for _ in range(100):
        if serveur.started:
            break
        time.sleep(0.1)
    yield f"http://127.0.0.1:{port}"
    serveur.should_exit = True
    fil.join(timeout=10)
