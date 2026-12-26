"""Choix d'une figure pour une question : légende courte, titre de section, manuel et équipement.

Chaque figure indexée est comparée à la question sur trois textes :
- sa légende courte (« Figure 2-2 AC Motor Connection Diagram », sans la suite « IMPORTANT: … ») ;
- le titre de la section où elle se trouve, lu dans la mise en page du PDF (les PDF n'ont pas de signets) :
  dernière ligne en gras et plus grande que le texte courant avant la légende, ou nom de section de l'en-tête de
  page (« 1-6 General Information ») ;
- la description du manuel (lignes les plus grandes de la page 1, par ex. « Immersible … Motors »), pour
  respecter l'équipement nommé dans la question (moteur immergeable, pompe, moteur submersible…).
La description française de la figure (faite à l'indexation) est comparée à la question en français.
Si les deux meilleures figures ont des scores trop proches, l'application propose les candidates au lieu d'en
affirmer une.
"""
import hashlib
import json
import math
import re
from functools import lru_cache

import numpy as np
from sqlalchemy import text

from rag import config, modeles

FICHIER_VECTEURS = config.CACHE / "vecteurs_figures.json"
ECART_DOUTE = 0.05            # écart relatif de score sous lequel deux figures sont jugées incertaines


def titre_court(legende):
    """« Figure 2-3 Moisture Sensing Circuit IMPORTANT: Failure… » → « Figure 2-3 Moisture Sensing Circuit »."""
    legende = re.sub(r"\s+", " ", legende or "").strip()
    legende = re.split(r"\s+(?:IMPORTANT|NOTE|WARNING|CAUTION|DANGER)\b|(?<=[a-z])\.\s", legende)[0]
    return legende[:90].rstrip(" .:")


@lru_cache
def _lignes_pdf(source):
    """[(page, y, taille, gras, texte)] de chaque ligne du PDF."""
    import pymupdf
    lignes = []
    with pymupdf.open(config.DOSSIER_PDF / source) as doc:
        for n, page in enumerate(doc, start=1):
            for bloc in page.get_text("dict")["blocks"]:
                for ligne in bloc.get("lines", []):
                    spans = [s for s in ligne["spans"] if s["text"].strip()]
                    if spans:
                        texte = " ".join("".join(s["text"] for s in spans).split())
                        lignes.append((n, ligne["bbox"][1], max(s["size"] for s in spans),
                                       any(s["flags"] & 16 for s in spans), texte))
    return lignes


@lru_cache
def _titres(source):
    """[(page, y, titre)] : lignes en gras plus grandes que le texte courant, et noms de section des en-têtes."""
    lignes = _lignes_pdf(source)
    tailles = sorted(t for _, _, t, _, _ in lignes)
    courant = tailles[len(tailles) // 2] if tailles else 9
    titres = []
    for page, y, taille, gras, texte in lignes:
        entete = re.match(r"^\d+-\d+\s+([A-Z][A-Za-z&,' ]{3,60})$", texte)
        if entete and "MN" not in entete.group(1):
            titres.append((page, -1, entete.group(1).strip()))          # nom de section de l'en-tête
        elif (gras and taille >= courant * 1.15 and 3 <= len(texte) <= 70 and re.search(r"[A-Za-z]{3}", texte)
              and not re.match(r"(?i)(fig(ure)?|table)\b", texte)):
            titres.append((page, y, texte))
    return sorted(titres)


def titre_section(source, page, legende):
    """Titre de la section qui contient la figure (dernier titre avant sa légende), ou « »."""
    try:
        lignes = _lignes_pdf(source)
    except Exception:                                  # PDF absent : pas de titre de section
        return ""
    debut = re.sub(r"\s+", " ", legende or "")[:15].lower()
    y = next((y for p, y, _, _, t in lignes if p == page and debut and t.lower().startswith(debut)), 1e9)
    avant = [t for p, yy, t in _titres(source) if p < page or (p == page and yy < y)]
    return avant[-1] if avant else ""


@lru_cache
def descripteur_manuel(source):
    """Lignes de plus grande taille de la page 1 (titre du manuel)."""
    try:
        lignes = [l for l in _lignes_pdf(source) if l[0] == 1 and len(l[4]) > 3]
    except Exception:
        return ""
    lignes.sort(key=lambda l: -l[2])
    return " ".join(dict.fromkeys(l[4] for l in lignes[:4]))


def figures_indexees(source=None, profil=None):
    """Une entrée par image indexée visible par le profil (description et métadonnées), sans les extraits OCR."""
    from rag.acces import clause
    from rag.indexation import _moteur
    condition, parametres = clause(profil)
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(
            f"SELECT text, metadata_ FROM data_{config.TABLE_CHUNKS} WHERE metadata_->>'type' = 'image' "
            f"AND coalesce(metadata_->>'ocr', '') = '' AND (CAST(:s AS text) IS NULL OR metadata_->>'source' = :s) "
            f"AND {condition}"), {"s": source, **parametres}).all()
    figures = {}
    for texte, m in lignes:
        if m.get("chemin_image"):
            figures.setdefault(m["chemin_image"], {"texte": texte, **m})
    return list(figures.values())


