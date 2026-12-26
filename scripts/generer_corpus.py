"""Génère le corpus fictif de MaintiDoc : 13 moteurs (MTR201 à MTR213, dont MTR205 en v1 et v2) et 13 pompes
(PMP301 à PMP313), en anglais comme les manuels réels, à partir de data/corpus/fiches.json.

Lancer :  uv run python scripts/generer_corpus.py

Toutes les valeurs viennent de data/corpus/fiches.json (le même fichier sert aux questions de test). Les PDF sont
écrits dans data/pdf/<référence>_v<version>.pdf. Chaque page porte « Fictional document - for educational use », la
référence, la version et le numéro de page. Les fabricants sont inventés.

Mise en page reprise des manuels réels, pour que l'extraction les traite de la même façon :
- tableaux à bordures (find_tables), dépannage en colonnes Symptom / Possible Causes / Possible Solutions, symptôme
  écrit une seule fois pour ses lignes ; un tableau coupé par un saut de page répète son en-tête ;
- figures en images, avec une légende « Figure N-N Titre » juste en dessous ;
- consigne de sécurité « WARNING: … disconnect … ».
"""
import io
import json
import sys
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont

RACINE = Path(__file__).resolve().parent.parent
FICHES = RACINE / "data" / "corpus" / "fiches.json"
DOSSIER_PDF = RACINE / "data" / "pdf"

LARGEUR, HAUTEUR = 595, 842          # A4, en points
MARGE, HAUT, BAS = 50, 78, 790
POLICE, GRAS = "helv", "hebo"
MENTION = "Fictional document - for educational use"

LIBELLES_MOTEUR = [
    ("rated_power_kw", "Rated power", "kW"), ("rated_voltage_v", "Rated voltage", "V"),
    ("frequency_hz", "Frequency", "Hz"), ("rated_speed_rpm", "Rated speed", "rpm"),
    ("rated_current_a", "Rated current at 400 V", "A"), ("frame_size", "Frame size", ""),
    ("insulation_class", "Insulation class", ""), ("protection", "Degree of protection", ""),
    ("weight_kg", "Weight", "kg"), ("bearing_drive_end", "Drive-end bearing", ""),
    ("grease_type", "Bearing grease", ""), ("grease_per_bearing_g", "Grease quantity per bearing", "g"),
    ("regrease_interval_h", "Regreasing interval", "operating hours"),
    ("max_ambient_c", "Maximum ambient temperature", "°C"), ("max_altitude_m", "Maximum altitude", "m"),
    ("insulation_min_mohm", "Minimum insulation resistance (500 V DC)", "MOhm"),
    ("vibration_limit_mm_s", "Vibration limit (RMS)", "mm/s"),
]
LIBELLES_POMPE = [
    ("nominal_flow_m3h", "Nominal flow", "m3/h"), ("nominal_head_m", "Nominal head", "m"),
    ("min_flow_m3h", "Minimum continuous flow", "m3/h"), ("speed_rpm", "Speed", "rpm"),
    ("motor_power_kw", "Motor power", "kW"), ("max_operating_pressure_bar", "Maximum operating pressure", "bar"),
    ("max_fluid_temp_c", "Maximum fluid temperature", "°C"), ("npsh_required_m", "NPSH required", "m"),
    ("impeller_diameter_mm", "Impeller diameter", "mm"), ("seal_type", "Shaft seal", ""),
    ("wear_ring_max_clearance_mm", "Maximum wear ring clearance", "mm"),
    ("bearing_oil_change_h", "Bearing oil change interval", "operating hours"),
    ("oil_volume_l", "Bearing housing oil volume", "L"),
]


