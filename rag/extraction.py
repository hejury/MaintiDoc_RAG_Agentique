"""Étape 2 — Extraction du PDF en trois modalités : texte, images et tableaux.

- Texte : lecteur PDF de LlamaIndex (PyMuPDFReader), un Document par page.
- Tableaux : détection avec PyMuPDF (find_tables), convertis en Markdown, séparés du texte.
- Images : découpées dans la page, enregistrées dans data/images, avec leur légende.
- Figures vectorielles : dessins (traits, courbes) repérés grâce à leur légende, rendus en PNG.
Chaque élément devient un Document LlamaIndex avec des métadonnées (type, source, page, chemin...).
"""
import re
from collections import Counter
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


def _est_legende(texte, prefixe="Figure"):
    """Vrai pour « Figure 2-1 Titre », faux pour une phrase (« Figure 2-1 shows ... »)."""
    return bool(re.match(rf"{prefixe}\s+[A-Z]?\d[\d.\-]*(?:[a-z]\b)?(?![\d.\-])\s*(?![a-z\s])", texte))


def _blocs_texte(page):
    """Blocs de texte de la page : liste de (cadre, texte sur une ligne)."""
    return [(pymupdf.Rect(b[:4]), " ".join(b[4].split()))
            for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]


def _ecart(cadre, legende):
    """Distance verticale entre une figure et une légende, au-dessus ou en dessous."""
    return max(legende.y0 - cadre.y1, cadre.y0 - legende.y1)


def _attribuer_legendes(cadres, legendes, distance_max=120):
    """Donner à chaque cadre la légende la plus proche ; une légende ne sert qu'une fois,
    sauf pour des images côte à côte, qui partagent la même.

    Renvoie {indice du cadre: indice de la légende}, en servant d'abord les paires les plus proches.
    """
    paires = sorted((_ecart(cadre, legende), i, j)
                    for i, cadre in enumerate(cadres) for j, (legende, _) in enumerate(legendes)
                    if -5 <= _ecart(cadre, legende) < distance_max)
    choix = {}
    for _, i, j in paires:
        if i not in choix and j not in choix.values():
            choix[i] = j
    # Images restées sans légende : partager celle d'une voisine placée sur la même rangée
    for _, i, j in paires:
        if i not in choix and any(k == j and _cote_a_cote(cadres[i], cadres[v]) for v, k in choix.items()):
            choix[i] = j
    return choix


def _cote_a_cote(a, b):
    """Vrai si deux cadres sont sur la même rangée : hauteurs communes, sans se superposer."""
    commun = min(a.y1, b.y1) - max(a.y0, b.y0)
    return commun > 0.5 * min(a.height, b.height) and (a.x1 <= b.x0 + 5 or b.x1 <= a.x0 + 5)


def _lignes(page):
    """Lignes de la page : liste de (cadre, taille de police, texte)."""
    resultat = []
    for bloc in page.get_text("dict")["blocks"]:
        for ligne in bloc.get("lines", []):
            texte = " ".join("".join(s["text"] for s in ligne["spans"]).split())
            if texte:
                resultat.append((pymupdf.Rect(ligne["bbox"]), max(s["size"] for s in ligne["spans"]), texte))
    return resultat


def _taille_courante(document):
    """Taille de police du texte courant : celle qui couvre le plus de caractères."""
    compte = Counter()
    for page in document:
        for _, taille, texte in _lignes(page):
            compte[round(taille, 1)] += len(texte)
    return compte.most_common(1)[0][0] if compte else 0


def _titre_section(document, numero, cadre, taille_courante):
    """Titre de section le plus proche au-dessus du cadre, sinon le dernier de la page précédente."""
    for n in (numero, numero - 1):
        if n < 1:
            break
        titres = [(c.y1, texte) for c, taille, texte in _lignes(document[n - 1])
                  if taille >= 1.1 * taille_courante and len(texte.split()) <= 12
                  and re.search(r"[^\W\d_]{3}", texte) and not _est_legende(texte, "(?:Figure|Table)")
                  and (n < numero or c.y1 <= cadre.y0 + 5)]
        if titres:
            titre = re.sub(r"\s+\(?continued\)?$", "", max(titres)[1], flags=re.IGNORECASE)
            return titre.capitalize() if titre.isupper() else titre
    return ""


def _est_sommaire(tableau, legende):
    """Vrai pour une table des matières : son titre, ou des lignes à points de conduite « . . . . »."""
    lignes = [ligne.strip() for rangee in tableau.extract() for cellule in rangee if cellule
              for ligne in cellule.splitlines() if ligne.strip()]
    if any(t.lower().startswith("table of contents") for t in [legende, *lignes]):
        return True
    pointillees = sum(bool(re.search(r"(?:\.\s?){5,}", ligne)) for ligne in lignes)
    return pointillees >= 3 and pointillees >= 0.3 * len(lignes)


