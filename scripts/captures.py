"""Captures d'écran de la vraie application MaintiDoc (Playwright, Chromium headless).

Lancer :  uv run python scripts/captures.py          (toutes les captures)
          uv run python scripts/captures.py 09       (seulement celles dont le numéro est donné)
          (une fois : uv run playwright install chromium)

Le script démarre l'application sur le port 8502 (sauf si elle tourne déjà), pose de vraies questions
à l'agent, attend la fin réelle de chaque réponse (jusqu'à 10 minutes), puis enregistre :
  docs/captures/04_question_reponse.png   question de maintenance, réponse, source et extrait du manuel
  docs/captures/05_figure.png             réponse qui affiche une figure
  docs/captures/06_recherche_image.png    recherche par image et ses résultats
  docs/captures/07_parametres.png         manuels indexés et chargement d'un PDF (fichier choisi, non réindexé)
  docs/captures/08_panne.png              question de panne : lignes du tableau de dépannage et consigne
  docs/captures/09_documents.png          liste des documents indexés (corpus réel et fictif)
  docs/captures/10_profil_moteurs.png     même question posée par le technicien moteurs…
  docs/captures/10_profil_pompes.png      … et par le technicien pompes (document interdit)
Les captures 04 à 09 sont faites avec le profil responsable (tous les documents).
Il arrête à la fin l'application qu'il a démarrée.
"""
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

RACINE = Path(__file__).resolve().parent.parent
DOSSIER = RACINE / "docs" / "captures"
PORT = 8502
URL = f"http://127.0.0.1:{PORT}"
ATTENTE_REPONSE = 10 * 60 * 1000          # 10 minutes, en millisecondes
QUESTION_MAINTENANCE = "Quelle quantité d'huile faut-il pour un moteur submersible de carcasse 210TY ?"
QUESTION_PANNE = "Le moteur ne démarre pas, que dois-je vérifier ?"
QUESTION_FIGURE = "Montre-moi le schéma de la fondation de la pompe."
QUESTION_PROFILS = "Quel est l'intervalle de regraissage du moteur MTR207 ?"
PDF_CHARGE = RACINE / "data" / "pdf" / "attention_is_all_you_need.pdf"
FIGURE_SOURCE = RACINE / "data" / "images" / "MN408_p12_fig1.png"
PHOTO = RACINE / ".cache" / "photos_test" / "photo_capture.png"   # figure recadrée, non versionnée


def application_prete():
    try:
        return urllib.request.urlopen(f"{URL}/_stcore/health", timeout=2).read() == b"ok"
    except OSError:
        return False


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


def choisir_profil(page, libelle):
    """Paramètres → Profil → libellé du profil (l'application ouvre une nouvelle conversation), puis fermeture."""
    page.get_by_role("button", name="Paramètres").click()
    page.locator("[data-testid='stPopoverBody'] [data-testid='stSelectbox']").first.click()
    page.get_by_role("option", name=libelle, exact=True).click()
    attendre_application(page)
    page.keyboard.press("Escape")
    page.wait_for_timeout(800)
    attendre_application(page)


def main(voulues=()):
    voulu = lambda numero: not voulues or numero in voulues
    DOSSIER.mkdir(parents=True, exist_ok=True)
    PHOTO.parent.mkdir(parents=True, exist_ok=True)
    image = Image.open(FIGURE_SOURCE).convert("RGB")
    l, h = image.size
    image.crop((int(l * .12), int(h * .12), int(l * .88), int(h * .88))).save(PHOTO)

    processus = demarrer_application()
    try:
        with sync_playwright() as p:
            navigateur = p.chromium.launch(headless=True)
            page = navigateur.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            page.goto(URL)
            attendre_application(page)
            if any(voulu(n) for n in ("04", "05", "06", "07", "08", "09")):
                choisir_profil(page, "Responsable (tout)")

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
            navigateur.close()
    finally:
        if processus:                       # n'arrêter que l'application démarrée par ce script
            processus.terminate()
            processus.wait(timeout=30)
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
    page.set_viewport_size({"width": 1440, "height": 1500})    # les autres figures en entier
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
    page.set_viewport_size({"width": 1440, "height": 1450})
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
    for libelle, fichier in (("Technicien moteurs", "10_profil_moteurs.png"), ("Technicien pompes", "10_profil_pompes.png")):
        choisir_profil(page, libelle)               # nouvelle conversation à chaque changement de profil
        poser(page, QUESTION_PROFILS, 1)
        montrer(page, ".st-key-chat .q")
        page.screenshot(path=DOSSIER / fichier)


if __name__ == "__main__":
    main(sys.argv[1:])
