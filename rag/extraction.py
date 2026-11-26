"""Étape 2 — Extraction du PDF en trois modalités : texte, images et tableaux.

- Texte : lecteur PDF de LlamaIndex (PyMuPDFReader), un Document par page.
- Tableaux : détection avec PyMuPDF (find_tables), convertis en Markdown, séparés du texte.
- Images : découpées dans la page, enregistrées dans data/images, avec leur légende.
Chaque élément devient un Document LlamaIndex avec des métadonnées (type, source, page, chemin...).
"""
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
                legende = _legende(blocs, cadre, "Figure")
                resultat.append(Document(
                    text=legende,
                    metadata={"type": "image", "source": Path(chemin_pdf).name, "page": numero,
                              "legende": legende, "chemin_image": str(chemin)},
                ))
    return resultat


def extraire_tout(chemin_pdf):
    return {
        "texte": extraire_texte(chemin_pdf),
        "tableaux": extraire_tableaux(chemin_pdf),
        "images": extraire_images(chemin_pdf),
    }