def _vecteurs(textes, requete=False):
    """Embeddings nomic (préfixe de document), avec cache sur disque."""
    modele = modeles.embeddings_texte()
    if requete:
        return [np.array(modele.get_query_embedding(t)) for t in textes]
    cache = json.loads(FICHIER_VECTEURS.read_text(encoding="utf-8")) if FICHIER_VECTEURS.exists() else {}
    cle = lambda t: hashlib.sha1(t.encode("utf-8")).hexdigest()
    manquants = [t for t in dict.fromkeys(textes) if cle(t) not in cache]
    if manquants:
        for t, v in zip(manquants, modele.get_text_embedding_batch(manquants)):
            cache[cle(t)] = v
        FICHIER_VECTEURS.write_text(json.dumps(cache), encoding="utf-8")
    return [np.array(cache[cle(t)]) for t in textes]


def _cos(a, b):
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))


# Mots qui demandent une figure sans dire laquelle : ils ne servent pas à choisir.
MOTS_GENERIQUES = {"show", "diagram", "figur", "view", "imag", "pictur", "illustr", "draw", "schemat", "display",
                   "see", "look", "pleas"}


@lru_cache(maxsize=512)
def lexemes(texte):
    """Racines anglaises (PostgreSQL to_tsvector('english')) d'un texte."""
    from rag.indexation import _moteur
    with _moteur().connect() as connexion:
        vecteur = connexion.execute(text("SELECT to_tsvector('english', :t)::text"), {"t": texte}).scalar() or ""
    return frozenset(re.findall(r"'([^']+)'", vecteur))


def textes_ocr(profil=None):
    """{chemin_image: texte lu par l'OCR} (étiquettes anglaises des figures) des images visibles par le profil."""
    from rag.acces import clause
    from rag.indexation import _moteur
    condition, parametres = clause(profil)
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(
            f"SELECT metadata_->>'chemin_image', string_agg(text, ' ') FROM data_{config.TABLE_CHUNKS} "
            f"WHERE metadata_->>'type' = 'image' AND metadata_->>'ocr' = 'true' AND {condition} GROUP BY 1"),
            parametres).all()
    return dict(lignes)


def _rangs(valeurs):
    """Rang (1 = meilleur) de chaque valeur, ex aequo au même rang."""
    ordre = sorted(set(valeurs), reverse=True)
    return [ordre.index(v) + 1 for v in valeurs]


def classer(requete_en, question, source=None, rangs_recherche=None, profil=None):
    """[(score, figure)] triés. Score principal : termes de la question (racines anglaises, sans « show »,
    « diagram »…) présents dans la légende courte, le titre de section, le titre du manuel et le texte lu par
    l'OCR dans la figure, chacun pondéré par sa rareté parmi les figures (IDF : « foundation » compte plus que
    « pump », présent partout). Départage (40 %) : fusion RRF de la similarité question anglaise ↔ légende et
    section, de la similarité question française ↔ description de la figure et du rang dans la recherche
    hybride (rangs_recherche : {chemin_image: rang}), si fourni."""
    figures = figures_indexees(source, profil)
    if not figures:
        return []
    ocr = textes_ocr(profil)
    termes = lexemes(requete_en) - MOTS_GENERIQUES
    for f in figures:
        f["titre_court"] = titre_court(f.get("legende", ""))
        f["section"] = titre_section(f["source"], f["page"], f.get("legende", ""))
    documents = [lexemes(" ".join([f["titre_court"], f["section"], descripteur_manuel(f["source"]),
                                   ocr.get(f["chemin_image"], "")[:3000]])) for f in figures]
    tous = documents if source is None else [lexemes(" ".join([titre_court(g.get("legende", "")),
                                                                 descripteur_manuel(g["source"])]))
                                              for g in figures_indexees(profil=profil)]
    idf = {t: math.log(len(tous) / (1 + sum(t in d for d in tous))) + 1 for t in termes}
    lexical = [sum(idf[t] for t in termes & d) for d in documents]
    q_en, q_fr = _vecteurs([requete_en, question], requete=True)
    v_legende = _vecteurs([f"Figure: {f['titre_court']}. Section: {f['section']}" for f in figures])
    v_description = _vecteurs([(f.get("description") or f["texte"])[:1500] for f in figures])
    classements = [_rangs([_cos(q_en, v) for v in v_legende]), _rangs([_cos(q_fr, v) for v in v_description])]
    if rangs_recherche:
        classements.append([rangs_recherche.get(f["chemin_image"], len(figures)) for f in figures])
    rrf = [sum(1 / (10 + c[i]) for c in classements) for i in range(len(figures))]
    max_lex, max_rrf = max(lexical) or 1, max(rrf)
    scores = [0.6 * l / max_lex + 0.4 * r / max_rrf for l, r in zip(lexical, rrf)]
    for f, l, d in zip(figures, lexical, documents):
        f["score_termes"] = round(l, 2)
        # terme spécifique : présent dans au plus 3 figures (« foundation », « impeller », « moisture »)
        f["terme_specifique"] = any(sum(t in x for x in tous) <= 3 for t in termes & d)
    return sorted(zip(scores, figures), key=lambda x: -x[0])


def choisir(requete_en, question, source=None, rangs_recherche=None, profil=None):
    """(figures retenues, incertain) : la meilleure, ou 2 à 3 candidates si les scores sont trop proches."""
    classees = classer(requete_en, question, source, rangs_recherche, profil)
    if not classees:
        return [], False
    meilleur = classees[0][0]
    proches = [f for s, f in classees[:3] if s >= meilleur * (1 - ECART_DOUTE)]
    if not classees[0][1]["terme_specifique"]:          # rien de précis en commun : on ne tranche pas
        proches = [f for _, f in classees[:3]]
    distinctes = list({f["titre_court"].lower() + f["source"]: f for f in proches}.values())
    if len(distinctes) >= 2:
        return distinctes, True
    return [f for _, f in classees[:4]], False