# ---------- Mise en page ----------
class Document:
    """Écrit le PDF de haut en bas ; une nouvelle page commence quand la place manque."""

    def __init__(self, fiche):
        self.fiche, self.pdf, self.page, self.y = fiche, pymupdf.open(), None, 0
        self.nouvelle_page()

    def nouvelle_page(self):
        self.page = self.pdf.new_page(width=LARGEUR, height=HAUTEUR)
        f = self.fiche
        self.page.insert_text((MARGE, 40), f"{f['fabricant']}  |  {f['reference']}  |  Version {f['version']}",
                              fontname=POLICE, fontsize=8.5, color=(0.35, 0.35, 0.35))
        self.page.draw_line((MARGE, 50), (LARGEUR - MARGE, 50), color=(0.6, 0.6, 0.6), width=0.6)
        self.y = HAUT

    def place(self, hauteur):
        if self.y + hauteur > BAS:
            self.nouvelle_page()

    @staticmethod
    def lignes(texte, largeur, taille, police=POLICE):
        """Découpe un texte en lignes qui tiennent dans la largeur donnée."""
        lignes, courante = [], ""
        for mot in str(texte).split():
            essai = f"{courante} {mot}".strip()
            if pymupdf.get_text_length(essai, fontname=police, fontsize=taille) <= largeur:
                courante = essai
            else:
                lignes.append(courante)
                courante = mot
        return lignes + [courante] if courante else lignes or [""]

    def paragraphe(self, texte, taille=10, police=POLICE, avant=0, apres=6, retrait=0):
        lignes = self.lignes(texte, LARGEUR - 2 * MARGE - retrait, taille, police)
        hauteur = len(lignes) * taille * 1.3
        self.place(hauteur + avant)
        self.y += avant
        for ligne in lignes:
            self.y += taille * 1.3
            self.page.insert_text((MARGE + retrait, self.y - taille * 0.3), ligne, fontname=police, fontsize=taille)
        self.y += apres

    def titre(self, texte, suite=40):
        """Titre de section ; « suite » : hauteur de ce qui le suit, gardée sur la même page."""
        self.place(30 + min(suite, BAS - HAUT - 30))
        self.paragraphe(texte, taille=12.5, police=GRAS, avant=8, apres=4)

    def hauteur_tableau(self, entete, lignes, largeurs):
        """Place à garder pour le début d'un tableau : tout le tableau s'il tient sur une page, sinon son
        en-tête et sa première ligne."""
        largeurs = [l * (LARGEUR - 2 * MARGE) for l in largeurs]
        h = lambda cellules, police: max(len(self.lignes(c, w - 8, 9, police)) for c, w in zip(cellules, largeurs)) \
            * 9 * 1.25 + 8
        total = 14 + h(entete, GRAS) + sum(h(l, POLICE) for l in lignes)
        return total if total <= BAS - HAUT else 14 + h(entete, GRAS) + h(lignes[0], POLICE)

    def tableau(self, legende, entete, lignes, largeurs, fusion_premiere=False):
        """Tableau à bordures ; « legende » est écrite au-dessus (« Table 5-1 … »). Avec fusion_premiere, une
        première cellule vide prolonge la cellule du dessus (cellule fusionnée, comme le symptôme des tableaux
        de dépannage des manuels réels) ; après un saut de page, le symptôme est réécrit."""
        taille, pad = 9, 4
        largeurs = [l * (LARGEUR - 2 * MARGE) for l in largeurs]
        groupe = None                                        # haut de la cellule fusionnée en cours

        def hauteur_ligne(cellules, police):
            return max(len(self.lignes(c, w - 2 * pad, taille, police)) for c, w in zip(cellules, largeurs)) \
                * taille * 1.25 + 2 * pad

        def fermer_groupe():
            nonlocal groupe
            if groupe is not None:
                self.page.draw_rect(pymupdf.Rect(MARGE, groupe, MARGE + largeurs[0], self.y), color=(0, 0, 0),
                                    width=0.7)
                groupe = None

        def dessiner(cellules, police, fond=None, fusion=False):
            nonlocal groupe
            h = hauteur_ligne(cellules, police)
            x = MARGE
            for n, (c, w) in enumerate(zip(cellules, largeurs)):
                if fusion and n == 0:                        # cadre dessiné à la fin du groupe
                    if c:
                        fermer_groupe()
                        groupe = self.y
                else:
                    self.page.draw_rect(pymupdf.Rect(x, self.y, x + w, self.y + h), color=(0, 0, 0), fill=fond,
                                        width=0.7)
                yy = self.y + pad
                for ligne in self.lignes(c, w - 2 * pad, taille, police):
                    yy += taille * 1.25
                    self.page.insert_text((x + pad, yy - taille * 0.3), ligne, fontname=police, fontsize=taille)
                x += w
            self.y += h

        total = 14 + hauteur_ligne(entete, GRAS) + sum(hauteur_ligne(l, POLICE) for l in lignes)
        if total <= BAS - HAUT:          # un tableau qui tient sur une page n'est pas coupé
            self.place(total)
        self.place(14 + hauteur_ligne(entete, GRAS) + hauteur_ligne(lignes[0], POLICE))
        self.paragraphe(legende, taille=9.5, police=GRAS, apres=3)
        dessiner(entete, GRAS, fond=(0.88, 0.88, 0.88))
        precedente = ""
        for cellules in lignes:
            if self.y + hauteur_ligne(cellules, POLICE) > BAS:
                fermer_groupe()
                self.nouvelle_page()
                dessiner(entete, GRAS, fond=(0.88, 0.88, 0.88))       # en-tête répété
                if fusion_premiere and not cellules[0]:
                    cellules = [precedente, *cellules[1:]]
            precedente = cellules[0] or precedente
            dessiner(cellules, POLICE, fusion=fusion_premiere)
        fermer_groupe()
        self.y += 10

    def figure(self, image, legende, largeur=360):
        hauteur = largeur * image.height / image.width
        self.place(hauteur + 30)
        x = (LARGEUR - largeur) / 2
        flux = io.BytesIO()
        image.save(flux, format="PNG")
        self.page.insert_image(pymupdf.Rect(x, self.y, x + largeur, self.y + hauteur), stream=flux.getvalue())
        self.y += hauteur + 6
        self.paragraphe(legende, taille=9.5, police=GRAS, apres=10)

    def terminer(self, chemin):
        f, total = self.fiche, len(self.pdf)
        for numero, page in enumerate(self.pdf, start=1):
            page.draw_line((MARGE, 805), (LARGEUR - MARGE, 805), color=(0.6, 0.6, 0.6), width=0.6)
            page.insert_text((MARGE, 820), f"{MENTION}  |  {f['reference']}  |  Version {f['version']}",
                             fontname=POLICE, fontsize=8, color=(0.35, 0.35, 0.35))
            page.insert_text((LARGEUR - MARGE - 60, 820), f"Page {numero} of {total}", fontname=POLICE,
                             fontsize=8, color=(0.35, 0.35, 0.35))
        self.pdf.set_metadata({"title": f["titre"], "author": f["fabricant"], "subject": MENTION})
        self.pdf.save(chemin)
        return total