def _est_faux_tableau(tableau):
    """Vrai pour du texte courant mis en colonnes, ou s'il n'y a qu'une seule colonne remplie."""
    rangees = tableau.extract()
    mots = [len(c.split()) for rangee in rangees for c in rangee if c and c.strip()]
    if not mots:
        return True
    phrases = sum(m >= 12 for m in mots)
    # Colonne utile : au moins deux cellules remplies
    utiles = sum(sum(bool(c and c.strip()) for c in colonne) >= 2 for colonne in zip(*rangees))
    return phrases > 0.5 * len(mots) or utiles < 2


def _trier_tableaux(page):
    """Séparer les vrais tableaux [(tableau, légende)] des figures prises pour des tableaux [cadre]."""
    blocs = page.get_text("blocks")
    figures = [cadre for cadre, texte in _blocs_texte(page) if _est_legende(texte)]
    tableaux, fausses = [], []
    for tableau in page.find_tables().tables:
        cadre = pymupdf.Rect(tableau.bbox)
        legende = (_legende(blocs, cadre, "Table", dessous=False)
                   or _legende(blocs, cadre, "Table", dessous=True))
        if _est_sommaire(tableau, legende):
            continue
        if not legende and any(-5 <= _ecart(cadre, f) < 40 for f in figures):
            fausses.append(cadre)
        elif legende or not _est_faux_tableau(tableau):    # une légende « Table » prouve un vrai tableau
            tableaux.append((tableau, legende))
    return tableaux, fausses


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
        for tableau, legende in _trier_tableaux(page)[0]:
            markdown = tableau.to_markdown()
            if not markdown or tableau.row_count < 2:
                continue
            resultat.append(Document(
                text=f"{legende}\n\n{markdown}",
                metadata={"type": "tableau", "source": Path(chemin_pdf).name, "page": numero, "legende": legende},
            ))
    return resultat


def _images_raster(page, taille_min):
    """Images de la page [(numéro, cadre)], sans les logos et petites icônes."""
    return [(i, cadre) for i, info in enumerate(page.get_images(full=True), start=1)
            for cadre in page.get_image_rects(info[0])
            if cadre.width >= taille_min and cadre.height >= taille_min]


