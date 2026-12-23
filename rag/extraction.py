"""Étape 2 — Extraction du PDF en trois modalités : texte, images et tableaux.

- Texte : lecteur PDF de LlamaIndex (PyMuPDFReader), un Document par page.
- Tableaux : détection avec PyMuPDF (find_tables), convertis en Markdown, séparés du texte.
- Images : découpées dans la page, enregistrées dans data/images, avec leur légende.
- Figures vectorielles : dessins (traits, courbes) repérés grâce à leur légende, rendus en PNG.
Chaque élément devient un Document LlamaIndex avec des métadonnées (type, source, page, chemin...).
"""
import re
from pathlib import Path

import pymupdf
from llama_index.core import Document
from llama_index.readers.file import PyMuPDFReader

from rag.config import DOSSIER_IMAGES


def _legende(blocs, cadre, prefixe, dessous=True):
    """Trouver la légende (« Figure 1: ... » ou « Table 2: ... ») la plus proche du cadre."""
    candidats = []
    for x0, y0, x1, y1, texte, *_ in blocs:
        texte = " ".join(texte.split())
        if not texte.startswith(prefixe):
            continue
        distance = (y0 - cadre.y1) if dessous else (cadre.y0 - y1)
        if -5 <= distance < 120:
            candidats.append((distance, texte))
    return min(candidats)[1] if candidats else ""


def extraire_texte(chemin_pdf):
    """Texte de chaque page avec le lecteur PDF de LlamaIndex."""
    documents = PyMuPDFReader().load_data(file_path=Path(chemin_pdf))
    resultat = []
    for doc in documents:
        page = int(doc.metadata.get("source", 0))
        resultat.append(Document(
            text=doc.text,
            metadata={"type": "texte", "source": Path(chemin_pdf).name, "page": page},
        ))
    return resultat


def extraire_tableaux(chemin_pdf):
    """Tableaux détectés par PyMuPDF, convertis en Markdown."""
    resultat = []
    for numero, page in enumerate(pymupdf.open(chemin_pdf), start=1):
        blocs = page.get_text("blocks")
        for tableau in page.find_tables().tables:
            markdown = tableau.to_markdown()
            if not markdown or tableau.row_count < 2:
                continue
            legende = (_legende(blocs, pymupdf.Rect(tableau.bbox), "Table", dessous=False)
                       or _legende(blocs, pymupdf.Rect(tableau.bbox), "Table", dessous=True))
            resultat.append(Document(
                text=f"{legende}\n\n{markdown}",
                metadata={"type": "tableau", "source": Path(chemin_pdf).name, "page": numero, "legende": legende},
            ))
    return resultat