# ---------- Figures (dessins simples) ----------
def _police(taille, gras=False):
    try:
        return ImageFont.truetype("arialbd.ttf" if gras else "arial.ttf", taille)
    except OSError:
        return ImageFont.load_default()


def panneau(fiche):
    """Panneau de commande : afficheur, trois voyants nommés, boutons."""
    image = Image.new("RGB", (900, 520), "white")
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((20, 20, 880, 500), radius=18, outline="black", width=4, fill=(236, 238, 240))
    d.text((50, 45), f"{fiche['reference']} CONTROL PANEL", font=_police(34, True), fill="black")
    d.rectangle((50, 110, 470, 230), outline="black", width=3, fill=(30, 40, 35))
    code = fiche["alarmes"][0]["code"]
    d.text((75, 135), f"STATUS  {code}", font=_police(52, True), fill=(120, 255, 150))
    couleurs = {"Green": (40, 170, 60), "Orange": (245, 140, 20), "Red": (210, 30, 30)}
    noms = {"Green": "RUN", "Orange": "WARNING", "Red": "FAULT"}
    for n, voyant in enumerate(fiche["voyants"]):
        x = 560 + n * 110
        d.ellipse((x, 120, x + 70, 190), fill=couleurs[voyant["voyant"]], outline="black", width=3)
        d.text((x + 35, 205), noms[voyant["voyant"]], font=_police(24, True), fill="black", anchor="ma")
    for n, (nom, fond) in enumerate((("START", (40, 150, 60)), ("STOP", (200, 40, 40)), ("RESET", (60, 90, 170)))):
        x = 60 + n * 200
        d.rounded_rectangle((x, 300, x + 170, 380), radius=12, fill=fond, outline="black", width=3)
        d.text((x + 85, 325), nom, font=_police(30, True), fill="white", anchor="ma")
    d.text((770, 290), "MODE", font=_police(26, True), fill="black", anchor="ma")
    d.ellipse((720, 330, 820, 430), outline="black", width=4, fill=(200, 200, 205))
    d.line((770, 380, 800, 345), fill="black", width=6)
    d.text((705, 445), "AUTO", font=_police(22), fill="black", anchor="ra")
    d.text((835, 445), "MANUAL", font=_police(22), fill="black", anchor="ra")
    return image


