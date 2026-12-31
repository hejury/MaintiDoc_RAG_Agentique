"""Captures d'écran de la vraie application MaintiDoc (Playwright, Chromium headless).

Lancer :  uv run python scripts/captures.py          (toutes les captures)
          uv run python scripts/captures.py 09       (seulement celles dont le numéro est donné)
          (une fois : uv run playwright install chromium)

Le script démarre l'API sur le port 8000, le serveur MCP de démonstration sur le port 8765 et l'application sur le
port 8502 (sauf s'ils tournent déjà),
se connecte avec les comptes de démonstration (mots de passe lus dans les variables MAINTIDOC_MDP_* ou .env,
jamais affichés ni saisis avant une capture), pose de vraies questions à l'agent, attend la fin réelle de
chaque réponse (jusqu'à 10 minutes), puis enregistre :
  docs/captures/04_question_reponse.png   question de maintenance, réponse, source et extrait du manuel
  docs/captures/05_figure.png             réponse qui affiche une figure
  docs/captures/06_recherche_image.png    recherche par image et ses résultats
  docs/captures/07_parametres.png         manuels indexés et chargement d'un PDF (fichier choisi, non réindexé)
  docs/captures/08_panne.png              question de panne : lignes du tableau de dépannage et consigne
  docs/captures/09_documents.png          liste des documents indexés (corpus réel et fictif)
  docs/captures/10_profil_moteurs.png     même question posée par le technicien moteurs…
  docs/captures/10_profil_pompes.png      … et par le technicien pompes (document interdit)
  docs/captures/11_connexion.png          page de connexion (identifiant saisi, mot de passe vide)
  docs/captures/12_api_docs.png           documentation de l'API (/docs)
  docs/captures/13_reponse_connecte.png   réponse après connexion du technicien moteurs
  docs/captures/14_photo_reponse.png      question avec photo (simulée) : réponse sourcée
  docs/captures/15_photo_clarification.png photo des voyants seuls (simulée) : question de clarification
  docs/captures/16_voyant_texte.png       question écrite sur un voyant, sans photo (technicien pompes)
  docs/captures/17_workflow_brouillon.png voyant de POMPE-001, historique MCP et brouillon de ticket en attente
Les captures 04 à 09 sont faites avec le compte responsable (tous les documents).
Il arrête à la fin l'API, le serveur MCP et l'application qu'il a démarrés.
"""
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image
from playwright.sync_api import sync_playwright

RACINE = Path(__file__).resolve().parent.parent
DOSSIER = RACINE / "docs" / "captures"
PORT = 8502
URL = f"http://127.0.0.1:{PORT}"
URL_API = "http://127.0.0.1:8000"
COMPTES = {"tech.moteurs": "MAINTIDOC_MDP_MOTEURS", "tech.pompes": "MAINTIDOC_MDP_POMPES",
           "responsable": "MAINTIDOC_MDP_RESPONSABLE"}
ATTENTE_REPONSE = 10 * 60 * 1000          # 10 minutes, en millisecondes
# Captures faites sur les manuels fictifs seulement : aucune page ni figure des manuels ABB et Pentair publiée.
QUESTION_MAINTENANCE = "Quelle est la puissance nominale du moteur MTR203 ?"
QUESTION_PANNE = "Les roulements du moteur MTR210 font du bruit, que faire ?"
QUESTION_FIGURE = "Je voudrais voir le schéma d'installation de la pompe PMP309."
QUESTION_PROFILS = "Quel est l'intervalle de regraissage du moteur MTR207 ?"
QUESTION_WORKFLOW = ("Que signifie le voyant orange clignotant de POMPE-001 ? Consulte les dernières interventions "
                     "et prépare un ticket.")
URL_MCP = f"http://127.0.0.1:{os.getenv('MAINTIDOC_MCP_PORT', '8765')}/mcp"
QUESTION_VOYANT = "Le voyant orange clignote sur la PMP310, qu'est-ce que ça veut dire ?"
PDF_CHARGE = RACINE / "data" / "pdf" / "attention_is_all_you_need.pdf"
FIGURE_SOURCE = RACINE / "data" / "images" / "MTR204_v1_p2_img1.png"   # figure d'un manuel fictif
PHOTO = RACINE / ".cache" / "photos_test" / "photo_capture.png"   # figure recadrée, non versionnée
PHOTOS_SIMULEES = RACINE / "tests" / "photos"                       # photos simulées (scripts/photos_test.py)


