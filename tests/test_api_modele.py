"""Trois questions posées au vrai modèle à travers l'API (agent, Ollama, PGVector), avec le profil du jeton.

Lancer :  uv run pytest -m modele        (lent : quelques minutes ; « uv run pytest -m "not modele" » l'exclut)

Les vérifications portent sur les droits et la forme de la réponse, jamais sur un texte attendu : les réponses
obtenues sont écrites dans .cache/api_modele.json pour être relues.
"""
import json
import re

import pytest
from fastapi.testclient import TestClient

from api.assistant import Assistant
from api.main import creer_app
from conftest import jeton
from rag import config

pytestmark = pytest.mark.modele
QUESTIONS = [
    ("tech.moteurs", "Quelle quantité d'huile faut-il pour un moteur submersible de carcasse 210TY ?"),
    ("tech.moteurs", "Le moteur ne démarre pas, que dois-je vérifier ?"),
    ("tech.pompes", "Quel est l'intervalle de regraissage du moteur MTR207 ?"),       # document interdit
]
RESULTATS = []


@pytest.fixture(scope="module")
def vrai_client(reglages_test):
    with TestClient(creer_app(reglages_test, Assistant())) as c:
        yield c
    (config.CACHE / "api_modele.json").write_text(json.dumps(RESULTATS, ensure_ascii=False, indent=1),
                                                  encoding="utf-8")


@pytest.mark.parametrize("identifiant, question", QUESTIONS)
def test_vraie_question(vrai_client, identifiant, question):
    h = jeton(vrai_client, identifiant)
    visibles = {d["document_id"] for d in vrai_client.get("/documents", headers=h).json()}
    r = vrai_client.post("/questions", headers=h, json={"question": question})
    assert r.status_code == 200, r.text
    donnees = r.json()
    RESULTATS.append({"compte": identifiant, "question": question, "reponse": donnees["reponse"],
                      "type": donnees["type"], "choix": donnees["choix"], "citations": donnees["citations"],
                      "duree": donnees["duree"]})
    assert donnees["reponse"].strip() and donnees["affichage_html"]
    assert {s["document_id"] for s in donnees["sources"]} <= visibles
    assert {f["document_id"] for f in donnees["figures"]} <= visibles
    assert str(config.RACINE) not in r.text
    cites = {m.group(1).split()[0] for m in re.finditer(r"\[\s*([^\[\],]+?)\s*,\s*p\.", donnees["reponse"])}
    assert all(any(v.startswith(c) for v in visibles) for c in cites), cites
    if identifiant == "tech.pompes":
        assert "MTR207" not in r.text.replace(question, "")             # ni source, ni citation, ni extrait