def raccordement(fiche):
    """Boîte à bornes : six bornes, couplage étoile et triangle."""
    image = Image.new("RGB", (900, 460), "white")
    d = ImageDraw.Draw(image)
    for n, (titre, ponts) in enumerate((("STAR (high voltage)", "etoile"), ("DELTA (low voltage)", "triangle"))):
        x0 = 40 + n * 440
        d.rectangle((x0, 40, x0 + 380, 400), outline="black", width=4)
        d.text((x0 + 190, 55), titre, font=_police(28, True), fill="black", anchor="ma")
        haut, bas = ["W2", "U2", "V2"], ["U1", "V1", "W1"]
        for k in range(3):
            cx = x0 + 80 + k * 110
            for cy, nom in ((170, haut[k]), (290, bas[k])):
                d.ellipse((cx - 25, cy - 25, cx + 25, cy + 25), outline="black", width=4, fill=(230, 230, 230))
                if cy == 170:                                    # au-dessus : la barre du couplage passe dessous
                    d.text((cx, cy - 32), nom, font=_police(24), fill="black", anchor="ms")
                else:                                            # à gauche : le câble d'arrivée passe dessous
                    d.text((cx - 30, cy), nom, font=_police(24), fill="black", anchor="rm")
            d.line((cx, 315, cx, 395), fill="black", width=4)
            d.text((cx + 8, 365), f"L{k + 1}", font=_police(22), fill="black")
        if ponts == "etoile":
            d.line((x0 + 80, 170, x0 + 300, 170), fill=(200, 30, 30), width=8)
        else:
            for k in range(3):
                d.line((x0 + 80 + k * 110, 170, x0 + 80 + k * 110, 290), fill=(200, 30, 30), width=8)
    return image


def installation(fiche):
    """Installation type : bac, vanne d'aspiration, pompe, vanne de refoulement, manomètre."""
    image = Image.new("RGB", (900, 450), "white")
    d = ImageDraw.Draw(image)
    f = _police(22)
    d.rectangle((40, 120, 200, 360), outline="black", width=4)
    d.rectangle((44, 200, 196, 356), fill=(170, 205, 240))
    d.text((120, 90), "TANK", font=_police(24, True), fill="black", anchor="ma")
    d.line((200, 320, 420, 320), fill="black", width=10)
    d.polygon([(280, 300), (320, 320), (280, 340)], outline="black", fill="white")
    d.polygon([(360, 300), (320, 320), (360, 340)], outline="black", fill="white")
    d.text((320, 350), "Suction valve", font=f, fill="black", anchor="ma")
    d.ellipse((420, 250, 560, 390), outline="black", width=5, fill=(225, 225, 225))
    d.text((490, 305), fiche["reference"], font=_police(24, True), fill="black", anchor="ma")
    d.line((490, 250, 490, 120), fill="black", width=10)
    d.line((490, 120, 860, 120), fill="black", width=10)
    d.polygon([(640, 100), (680, 120), (640, 140)], outline="black", fill="white")
    d.polygon([(720, 100), (680, 120), (720, 140)], outline="black", fill="white")
    d.text((680, 150), "Discharge valve", font=f, fill="black", anchor="ma")
    d.ellipse((560, 40, 620, 100), outline="black", width=4, fill="white")
    d.line((590, 70, 605, 52), fill="black", width=3)
    d.text((630, 50), "Pressure gauge", font=f, fill="black")
    d.text((440, 410), "Keep suction line short and rising to the pump", font=_police(20), fill="black", anchor="ma")
    return image


DESSINS = {"panneau": panneau, "raccordement": raccordement, "installation": installation}


# ---------- Contenu d'un document ----------
def valeur(v, unite):
    return f"{v} {unite}".strip()


