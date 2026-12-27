"""Démonstration de bout en bout de l'étape 3 (livrable L3.6), avec les vrais services.

Lancer :  uv run python scripts/demo_etape3.py
          (une fois : uv run playwright install chromium)

Démarre, s'ils ne tournent pas déjà, l'API (port 8000), le serveur MCP de démonstration (port 8765) et
l'interface (port 8502), puis joue dans la vraie interface (Playwright, Chromium headless) :
  1. technicien pompes : question sur un voyant de POMPE-001 avec historique → brouillon de ticket ;
  2. modification du titre, puis approbation → ticket créé par le serveur MCP, numéro réel affiché ;
  3. le ticket apparaît dans les tickets ouverts de POMPE-001 (nouvelle demande, lue par MCP) ;
  4. refus d'un autre brouillon (POMPE-003) → aucun ticket ;
  5. accès interdit : le technicien moteurs ne trouve pas POMPE-001, et ne peut pas lire le brouillon d'un autre.
Captures : docs/captures/18_brouillon_boutons.png, 19_ticket_cree.png, 20_refus.png ; résumé :
docs/resultats_demo_etape3.json. À la fin, supprime SEULEMENT les tickets que la démonstration a créés, et arrête
seulement les services qu'elle a démarrés. Les mots de passe sont lus dans l'environnement ou .env, jamais affichés.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "scripts"))

from captures import (COMPTES, DOSSIER, URL, URL_API, attendre_application, demarrer_api,  # noqa: E402
                      demarrer_application, demarrer_mcp, se_connecter, se_deconnecter)

QUESTION_BROUILLON = ("Que signifie le voyant orange clignotant de POMPE-001 ? Consulte les dernières interventions "
                      "et prépare un ticket.")
QUESTION_TICKETS = "Consulte l'historique et les tickets ouverts de POMPE-001."
QUESTION_REFUS = "Que signifie le voyant rouge fixe de POMPE-003 ? Consulte l'historique et prépare un ticket."
QUESTION_INTERDITE = "Consulte l'historique de POMPE-001 et prépare un ticket."
TITRE_MODIFIE = "Voyant orange clignotant – POMPE-001 : contrôler l'aspiration"
RESULTATS = RACINE / "docs" / "resultats_demo_etape3.json"
ATTENTE = 10 * 60 * 1000


def poser(page, question, attendu):
    """Question dans le chat ; attend l'élément attendu de la réponse (jusqu'à 10 minutes)."""
    debut = time.time()
    saisie = page.get_by_placeholder("Décrivez votre problème ou posez votre question…")
    saisie.fill(question)
    saisie.press("Enter")
    page.wait_for_function(f"() => document.querySelectorAll('.r').length >= {attendu}", timeout=ATTENTE)
    attendre_application(page)
    return round(time.time() - debut, 1)


def montrer(page, selecteur):
    page.evaluate("s => { const e = [...document.querySelectorAll(s)].pop(); if (e) e.scrollIntoView({block: 'start'}); }",
                  selecteur)
    page.wait_for_timeout(600)


def connexion_api(identifiant):
    r = httpx.post(f"{URL_API}/auth/login", json={"identifiant": identifiant,
                                                  "mot_de_passe": os.environ[COMPTES[identifiant]]}, timeout=30)
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def brouillons(entete):
    return httpx.get(f"{URL_API}/brouillons", headers=entete, timeout=30).json()


def supprimer_tickets(ids):
    """Supprime seulement les tickets créés par la démonstration (identifiants relevés pendant la démonstration)."""
    if not ids:
        return 0
    from sqlalchemy import text
    from mcp_maintenance.base import moteur
    schema = os.getenv("MAINTIDOC_MCP_SCHEMA", "maintenance")
    with moteur().begin() as c:
        return c.execute(text(f"DELETE FROM {schema}.tickets WHERE ticket_id = ANY(:ids) AND auteur = 'tech.pompes'"),
                         {"ids": list(ids)}).rowcount


def main():
    load_dotenv(RACINE / ".env")
    DOSSIER.mkdir(parents=True, exist_ok=True)
    api, mcp = demarrer_api(), demarrer_mcp()
    application = demarrer_application()
    crees, resume = [], {"etapes": []}
    try:
        with sync_playwright() as p:
            navigateur = p.chromium.launch(headless=True)
            page = navigateur.new_page(viewport={"width": 1440, "height": 1900})
            page.goto(URL)
            attendre_application(page)
            se_connecter(page, "tech.pompes")
            pompes = connexion_api("tech.pompes")
            avant = {b["demande_id"] for b in brouillons(pompes)}

            # 1. Question sur un voyant avec historique : brouillon en attente, trois actions
            duree = poser(page, QUESTION_BROUILLON, 1)
            page.get_by_role("button", name="Approuver et créer").wait_for(timeout=ATTENTE)
            texte = page.locator(".r").last.inner_text()
            resume["etapes"].append({"etape": "brouillon", "duree_s": duree, "historique": "Historique de" in texte,
                                     "brouillon": page.locator(".rubrique.brouillon").count() == 1})
            nouveaux = [b["demande_id"] for b in brouillons(pompes) if b["demande_id"] not in avant]
            montrer(page, ".rubrique.brouillon")
            page.screenshot(path=DOSSIER / "18_brouillon_boutons.png")
            print(f"1. brouillon affiché ({duree} s)")

            # 2. Modification, puis approbation : numéro réel après la réponse du serveur MCP
            page.get_by_role("button", name="Modifier").click()
            page.get_by_label("Titre").fill(TITRE_MODIFIE)
            page.get_by_role("button", name="Enregistrer les modifications").click()
            page.get_by_text("Brouillon modifié").wait_for(timeout=60_000)
            page.get_by_role("button", name="Approuver et créer").click()
            page.locator(".rubrique.cree").wait_for(timeout=120_000)
            attendre_application(page)
            numero = re.search(r"TCK-\d+", page.locator(".rubrique.cree .ticket-cree").inner_text()).group(0)
            crees.append(numero)
            montrer(page, ".rubrique.cree")
            page.screenshot(path=DOSSIER / "19_ticket_cree.png")
            resume["etapes"].append({"etape": "modification et approbation", "ticket": numero,
                                     "titre_modifie": TITRE_MODIFIE in page.locator(".rubrique.cree").inner_text()})
            print(f"2. ticket {numero} créé")

            # 3. Le ticket est dans les tickets ouverts de POMPE-001 (nouvelle demande, lue par MCP)
            poser(page, QUESTION_TICKETS, 2)
            visible = numero in page.locator(".r").last.inner_text()
            resume["etapes"].append({"etape": "ticket dans l'historique", "visible": visible})
            print(f"3. {numero} {'visible' if visible else 'ABSENT'} dans les tickets ouverts")

            # 4. Refus d'un autre brouillon
            poser(page, QUESTION_REFUS, 3)
            page.get_by_role("button", name="Refuser").last.wait_for(timeout=ATTENTE)
            page.get_by_role("button", name="Refuser").last.click()
            page.locator(".rubrique.refuse").wait_for(timeout=60_000)
            attendre_application(page)
            montrer(page, ".rubrique.refuse")
            page.screenshot(path=DOSSIER / "20_refus.png")
            resume["etapes"].append({"etape": "refus", "refuse": page.locator(".rubrique.refuse").count() == 1})
            print("4. second brouillon refusé")

            # 5. Accès interdit
            se_deconnecter(page)
            se_connecter(page, "tech.moteurs")
            poser(page, QUESTION_INTERDITE, 1)
            interdit = "Je ne trouve pas l'équipement POMPE-001" in page.locator(".r").last.inner_text()
            moteurs = connexion_api("tech.moteurs")
            refus_api = [httpx.get(f"{URL_API}/brouillons/{d}", headers=moteurs, timeout=30).status_code
                         for d in nouveaux]
            resume["etapes"].append({"etape": "accès interdit", "equipement_introuvable": interdit,
                                     "brouillon_d_un_autre": refus_api})
            print(f"5. accès interdit : {interdit}, brouillons d'un autre → {refus_api}")
            navigateur.close()
    finally:
        supprimes = supprimer_tickets(crees)
        resume.update(tickets_crees=crees, tickets_supprimes=supprimes)
        RESULTATS.write_text(json.dumps(resume, ensure_ascii=False, indent=1), encoding="utf-8")
        for demarre in (application, mcp, api):           # seulement ce que ce script a démarré
            if demarre:
                demarre.terminate()
                demarre.wait(timeout=30)
    print(f"Tickets créés puis supprimés : {crees} ({supprimes}). Résumé : {RESULTATS}")


if __name__ == "__main__":
    main()
