"""Métadonnées des documents : une seule source, data/corpus/documents.json.

Chaque ligne de la base (texte, tableau, figure, dépannage, CLIP) reçoit les métadonnées de son document :
document_id, titre, version, famille (moteur ou pompe), modele, allowed_groups, plus sa page et un element_id
stable (même contenu → même identifiant, d'une indexation à l'autre).

Contexte : le texte indexé de chaque passage et de chaque tableau commence par une ligne
« Reference: MTR205 | Version: 2 | Equipment: motor MTR205 | Section: 3 Maintenance ». Elle sert à
l'embedding et à la recherche plein texte (un tableau « Technical Data » ne contenait pas la référence de son
document) ; elle est retirée du texte rendu par la recherche (sans_contexte) : l'affichage et le modèle voient
le texte du manuel, et la référence passe par la citation.
"""
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from rag import config

FICHIER_DOCUMENTS = config.RACINE / "data" / "corpus" / "documents.json"
CHAMPS = ("document_id", "titre", "version", "famille", "modele", "allowed_groups")
DEBUT_CONTEXTE = "Reference: "
EQUIPEMENT = {"moteur": "motor", "pompe": "pump"}          # le texte indexé est en anglais, comme les manuels
# Clés ajoutées aux métadonnées, hors du texte de l'embedding (le contexte est déjà dans le texte)
CLES_HORS_EMBEDDING = ["chemin_image", "description", "source", "ocr", *CHAMPS, "element_id", "section",
                       "reference"]


def _date_fichier():
    return FICHIER_DOCUMENTS.stat().st_mtime if FICHIER_DOCUMENTS.exists() else 0


@lru_cache
def _documents(_date):
    if not FICHIER_DOCUMENTS.exists():
        return {}
    return {d["fichier"]: d for d in json.loads(FICHIER_DOCUMENTS.read_text(encoding="utf-8"))["documents"]}


def documents():
    """{nom du PDF: fiche} ; relu si le fichier change."""
    return _documents(_date_fichier())


def fiche(source):
    """Fiche du document ; un PDF absent de documents.json est un document sans groupe (responsable seul)."""
    if source in documents():
        return documents()[source]
    nom = Path(source or "document").stem
    return {"document_id": nom, "fichier": source, "reference": None, "version": None, "titre": nom,
            "famille": None, "modele": None, "allowed_groups": []}


def versions(reference):
    """Fichiers des versions d'une même référence, dans l'ordre des versions."""
    return sorted((d["fichier"] for d in documents().values() if d.get("reference") == reference),
                  key=lambda f: str(documents()[f].get("version")))


def nom_court(source):
    """Référence affichée : « MN414_0224.pdf » → « MN414 », « attention_is….pdf » → « Attention »."""
    if source in documents() and documents()[source].get("reference"):
        return documents()[source]["reference"]
    nom = Path(source or "document").stem
    if reference := re.match(r"[A-Za-z]{1,4}\d{3,}", nom):
        return reference.group(0)
    return re.split(r"[_\-\s]+", nom)[0].capitalize()


def libelle(source):
    """Nom du document dans les citations et la liste : la référence, suivie de la version si la référence
    existe en plusieurs versions (« MTR205 v2 »)."""
    d = fiche(source)
    if d.get("reference") and len(versions(d["reference"])) > 1:
        return f"{d['reference']} v{d['version']}"
    return nom_court(source)


# ---------- Contexte et identifiants ----------
def ligne_contexte(meta, section=""):
    """« Reference: MTR205 | Version: 2 | Equipment: motor MTR205 | Section: 3 Maintenance », à partir des
    métadonnées d'un passage (source, reference, version, famille). Seule fonction qui écrit cette ligne : elle
    sert à l'indexation, au jeu de données du reranker et, avec passage_complet, au reranker de l'application."""
    source = meta.get("source")
    reference = meta.get("reference")
    equipement = " ".join(x for x in (EQUIPEMENT.get(meta.get("famille"), ""), reference or "") if x)
    return (f"{DEBUT_CONTEXTE}{reference or nom_court(source)} | Version: {meta.get('version') or '-'} | "
            f"Equipment: {equipement or '-'} | Section: {section or '-'}")


def section_du_passage(meta):
    """Section d'un passage : celle de l'indexation ; pour le dépannage et les figures, qui n'en ont pas,
    « Troubleshooting » ou la légende de la figure."""
    if meta.get("section"):
        return meta["section"]
    if meta.get("type") == "depannage":
        return "Troubleshooting"
    return meta.get("legende") or ""


