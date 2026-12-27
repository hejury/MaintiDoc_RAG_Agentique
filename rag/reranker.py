"""Reranker (cross-encoder) : reclasse les 20 premiers candidats de la recherche hybride.

Réglage MAINTIDOC_RERANKER dans .env :
  aucun    ordre de la recherche hybride (RRF), comme avant ;
  origine  cross-encoder/mmarco-mMiniLMv2-L12-H384-v1, révision figée, sans adaptation ;
  adapte   le même modèle adapté au domaine sur Colab (notebooks/04_reranker_colab.ipynb), dézippé dans
           .cache/reranker/ (MAINTIDOC_RERANKER_DOSSIER pour un autre dossier). Valeur par défaut.

Les candidats arrivent de rechercher() déjà filtrés par les droits d'accès (condition dans le WHERE SQL) : le
reranker ne voit jamais un passage que le profil ne peut pas lire. Chaque passage lui est donné avec sa ligne de
contexte (documents.passage_complet), comme à l'entraînement.

Si le modèle manque ou échoue, la recherche continue dans l'ordre hybride (un avertissement, une seule fois).
PC de 8 Go : CLIP et le reranker ne sont jamais en mémoire ensemble (chacun libère l'autre avant de se charger).
"""
import gc
import hashlib
import json
import logging
import unicodedata
from pathlib import Path

from rag import config

ORIGINE = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
REVISION_ORIGINE = "1427fd652930e4ba29e8149678df786c240d8825"
N_CANDIDATS = 20
LONGUEUR_DEFAUT = 512
CHOIX = ("aucun", "origine", "adapte")

journal = logging.getLogger(__name__)
_etat = {"nom": None, "modele": None, "tokenizer": None, "longueur": LONGUEUR_DEFAUT}
_echecs = set()
_scores = {}


def reglage():
    """aucun, origine ou adapte (accents et majuscules ignorés) ; une valeur inconnue vaut « aucun »."""
    brut = unicodedata.normalize("NFKD", config.RERANKER or "").encode("ascii", "ignore").decode().strip().lower()
    if brut not in CHOIX:
        if brut not in _echecs:
            _echecs.add(brut)
            journal.warning("MAINTIDOC_RERANKER=%r inconnu (aucun, origine ou adapte) : reranker désactivé.", brut)
        return "aucun"
    return brut


def _source(choix):
    """(chemin ou nom, révision, longueur maximale) du modèle choisi."""
    if choix == "origine":
        return ORIGINE, REVISION_ORIGINE, LONGUEUR_DEFAUT
    dossier = Path(config.RERANKER_DOSSIER)
    if not (dossier / "modele" / "model.safetensors").exists():
        raise FileNotFoundError(f"{dossier / 'modele'} absent (dézipper reranker_maintidoc.zip dans ce dossier)")
    parametres = dossier / "parametres.json"
    longueur = json.loads(parametres.read_text(encoding="utf-8")).get("max_longueur") if parametres.exists() else None
    return str(dossier / "modele"), None, longueur or LONGUEUR_DEFAUT


def charge():
    return _etat["modele"] is not None


def liberer():
    """Retirer le reranker de la mémoire (avant CLIP)."""
    if charge():
        _etat.update(nom=None, modele=None, tokenizer=None)
        _scores.clear()
        gc.collect()


def charger(choix=None):
    """État du reranker chargé, ou None (aucun, modèle absent ou en échec : la recherche garde son ordre)."""
    choix = choix or reglage()
    if choix == "aucun" or choix in _echecs:
        return None
    if _etat["nom"] == choix:
        return _etat
    try:
        from rag import modeles
        modeles.liberer_clip()
        liberer()
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        chemin, revision, longueur = _source(choix)
        tokenizer = AutoTokenizer.from_pretrained(chemin, revision=revision)
        modele = AutoModelForSequenceClassification.from_pretrained(chemin, revision=revision).eval()
    except Exception as erreur:                     # modèle absent, téléchargement impossible, fichier abîmé…
        _echecs.add(choix)
        journal.warning("Reranker « %s » indisponible (%s) : ordre de la recherche hybride.", choix, erreur)
        return None
    _etat.update(nom=choix, modele=modele, tokenizer=tokenizer, longueur=longueur)
    return _etat


def reclasser(requete, resultats, choix=None):
    """Les N_CANDIDATS premiers résultats reclassés par score du cross-encoder, la suite inchangée.
    En cas d'échec, les résultats sont rendus dans leur ordre d'origine."""
    from rag.documents import passage_complet
    tete, suite = resultats[:N_CANDIDATS], resultats[N_CANDIDATS:]
    if len(tete) < 2 or not (requete or "").strip():
        return resultats
    etat = charger(choix)
    if etat is None:
        return resultats
    try:
        import torch
        textes = [passage_complet(r["texte"], r) for r in tete]
        cles = [(etat["nom"], requete, hashlib.sha1(t.encode("utf-8")).hexdigest()) for t in textes]
        manquants = [i for i, c in enumerate(cles) if c not in _scores]
        if manquants:
            with torch.no_grad():
                entree = etat["tokenizer"]([requete] * len(manquants), [textes[i] for i in manquants],
                                           truncation="only_second", max_length=etat["longueur"], padding=True,
                                           return_tensors="pt")
                logits = etat["modele"](**entree).logits.view(-1).tolist()
            if len(_scores) > 20000:
                _scores.clear()
            _scores.update({cles[i]: s for i, s in zip(manquants, logits)})
        scores = [_scores[c] for c in cles]
    except Exception as erreur:
        journal.warning("Reranker en échec (%s) : ordre de la recherche hybride.", erreur)
        return resultats
    ordre = sorted(range(len(tete)), key=lambda i: -scores[i])          # tri stable : égalités dans l'ordre RRF
    return [{**tete[i], "score_reranker": round(scores[i], 3)} for i in ordre] + suite


def version():
    """Version tracée dans les réponses : « aucun », le modèle d'origine et sa révision, ou l'empreinte du modèle
    adapté (SHA-256 de model.safetensors, 12 premiers caractères)."""
    choix = reglage()
    if choix == "aucun" or choix in _echecs:
        return "aucun"
    if choix == "origine":
        return f"{ORIGINE}@{REVISION_ORIGINE[:12]}"
    return f"adapte@{_empreinte(str(Path(config.RERANKER_DOSSIER) / 'modele' / 'model.safetensors'))}"


_empreintes = {}


def _empreinte(chemin):
    if chemin not in _empreintes:
        try:
            h = hashlib.sha256()
            with open(chemin, "rb") as f:
                for bloc in iter(lambda: f.read(1 << 20), b""):
                    h.update(bloc)
            _empreintes[chemin] = h.hexdigest()[:12]
        except OSError:
            _empreintes[chemin] = "absent"
    return _empreintes[chemin]