def extraire_images(chemin_pdf, dossier=DOSSIER_IMAGES, taille_min=40):
    """Images de la page enregistrées en PNG, avec leur légende."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    nom = Path(chemin_pdf).stem
    resultat = []
    for numero, page in enumerate(pymupdf.open(chemin_pdf), start=1):
        blocs = page.get_text("blocks")
        for i, info in enumerate(page.get_images(full=True), start=1):
            for cadre in page.get_image_rects(info[0]):
                if cadre.width < taille_min or cadre.height < taille_min:
                    continue                       # on ignore les logos et petites icônes
                chemin = dossier / f"{nom}_p{numero}_img{i}.png"
                page.get_pixmap(clip=cadre, dpi=150).save(chemin)
                legende = (_legende(blocs, cadre, "Figure", dessous=True)
                           or _legende(blocs, cadre, "Figure", dessous=False))
                resultat.append(Document(
                    text=legende,
                    metadata={"type": "image", "source": Path(chemin_pdf).name, "page": numero,
                              "legende": legende, "chemin_image": str(chemin)},
                ))
    return resultat


def _est_legende(texte, prefixe="Figure"):
    """Vrai pour « Figure 2-1 Titre », faux pour une phrase (« Figure 1 illustrates ... »)."""
    return bool(re.match(rf"{prefixe}\s+[A-Z]?\d[\d.\-]*\s*(?![a-z\s])", texte))


def _union(cadres):
    """Plus petit rectangle contenant tous les cadres (même les traits d'épaisseur nulle)."""
    return pymupdf.Rect(min(c.x0 for c in cadres), min(c.y0 for c in cadres),
                        max(c.x1 for c in cadres), max(c.y1 for c in cadres))


def _zone_figure(page, legende, dessins, textes, dessous, distance_max):
    """Union des dessins situés d'un côté de la légende, ou None s'il n'y en a pas."""
    # La zone s'arrête au premier paragraphe ou à la première autre légende rencontrés
    limite = legende.y1 + distance_max if dessous else legende.y0 - distance_max
    for cadre, texte in textes:
        paragraphe = cadre.width > page.rect.width * 0.5 and len(texte.split()) >= 12
        if cadre == legende or not (paragraphe or _est_legende(texte, "(?:Figure|Table)")):
            continue
        if dessous and cadre.y0 >= legende.y1 - 5:
            limite = min(limite, cadre.y0)
        elif not dessous and cadre.y1 <= legende.y0 + 5:
            limite = max(limite, cadre.y1)

    proches = []
    for d in dessins:
        englobe = d.contains(legende)              # cadre de figure dessiné autour de la légende
        if dessous and (englobe or legende.y1 - 5 <= d.y0 < limite):
            proches.append(d)
        elif not dessous and (englobe or limite < d.y1 <= legende.y0 + 5):
            proches.append(d)
    if not proches:
        return None

    # Ajouter les libellés qui touchent la zone, pour ne pas les couper
    zone = _union(proches)
    voisinage = zone + (-10, -10, 10, 10)
    libelles = [c for c, _ in textes if c != legende and c.intersects(voisinage)
                and (c.y1 <= limite + 1 if dessous else c.y0 >= limite - 1)]
    return _union([zone, *libelles]) & page.rect


def extraire_figures_vectorielles(chemin_pdf, dossier=DOSSIER_IMAGES, distance_max=400):
    """Figures dessinées en vectoriel (absentes de get_images), rendues en PNG avec leur légende."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    nom = Path(chemin_pdf).stem
    resultat = []
    for numero, page in enumerate(pymupdf.open(chemin_pdf), start=1):
        textes = [(pymupdf.Rect(b[:4]), " ".join(b[4].split()))
                  for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
        legendes = [(cadre, texte) for cadre, texte in textes if _est_legende(texte)]
        if not legendes:
            continue                               # évite les analyses lentes sur les autres pages

        tableaux = [pymupdf.Rect(t.bbox) for t in page.find_tables().tables]
        rasters = [r for info in page.get_images(full=True) for r in page.get_image_rects(info[0])]
        dessins = []
        for dessin in page.get_drawings():
            d = dessin["rect"]
            filet = d.height < 3 and d.width > page.rect.width * 0.7   # trait d'en-tête / pied de page
            if not filet and not any(t.contains(d) for t in tableaux):
                dessins.append(d)

        n = 0
        for cadre, legende in legendes:
            zones = []
            for dessous in (True, False):
                zone = _zone_figure(page, cadre, dessins, textes, dessous, distance_max)
                if zone is None or zone.width < 100 or zone.height < 80:
                    continue                       # trop petit pour être une figure
                if any(zone.intersects(t) for t in tableaux):
                    continue                       # c'est un tableau
                if any(abs(zone & r) > 0.5 * abs(zone) for r in rasters if zone.intersects(r)):
                    continue                       # déjà trouvée par extraire_images()
                ecart = max(0, zone.y0 - cadre.y1 if dessous else cadre.y0 - zone.y1)
                zones.append((ecart, zone))
            if not zones:
                continue
            zone = min(zones, key=lambda z: z[0])[1]   # le côté le plus proche de la légende
            n += 1
            chemin = dossier / f"{nom}_p{numero}_fig{n}.png"
            page.get_pixmap(clip=zone + (-4, -4, 4, 4), dpi=150).save(chemin)
            libelles = [t for c, t in textes if c != cadre and zone.contains(c)]
            resultat.append(Document(
                text="\n".join([legende, *libelles]),
                metadata={"type": "image", "source": Path(chemin_pdf).name, "page": numero,
                          "legende": legende, "chemin_image": str(chemin)},
            ))
    return resultat


def extraire_tout(chemin_pdf):
    return {
        "texte": extraire_texte(chemin_pdf),
        "tableaux": extraire_tableaux(chemin_pdf),
        "images": extraire_images(chemin_pdf) + extraire_figures_vectorielles(chemin_pdf),
    }