def passage_complet(texte, meta):
    """Texte d'un passage précédé de sa ligne de contexte, sans la doubler si elle y est déjà. C'est le texte
    donné au reranker : « Troubleshooting – symptom: Insufficient flow » seul ne dit pas de quelle pompe il
    s'agit."""
    if texte.startswith(DEBUT_CONTEXTE):
        return texte
    return f"{ligne_contexte(meta, section_du_passage(meta))}\n{texte}"


def contexte(source, section=""):
    return ligne_contexte({**fiche(source), "source": source}, section)


def avec_contexte(texte, source, section=""):
    return f"{contexte(source, section)}\n{sans_contexte(texte)}"


def sans_contexte(texte):
    """Texte du manuel, sans la ligne de contexte ajoutée à l'indexation."""
    if texte and texte.startswith(DEBUT_CONTEXTE) and "\n" in texte:
        return texte.split("\n", 1)[1]
    return texte


def element_id(document_id, type_, page, contenu):
    """Identifiant stable : document, type, page et empreinte du contenu d'origine (sans le contexte)."""
    empreinte = hashlib.sha1((contenu or "").encode("utf-8")).hexdigest()[:10]
    return f"{document_id}:p{page}:{type_}:{empreinte}"


def cle_contenu(texte, meta):
    """Contenu qui identifie un élément : l'image pour une figure ou CLIP, le symptôme pour le dépannage."""
    if meta.get("type") == "depannage":
        return meta.get("symptome", "")
    if meta.get("chemin_image"):
        return Path(meta["chemin_image"]).name + ("#ocr:" + sans_contexte(texte) if meta.get("ocr") else "")
    return sans_contexte(texte)


def metadonnees(source, meta, texte, table="chunks"):
    """Métadonnées d'une ligne : celles qu'elle a déjà, plus celles de son document et son element_id."""
    d = fiche(source)
    type_ = "clip" if table == "clip" else meta.get("type", "texte")
    return {**meta, **{c: d.get(c) for c in CHAMPS}, "reference": nom_court(source),
            "element_id": element_id(d["document_id"], type_, meta.get("page"), cle_contenu(texte, meta))}


# ---------- Titre de section ----------
TITRES_IGNORES = re.compile(r"^(section \d+|important:?|safety notice:?|note:?|caution:?|warning:?|"
                            r"pentair\.com|.*:)$", re.IGNORECASE)


@lru_cache
def _titres(source):
    """[(page, y, titre)] du PDF (rag.figures), sans les lignes qui ne sont pas des titres de section."""
    from rag.figures import _titres as titres_pdf
    try:
        titres = titres_pdf(source)
    except Exception:                                 # PDF absent : pas de titre de section
        return []
    titre_document = (fiche(source).get("titre") or "").lower()
    return [(p, y, t) for p, y, t in titres if not TITRES_IGNORES.match(t.strip())
            and not (p == 1 and t.lower() in titre_document)]          # lignes du titre du document


def section(source, page, texte, type_="texte"):
    """Titre de la section d'un passage ou d'un tableau, lu dans la mise en page du PDF.
    - tableau : dernier titre avant sa légende (même méthode que pour les figures) ;
    - passage : le premier titre de sa page qui apparaît au début du passage, sinon le titre qui précède."""
    titres = _titres(source)
    if not titres:
        return ""
    texte = sans_contexte(texte or "")
    if type_ == "tableau":
        from rag.figures import _lignes_pdf
        debut = re.sub(r"\s+", " ", texte.splitlines()[0] if texte else "")[:15].lower()
        y = next((y for p, y, _, _, t in _lignes_pdf(source) if p == page and debut and t.lower().startswith(debut)),
                 1e9)
        avant = [t for p, yy, t in titres if p < page or (p == page and yy < y)]
        return avant[-1] if avant else ""
    plat = " ".join(texte.split()).lower()
    trouves = sorted((plat.find(t.lower()), i) for i, (p, _, t) in enumerate(titres)
                     if p == page and t.lower() in plat)
    if trouves and trouves[0][0] <= 150:
        return titres[trouves[0][1]][2]
    if trouves:                                           # le passage commence avant ce titre : section précédente
        i = trouves[0][1]
        return titres[i - 1][2] if i else titres[i][2]
    avant = [t for p, _, t in titres if p < page]
    return avant[-1] if avant else ""