def extraire_images(chemin_pdf, dossier=DOSSIER_IMAGES, taille_min=40):
    """Images de la page enregistrées en PNG, avec leur légende."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    nom = Path(chemin_pdf).stem
    resultat = []
    document = pymupdf.open(chemin_pdf)
    taille_courante = None                         # calculée seulement si une image n'a pas de légende
    for numero, page in enumerate(document, start=1):
        images = _images_raster(page, taille_min)
        legendes = [(c, t) for c, t in _blocs_texte(page) if _est_legende(t)]
        choix = _attribuer_legendes([cadre for _, cadre in images], legendes)
        for k, (i, cadre) in enumerate(images):
            chemin = dossier / f"{nom}_p{numero}_img{i}.png"
            page.get_pixmap(clip=cadre, dpi=150).save(chemin)
            legende = legendes[choix[k]][1] if k in choix else ""
            auto = {}
            if not legende:                        # légende de secours : le titre de section
                if taille_courante is None:
                    taille_courante = _taille_courante(document)
                titre = _titre_section(document, numero, cadre, taille_courante)
                if titre:
                    legende, auto = f"Figure (sans numéro) – {titre}", {"legende_auto": True}
            resultat.append(Document(
                text=legende,
                metadata={"type": "image", "source": Path(chemin_pdf).name, "page": numero,
                          "legende": legende, "chemin_image": str(chemin), **auto},
            ))
    return resultat


def _union(cadres):
    """Plus petit rectangle contenant tous les cadres (même les traits d'épaisseur nulle)."""
    return pymupdf.Rect(min(c.x0 for c in cadres), min(c.y0 for c in cadres),
                        max(c.x1 for c in cadres), max(c.y1 for c in cadres))


def _limite_zone(page, legende, textes, dessous, distance_max):
    """Ordonnée à ne pas dépasser : premier paragraphe (avec son titre) ou autre légende."""
    limite = legende.y1 + distance_max if dessous else legende.y0 - distance_max
    bloc = None
    for cadre, texte in textes:
        paragraphe = cadre.width > page.rect.width * 0.55 and len(texte.split()) >= 12
        if cadre == legende or not (paragraphe or _est_legende(texte, "(?:Figure|Table)")):
            continue
        if dessous and legende.y1 - 5 <= cadre.y0 < limite:
            limite, bloc = cadre.y0, cadre
        elif not dessous and limite < cadre.y1 <= legende.y0 + 5:
            limite = cadre.y1
    if bloc:
        # Un titre d'une ligne collé au paragraphe suivant (« Initial Lubrication ») va avec lui
        for cadre, _ in textes:
            if (cadre != legende and cadre.height < 16 and cadre.x0 <= bloc.x0 + 2
                    and cadre.y0 >= legende.y1 and -2 <= bloc.y0 - cadre.y1 < 6):
                limite = min(limite, cadre.y0)
    return limite


def _zone_figure(page, legende, dessins, textes, dessous, distance_max, marge=15):
    """Zone des dessins et libellés d'un côté de la légende, ou None s'il n'y en a pas."""
    limite = _limite_zone(page, legende, textes, dessous, distance_max)
    proches = []
    for d in dessins:
        englobe = d.contains(legende)              # cadre de figure dessiné autour de la légende
        if dessous and (englobe or legende.y1 - 5 <= d.y0 < limite):
            proches.append(d)
        elif not dessous and (englobe or limite < d.y1 <= legende.y0 + 5):
            proches.append(d)
    if not proches:
        return None

    # Bande autorisée pour les libellés : entre la légende et la limite
    dessin = _union(proches)
    haut, bas = (legende.y1, limite) if dessous else (limite, legende.y0)
    haut, bas = min(haut, dessin.y0), max(bas, dessin.y1)
    libelles = [c for c, _ in textes if c != legende and c.y0 >= haut - 1 and c.y1 <= bas + 1]
    # Deux passages : les graduations touchent le dessin, les titres d'axes touchent les graduations
    zone = dessin
    for _ in range(2):
        voisinage = zone + (-2 * marge, -marge, 2 * marge, marge)   # plus large sur les côtés
        zone = _union([zone, *(c for c in libelles if c.intersects(voisinage))])
    # Petit bord blanc, sans mordre sur la légende ni sur le paragraphe suivant
    zone = pymupdf.Rect(zone.x0 - 4, max(zone.y0 - 4, min(haut, zone.y0)),
                        zone.x1 + 4, min(zone.y1 + 4, max(bas, zone.y1)))
    return zone & page.rect


def extraire_figures_vectorielles(chemin_pdf, dossier=DOSSIER_IMAGES, distance_max=400):
    """Figures dessinées en vectoriel (absentes de get_images), rendues en PNG avec leur légende."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    nom = Path(chemin_pdf).stem
    resultat = []
    for numero, page in enumerate(pymupdf.open(chemin_pdf), start=1):
        textes = _blocs_texte(page)
        legendes = [(cadre, texte) for cadre, texte in textes if _est_legende(texte)]
        if not legendes:
            continue                               # évite les analyses lentes sur les autres pages

        # Les légendes déjà données aux images raster ne sont plus disponibles
        rasters = [cadre for _, cadre in _images_raster(page, taille_min=40)]
        prises = set(_attribuer_legendes(rasters, legendes).values())

        tableaux, fausses = _trier_tableaux(page)
        tableaux = [pymupdf.Rect(t.bbox) for t, _ in tableaux]
        dessins = list(fausses)                    # figures prises à tort pour des tableaux
        for dessin in page.get_drawings():
            d = dessin["rect"]
            filet = d.height < 3 and d.width > page.rect.width * 0.7   # trait d'en-tête / pied de page
            if not filet and not any(t.contains(d) for t in tableaux):
                dessins.append(d)
        # Le texte d'une figure prise pour un tableau n'est pas un paragraphe qui arrête la zone
        obstacles = [(c, t) for c, t in textes if not any(f.contains(c) for f in fausses)]

        candidats = []
        for j, (cadre, _) in enumerate(legendes):
            if j in prises:
                continue
            for dessous in (True, False):
                zone = _zone_figure(page, cadre, dessins, obstacles, dessous, distance_max)
                if zone is None or zone.width < 100 or zone.height < 80:
                    continue                       # trop petit pour être une figure
                if any(zone.intersects(t) for t in tableaux):
                    continue                       # c'est un tableau
                if any(abs(zone & r) > 0.5 * abs(zone) for r in rasters if zone.intersects(r)):
                    continue                       # déjà trouvée par extraire_images()
                candidats.append((max(0, _ecart(zone, cadre)), j, zone))

        # Paires les plus proches d'abord : une légende par figure, une figure par légende
        retenues = {}
        for _, j, zone in sorted(candidats, key=lambda c: c[:2]):
            deja = any(abs(zone & z) > 0.5 * min(abs(zone), abs(z))
                       for z in retenues.values() if zone.intersects(z))
            if j not in retenues and not deja:
                retenues[j] = zone

        for n, (j, zone) in enumerate(sorted(retenues.items()), start=1):
            cadre, legende = legendes[j]
            chemin = dossier / f"{nom}_p{numero}_fig{n}.png"
            page.get_pixmap(clip=zone, dpi=150).save(chemin)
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