def application_prete():
    try:
        return urllib.request.urlopen(f"{URL}/_stcore/health", timeout=2).read() == b"ok"
    except OSError:
        return False


def api_prete():
    try:
        return urllib.request.urlopen(f"{URL_API}/health", timeout=5).status == 200
    except OSError:
        return False


def demarrer_api():
    if api_prete():
        return None
    processus = subprocess.Popen([sys.executable, "-m", "api"], cwd=RACINE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(180):
        if api_prete():
            return processus
        if processus.poll() is not None:
            raise RuntimeError("L'API n'a pas démarré : vérifiez MAINTIDOC_JWT_SECRET dans .env")
        time.sleep(1)
    processus.terminate()
    raise RuntimeError("L'API n'a pas démarré sur le port 8000")


def mcp_pret():
    try:
        urllib.request.urlopen(URL_MCP, timeout=2)
    except urllib.error.HTTPError:          # 401 sans jeton : le serveur répond
        return True
    except OSError:
        return False
    return True


def demarrer_mcp():
    if mcp_pret():
        return None
    processus = subprocess.Popen([sys.executable, "-m", "mcp_maintenance"], cwd=RACINE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        if mcp_pret():
            return processus
        if processus.poll() is not None:
            raise RuntimeError("Le serveur MCP n'a pas démarré : vérifiez MAINTIDOC_APPROVAL_SECRET")
        time.sleep(1)
    processus.terminate()
    raise RuntimeError("Le serveur MCP n'a pas démarré")


def demarrer_application():
    if application_prete():
        return None
    processus = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", str(PORT),
         "--server.address", "127.0.0.1", "--server.headless", "true"],
        cwd=RACINE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(90):
        if application_prete():
            return processus
        time.sleep(1)
    processus.terminate()
    raise RuntimeError("L'application n'a pas démarré sur le port 8502")


def attendre_application(page):
    """Attendre que Streamlit ait fini d'exécuter le script (plus d'indicateur « Running »)."""
    page.wait_for_selector("[data-testid='stApp']", timeout=60_000)
    page.wait_for_function(
        "() => !document.querySelector(\"[data-testid='stStatusWidget']\")?.innerText.includes('Running')",
        timeout=ATTENTE_REPONSE)
    page.wait_for_timeout(1500)


def poser(page, question, nombre_reponses):
    """Envoyer une question dans le chat et attendre que la réponse soit affichée."""
    saisie = page.get_by_placeholder("Décrivez votre problème ou posez votre question…")
    saisie.fill(question)
    saisie.press("Enter")
    debut = time.time()
    page.wait_for_function(f"() => document.querySelectorAll('.r').length >= {nombre_reponses}",
                           timeout=ATTENTE_REPONSE)
    attendre_application(page)
    print(f"  réponse affichée en {time.time() - debut:.0f} s")


def montrer(page, selecteur, bloc="start"):
    """Faire défiler le fil de conversation jusqu'au dernier élément qui correspond au sélecteur."""
    page.evaluate("([s, b]) => { const e = [...document.querySelectorAll(s)].pop(); if (e) e.scrollIntoView({block: b}); }",
                  [selecteur, bloc])
    page.wait_for_timeout(800)


def se_connecter(page, identifiant):
    """Page de connexion : identifiant, mot de passe (variable d'environnement), « Se connecter »."""
    page.get_by_label("Identifiant").fill(identifiant)
    page.get_by_label("Mot de passe", exact=True).fill(os.environ[COMPTES[identifiant]])
    page.get_by_role("button", name="Se connecter").click()
    page.wait_for_selector(".st-key-panneau", timeout=60_000)
    attendre_application(page)


def se_deconnecter(page):
    page.keyboard.press("Escape")                     # volet des paramètres resté ouvert : refermé d'abord
    page.wait_for_timeout(500)
    page.get_by_role("button", name="Paramètres").click()
    page.get_by_role("button", name="Se déconnecter").click()
    page.wait_for_selector(".st-key-connexion", timeout=60_000)
    attendre_application(page)


def main(voulues=()):
    voulu = lambda numero: not voulues or numero in voulues
    DOSSIER.mkdir(parents=True, exist_ok=True)
    PHOTO.parent.mkdir(parents=True, exist_ok=True)
    image = Image.open(FIGURE_SOURCE).convert("RGB")
    l, h = image.size
    image.crop((int(l * .12), int(h * .12), int(l * .88), int(h * .88))).save(PHOTO)

    load_dotenv(RACINE / ".env")
    api = demarrer_api()
    mcp = demarrer_mcp() if voulu("17") else None
    processus = demarrer_application()
    try:
        with sync_playwright() as p:
            navigateur = p.chromium.launch(headless=True)
            page = navigateur.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            if voulu("12"):
                capture_12(page)
            page.goto(URL)
            attendre_application(page)
            if voulu("11"):
                capture_11(page)
            if any(voulu(n) for n in ("04", "05", "06", "07", "08", "09")):
                se_connecter(page, "responsable")

            if voulu("04"):
                capture_04(page)
            if voulu("08"):
                capture_08(page)
            if voulu("05"):
                capture_05(page)
            if voulu("06"):
                capture_06(page)
            if voulu("07"):
                capture_07(page)
            if voulu("09"):
                capture_09(page)
            if voulu("10"):
                capture_10(page)
            if voulu("13"):
                capture_13(page)
            if voulu("14"):
                capture_14(page)
            if voulu("15"):
                capture_15(page)
            if voulu("16"):
                capture_16(page)
            if voulu("17"):
                capture_17(page)
            navigateur.close()
    finally:
        for demarre in (processus, mcp, api):     # n'arrêter que ce que ce script a démarré
            if demarre:
                demarre.terminate()
                demarre.wait(timeout=30)
    print("Captures enregistrées dans", DOSSIER)


def capture_04(page):
    print("04 : question de maintenance")
    poser(page, QUESTION_MAINTENANCE, 1)
    montrer(page, ".st-key-chat .q")
    page.screenshot(path=DOSSIER / "04_question_reponse.png")


def capture_08(page):
    print("08 : question de panne")
    page.get_by_role("button", name="Nouvelle conversation").click()
    attendre_application(page)
    poser(page, QUESTION_PANNE, 1)
    montrer(page, ".st-key-chat .q")
    page.screenshot(path=DOSSIER / "08_panne.png", full_page=True)


def capture_05(page):
    print("05 : réponse avec figure")
    page.get_by_role("button", name="Nouvelle conversation").click()
    attendre_application(page)
    poser(page, QUESTION_FIGURE, 1)
    page.wait_for_selector(".st-key-chat [data-testid='stImage'] img", timeout=60_000)
    page.wait_for_function("() => [...document.querySelectorAll('.st-key-chat img')].every(i => i.complete)")
    montrer(page, ".st-key-chat .q")          # question, réponse et figure ensemble
    page.screenshot(path=DOSSIER / "05_figure.png")


def capture_06(page):
    print("06 : recherche par image")
    page.set_viewport_size({"width": 1440, "height": 1900})    # les autres figures en entier
    page.get_by_role("button", name="Recherche par image").click()
    attendre_application(page)
    page.locator("input[type='file']").first.set_input_files(PHOTO)
    page.wait_for_function("() => document.querySelectorAll('.resultat').length >= 3",
                           timeout=ATTENTE_REPONSE)
    attendre_application(page)
    page.wait_for_function("() => [...document.querySelectorAll('img')].every(i => i.complete)")
    page.screenshot(path=DOSSIER / "06_recherche_image.png", full_page=True)


def capture_07(page):
    print("07 : paramètres")
    page.set_viewport_size({"width": 1440, "height": 1600})
    page.get_by_role("button", name="Nouvelle conversation").click()
    attendre_application(page)
    page.get_by_role("button", name="Paramètres").click()
    page.wait_for_selector(".manuels", timeout=30_000)
    page.wait_for_timeout(1000)
    # chargement d'un PDF : le fichier est choisi, mais « Indexer ce document » n'est pas cliqué
    page.locator("[data-testid='stPopoverBody'] input[type='file']").set_input_files(PDF_CHARGE)
    page.get_by_role("button", name="Indexer ce document").wait_for(timeout=30_000)
    page.wait_for_timeout(1000)
    page.screenshot(path=DOSSIER / "07_parametres.png")


def capture_09(page):
    print("09 : liste des documents")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.get_by_role("button", name="Nouvelle conversation").click()
    attendre_application(page)
    page.get_by_role("button", name="Paramètres").click()
    page.wait_for_selector(".manuels", timeout=30_000)
    # pour la capture seulement : la liste et le volet qui la contient s'affichent en entier, sans défilement
    hauteur = page.evaluate("""() => {
        let e = document.querySelector('.manuels');
        for (; e && e !== document.body; e = e.parentElement) { e.style.maxHeight = 'none'; e.style.overflow = 'visible'; }
        return document.querySelector('.manuels').scrollHeight; }""")
    page.set_viewport_size({"width": 1440, "height": int(hauteur) + 900})
    page.wait_for_timeout(1500)
    page.locator(".manuels").screenshot(path=DOSSIER / "09_documents.png")


def capture_10(page):
    print("10 : même question, deux profils")
    page.set_viewport_size({"width": 1440, "height": 900})
    for identifiant, fichier in (("tech.moteurs", "10_profil_moteurs.png"), ("tech.pompes", "10_profil_pompes.png")):
        if page.locator(".st-key-panneau").count():
            se_deconnecter(page)
        se_connecter(page, identifiant)             # nouvelle conversation à chaque connexion
        poser(page, QUESTION_PROFILS, 1)
        montrer(page, ".st-key-chat .q")
        page.screenshot(path=DOSSIER / fichier)


def capture_11(page):
    print("11 : page de connexion")
    page.get_by_label("Identifiant").fill("tech.moteurs")     # le mot de passe reste vide sur la capture
    page.wait_for_timeout(500)
    page.screenshot(path=DOSSIER / "11_connexion.png")
    page.get_by_label("Identifiant").fill("")


def capture_12(page):
    print("12 : documentation de l'API")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(f"{URL_API}/docs")
    page.wait_for_selector(".opblock", timeout=60_000)
    page.wait_for_timeout(1500)
    page.screenshot(path=DOSSIER / "12_api_docs.png", full_page=True)


def capture_13(page):
    print("13 : réponse après connexion")
    page.set_viewport_size({"width": 1440, "height": 900})
    if page.locator(".st-key-panneau").count():
        se_deconnecter(page)
    se_connecter(page, "tech.moteurs")
    poser(page, QUESTION_MAINTENANCE, 1)
    montrer(page, ".st-key-chat .q")
    page.screenshot(path=DOSSIER / "13_reponse_connecte.png")


def poser_avec_photo(page, question, photo, nombre_reponses):
    """Joindre une photo dans la zone de saisie (chat_input avec fichier), écrire la question et l'envoyer."""
    page.locator("[data-testid='stChatInput'] input[type='file']").set_input_files(str(photo))
    page.wait_for_timeout(2000)                       # la photo apparaît dans la zone de saisie
    poser(page, question, nombre_reponses)


def capture_photo(page, fichier, question, nom):
    page.set_viewport_size({"width": 1440, "height": 1250})
    if page.locator(".st-key-panneau").count():
        se_deconnecter(page)
    se_connecter(page, "tech.moteurs")
    poser_avec_photo(page, question, PHOTOS_SIMULEES / fichier, 1)
    montrer(page, ".st-key-chat .q")
    page.screenshot(path=DOSSIER / nom)


def capture_14(page):
    print("14 : question avec photo, réponse sourcée")
    capture_photo(page, "simulee_01_mtr201_perspective.jpg",
                  "Le voyant orange est allumé sur ce panneau, qu'est-ce que ça veut dire ?", "14_photo_reponse.png")


def capture_15(page):
    print("15 : photo des voyants seuls, clarification")
    capture_photo(page, "simulee_08_mtr201_voyants_seuls.jpg",
                  "Le voyant orange est allumé, qu'est-ce que ça veut dire ?", "15_photo_clarification.png")


def capture_16(page):
    print("16 : question écrite sur un voyant, sans photo")
    page.set_viewport_size({"width": 1440, "height": 1100})
    if page.locator(".st-key-panneau").count():
        se_deconnecter(page)
    se_connecter(page, "tech.pompes")
    poser(page, QUESTION_VOYANT, 1)
    montrer(page, ".st-key-chat .q")
    page.screenshot(path=DOSSIER / "16_voyant_texte.png")


def capture_17(page):
    print("17 : workflow LangGraph, historique MCP et brouillon de ticket en attente de validation")
    page.set_viewport_size({"width": 1440, "height": 1900})
    if page.locator(".st-key-panneau").count():
        se_deconnecter(page)
    se_connecter(page, "tech.pompes")
    poser(page, QUESTION_WORKFLOW, 1)
    montrer(page, ".st-key-chat .q")
    page.screenshot(path=DOSSIER / "17_workflow_brouillon.png")


if __name__ == "__main__":
    main(sys.argv[1:])
