"""Interface (Playwright, Chromium headless) : approuver, modifier puis approuver, refuser un brouillon de ticket.

La vraie application Streamlit (app.py) parle à une vraie API servie en HTTP, dont l'assistant est le vrai graphe
avec le faux modèle, le vrai serveur MCP (schéma maintenance_test) et le vrai état durable (graphe_test). Le
nombre de tickets est vérifié dans la base ; les tickets créés sont supprimés à la fin.
"""
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request

import pytest

from conftest import MOTS_DE_PASSE, RACINE, env_test
from test_graphe import PRINCIPALE, auth, checkpointer, serveur, tickets, workflow  # noqa: F401
from test_validation import AssistantGraphe, sans_ticket_restant, ticket_en_base  # noqa: F401

playwright = pytest.importorskip("playwright.sync_api")


def _port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def api_graphe(reglages_test, workflow):  # noqa: F811
    import uvicorn
    from api.main import creer_app
    port = _port()
    serveur_api = uvicorn.Server(uvicorn.Config(creer_app(reglages_test, AssistantGraphe(workflow)),
                                                host="127.0.0.1", port=port, log_level="warning", access_log=False))
    fil = threading.Thread(target=serveur_api.run, daemon=True)
    fil.start()
    for _ in range(100):
        if serveur_api.started:
            break
        time.sleep(0.1)
    yield f"http://127.0.0.1:{port}"
    serveur_api.should_exit = True
    fil.join(timeout=10)


@pytest.fixture(scope="module")
def application(api_graphe):
    port = _port()
    env = {**os.environ, **env_test(), "MAINTIDOC_API_URL": api_graphe, "PYTHONIOENCODING": "utf-8"}
    processus = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", str(port),
                                  "--server.address", "127.0.0.1", "--server.headless", "true"],
                                 cwd=RACINE, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                if urllib.request.urlopen(f"{url}/_stcore/health", timeout=2).read() == b"ok":
                    break
            except OSError:
                time.sleep(0.5)
        yield url
    finally:
        processus.terminate()
        processus.wait(timeout=30)


@pytest.fixture
def page(application):
    with playwright.sync_playwright() as p:
        navigateur = p.chromium.launch(headless=True)
        page = navigateur.new_page(viewport={"width": 1440, "height": 1400})
        page.goto(application)
        page.get_by_label("Identifiant").fill("tech.pompes")
        page.get_by_label("Mot de passe", exact=True).fill(MOTS_DE_PASSE["tech.pompes"])
        page.get_by_role("button", name="Se connecter").click()
        page.wait_for_selector(".st-key-panneau", timeout=60_000)
        yield page
        navigateur.close()


def poser(page, question=PRINCIPALE):
    saisie = page.get_by_placeholder("Décrivez votre problème ou posez votre question…")
    saisie.fill(question)
    saisie.press("Enter")
    page.get_by_role("button", name="Approuver et créer").wait_for(timeout=120_000)
    try:
        page.locator(".description-ticket").wait_for(timeout=30_000)  # contenu exact visible avant l'approbation
    except Exception:
        page.screenshot(path=str(RACINE / ".cache" / "tmp" / "echec_interface.png"))
        raise
    assert page.locator(".description-ticket").count() == 1
    assert "POMPE-001" in page.locator(".rubrique.brouillon").inner_text()


def numero(page):
    """Numéro affiché dans le bloc « Ticket créé » et dans le message de succès (le même)."""
    trouves = set(re.findall(r"TCK-\d+", page.locator(".rubrique.cree .ticket-cree").inner_text()))
    message = set(re.findall(r"TCK-\d+", page.locator("[data-testid='stAlertContentSuccess']").inner_text()))
    assert len(trouves) == 1 and trouves == message
    return trouves.pop()


def test_approuver(page):
    avant = tickets()
    poser(page)
    page.get_by_role("button", name="Approuver et créer").click()
    page.get_by_text("créé.", exact=False).first.wait_for(timeout=60_000)
    ticket_id = numero(page)
    assert ticket_en_base(ticket_id)["equipment_id"] == "POMPE-001" and tickets() == avant + 1
    assert page.get_by_role("button", name="Approuver et créer").count() == 0


def test_modifier_puis_approuver(page):
    avant = tickets()
    poser(page)
    page.get_by_role("button", name="Modifier").click()
    page.get_by_label("Titre").fill("Voyant orange clignotant – POMPE-001 (modifié)")
    page.get_by_label("Description").fill("Contrôler la vanne d'aspiration et le niveau de la bâche.")
    page.get_by_role("button", name="Enregistrer les modifications").click()
    page.get_by_text("Brouillon modifié").wait_for(timeout=60_000)
    assert "(modifié)" in page.locator(".rubrique.brouillon").inner_text() and tickets() == avant
    page.get_by_role("button", name="Approuver et créer").click()
    page.locator(".rubrique.cree").wait_for(timeout=60_000)
    ticket_id = numero(page)
    en_base = ticket_en_base(ticket_id)
    assert en_base["titre"] == "Voyant orange clignotant – POMPE-001 (modifié)" and tickets() == avant + 1
    assert en_base["description"] == "Contrôler la vanne d'aspiration et le niveau de la bâche."


def test_refuser(page):
    avant = tickets()
    poser(page)
    page.get_by_role("button", name="Refuser").click()
    page.locator(".rubrique.refuse").wait_for(timeout=60_000)
    assert "Aucun ticket n'a été créé" in page.locator(".rubrique.refuse").inner_text()
    assert page.get_by_role("button", name="Approuver et créer").count() == 0 and tickets() == avant
