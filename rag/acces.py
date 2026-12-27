"""Droits d'accès : profils de démonstration et filtre placé DANS les requêtes SQL.

Trois profils, donnés par le jeton JWT de l'API (api/, un compte de démonstration par profil) :
- technicien_moteurs : documents du groupe « moteurs » ;
- technicien_pompes : documents du groupe « pompes » ;
- responsable : tous les documents, y compris ceux sans groupe.
Un document sans groupe (allowed_groups vide) n'est visible que du responsable. Sans profil, aucun résultat.

Le filtre est une condition WHERE sur la métadonnée allowed_groups de chaque ligne (clause()) : il s'applique
avant le classement (ORDER BY de la distance vectorielle, ts_rank de la recherche plein texte), jamais après.
Un document interdit est traité comme un document qui n'existe pas : même réponse, même message d'erreur.
"""
import re
from pathlib import Path

from sqlalchemy import text

from rag import config
from rag.documents import documents, fiche

PROFILS = {
    "technicien_moteurs": {"libelle": "Technicien moteurs", "groupes": ["moteurs"]},
    "technicien_pompes": {"libelle": "Technicien pompes", "groupes": ["pompes"]},
    "responsable": {"libelle": "Responsable (tout)", "groupes": None},          # None : tous les documents
}
MENTION = "Comptes de démonstration : le profil vient du jeton de connexion vérifié par l'API."


class DocumentIntrouvable(FileNotFoundError):
    """Document absent ou interdit : le même message dans les deux cas."""


def _profil(profil):
    return PROFILS.get(profil) if profil else None


def clause(profil, colonne="metadata_"):
    """(condition SQL, paramètres) qui limite une requête aux lignes visibles par le profil."""
    p = _profil(profil)
    if p is None:
        return "FALSE", {}
    if p["groupes"] is None:
        return "TRUE", {}
    return (f"(CAST({colonne} AS jsonb) -> 'allowed_groups') ?| CAST(:acces_groupes AS text[])",
            {"acces_groupes": list(p["groupes"])})


def visible(profil, source):
    """Le profil peut-il voir ce document (d'après data/corpus/documents.json) ?"""
    p = _profil(profil)
    if p is None or not source:
        return False
    return p["groupes"] is None or bool(set(fiche(source).get("allowed_groups") or []) & set(p["groupes"]))


def sources_visibles(profil, sources):
    return [s for s in sources if visible(profil, s)]


def chemin_pdf(profil, source):
    """Chemin du PDF si le profil peut l'ouvrir ; sinon DocumentIntrouvable, comme pour un PDF absent."""
    chemin = config.DOSSIER_PDF / Path(source or "").name
    if not visible(profil, chemin.name) or not chemin.exists():
        raise DocumentIntrouvable(f"Document introuvable : {Path(source or '').name}")
    return chemin


def chemin_image(profil, chemin):
    """Chemin d'une image des manuels si une ligne visible par le profil la référence (requête SQL filtrée) ;
    sinon DocumentIntrouvable, comme pour une image absente."""
    from rag.indexation import _moteur
    condition, parametres = clause(profil)
    nom = Path(chemin or "").name
    with _moteur().connect() as connexion:
        trouve = connexion.execute(text(
            f"SELECT 1 FROM data_{config.TABLE_CHUNKS} WHERE metadata_->>'chemin_image' = :c AND {condition} "
            f"UNION ALL SELECT 1 FROM data_{config.TABLE_CLIP} WHERE metadata_->>'chemin_image' = :c AND {condition} "
            f"LIMIT 1"), {"c": str(chemin), **parametres}).first()
    fichier = fichier_image(chemin) if trouve else None
    if fichier is None:
        raise DocumentIntrouvable(f"Image introuvable : {nom}")
    return fichier


def fichier_image(chemin):
    """Fichier d'une image référencée par l'index : le chemin enregistré s'il existe, sinon le même nom dans
    data/images (index construit sur un autre système : chemin Windows lu dans Docker, chemin relatif en CI)."""
    if Path(chemin).exists():
        return Path(chemin)
    nom = re.split(r"[\\/]", str(chemin))[-1]
    candidat = config.DOSSIER_IMAGES / nom
    return candidat if nom and candidat.exists() else None


def documents_du_profil(profil):
    """Fiches de documents.json visibles par le profil."""
    return {f: d for f, d in documents().items() if visible(profil, f)}