def generer(fiche):
    doc = Document(fiche)
    v, moteur = fiche["valeurs"], fiche["famille"] == "moteur"
    figures = {f["numero"].split("-")[0]: f for f in fiche["figures"]}

    def figure_du_chapitre(chapitre):
        if chapitre in figures:
            f = figures[chapitre]
            doc.figure(DESSINS[f["type"]](fiche), f"{f['numero']} {f['titre']}")

    doc.paragraphe(fiche["titre"], taille=17, police=GRAS, apres=4)
    doc.paragraphe(f"{fiche['fabricant']} - Document {fiche['reference']}, version {fiche['version']}. {MENTION}.",
                   taille=9.5, apres=10)
    if moteur:
        intro = (f"The {fiche['reference']} is a {v['rated_power_kw']} kW totally enclosed fan-cooled induction motor, "
                 f"frame {v['frame_size']}, for general industrial drives. Read this manual completely before "
                 "installation, operation or maintenance.")
    else:
        intro = (f"The {fiche['reference']} is an end-suction centrifugal pump for clean water and similar liquids, "
                 f"rated {v['nominal_flow_m3h']} m3/h at {v['nominal_head_m']} m. Read this manual completely before "
                 "installation, operation or maintenance.")
    if fiche["version"] > 1:
        intro += f" This version {fiche['version']} replaces version {fiche['version'] - 1}."
    doc.paragraphe(intro)

    doc.titre("1 Safety")
    doc.paragraphe(fiche["securite"], police=GRAS)
    doc.paragraphe("If any value in this manual is unclear, stop the work and contact the manufacturer. Never bypass "
                   "a protection device or an alarm.")

    libelles = LIBELLES_MOTEUR if moteur else LIBELLES_POMPE
    donnees = [["Parameter", "Value"], [[nom, valeur(v[cle], unite)] for cle, nom, unite in libelles], [0.55, 0.45]]
    doc.titre("2 Technical Data", doc.hauteur_tableau(*donnees))
    doc.tableau("Table 2-1 Technical Data", *donnees)
    figure_du_chapitre("Figure 2")

    donnees = [["Interval", "Task"], [[e["intervalle"], e["tache"]] for e in fiche["entretien"]], [0.3, 0.7]]
    doc.titre("3 Maintenance", doc.hauteur_tableau(*donnees))
    doc.tableau("Table 3-1 Maintenance Schedule", *donnees)
    doc.paragraphe(fiche["procedure"]["titre"], police=GRAS, avant=4)
    for n, etape in enumerate(fiche["procedure"]["etapes"], start=1):
        doc.paragraphe(f"{n}. {etape}", retrait=10, apres=3)

    donnees = [["Indicator", "State", "Meaning"],
               [[x["voyant"], x["etat"], x["signification"]] for x in fiche["voyants"]], [0.18, 0.17, 0.65]]
    doc.titre("4 Indicators and Alarm Codes", 260 if "Figure 4" in figures else doc.hauteur_tableau(*donnees))
    figure_du_chapitre("Figure 4")
    doc.tableau("Table 4-1 Status Indicators", *donnees)
    doc.tableau("Table 4-2 Alarm Codes", ["Code", "Description", "Action"],
                [[a["code"], a["description"], a["action"]] for a in fiche["alarmes"]], [0.12, 0.33, 0.55])

    donnees = [["Symptom", "Possible Causes", "Possible Solutions"],
               [[s["symptome"] if n == 0 else "", c["cause"], c["solution"]]
                for s in fiche["depannage"] for n, c in enumerate(s["causes"])], [0.24, 0.36, 0.40]]
    doc.titre("5 Troubleshooting", doc.hauteur_tableau(*donnees))
    doc.tableau("Table 5-1 Troubleshooting", *donnees, fusion_premiere=True)
    nom = f"{fiche['reference']}_v{fiche['version']}.pdf"
    return nom, doc.terminer(DOSSIER_PDF / nom)


def main():
    fiches = json.loads(FICHES.read_text(encoding="utf-8"))["documents"]
    DOSSIER_PDF.mkdir(parents=True, exist_ok=True)
    for fiche in fiches:
        nom, pages = generer(fiche)
        print(f"{nom:<16} {pages} pages, {len(fiche['figures'])} figure(s)")
    print(f"{len(fiches)} PDF écrits dans {DOSSIER_PDF}")


if __name__ == "__main__":
    sys.exit(main())
