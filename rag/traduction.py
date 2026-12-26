"""Traduction anglais → français des tableaux de dépannage et des consignes de sécurité.

Modèle local dédié : Helsinki-NLP/opus-mt-en-fr (MarianMT, environ 300 Mo, CPU). Il remplace le modèle 2B, qui
traduisait mal des termes techniques (« nameplate » → « nombril »). La traduction est faite une seule fois, à
l'indexation, et gardée en cache ; le texte d'origine est toujours affiché sous la traduction.

Méthode, pour chaque phrase :
1. normalisation : « Over Heating » → « overheating », symptôme en Title Case mis en minuscules (le modèle
   traduit mal les titres : « Single Phasing » → « Célibataire Phasing ») ;
2. traduction phrase par phrase (une ligne de plusieurs phrases perdait des phrases) ;
3. glossaire : si un terme anglais du glossaire est présent et que sa traduction imposée manque dans le
   résultat, la phrase est retraduite avec le terme français déjà en place (« Excessive courroie tension. »
   → « Tension de courroie excessive. ») ; on garde la version qui contient le plus de termes imposés ;
4. contrôle : une traduction dont les nombres diffèrent de l'original, ou à laquelle manque encore un terme
   imposé, est rejetée : l'application n'affiche alors que le texte du manuel.
Chaque traduction est notée avec les termes imposés qui manquent encore, pour la relecture
(docs/traductions_a_verifier.md).
"""
import json
import re
import unicodedata
from functools import lru_cache

from rag import config

MODELE = "Helsinki-NLP/opus-mt-en-fr"
FICHIER_CACHE = config.CACHE / "traductions_opus_mt.json"
# Consignes de sécurité relues à la main : elles remplacent la traduction automatique (null : original seul).
FICHIER_RELUES = config.RACINE / "rag" / "traductions_relues.json"

# Vocabulaire de maintenance anglais → français pour la traduction (termes des tableaux de dépannage et des
# consignes). Ce n'est pas une liste de réponses : seulement la traduction usuelle de chaque terme.
TERMES = {
    "single phasing": "marche en monophasé", "singlephasing": "marche en monophasé",
    "overheating": "surchauffe", "humming": "bourdonnement", "growling": "grondement", "whining": "sifflement",
    "belt": "courroie", "dirt": "saleté", "air gap": "entrefer", "airgap": "entrefer",
    "nameplate": "plaque signalétique", "megohmmeter": "mégohmmètre", "ohmmeter": "ohmmètre",
    "stuffing box": "presse-étoupe", "gland": "presse-étoupe", "reprime": "réamorcer", "primed": "amorcée",
    "impeller": "roue", "wear ring": "bague d'usure", "end thrust": "poussée axiale",
    "driven equipment": "équipement entraîné", "grease": "graisse", "bearing": "roulement",
    "winding": "enroulement", "starter": "démarreur", "leads": "fils", "sheave": "poulie",
    "coupling": "accouplement", "suction": "aspiration", "discharge": "refoulement", "strainer": "crépine",
    "foot valve": "clapet de pied", "shaft": "arbre", "stator": "stator", "rotor": "rotor",
    "circuit breaker": "disjoncteur", "fuses": "fusibles", "contactor": "contacteur",
}


def _simple(texte):
    return "".join(c for c in unicodedata.normalize("NFD", texte.lower()) if unicodedata.category(c) != "Mn")


def _present(terme_fr, traduction):
    """Le terme imposé figure dans la traduction (sans accents, au singulier ou au pluriel)."""
    return all(re.search(rf"\b{re.escape(m[:max(4, len(m) - 1)])}", _simple(traduction))
               for m in _simple(terme_fr).replace("'", " ").split() if len(m) > 2)


def termes_imposes(phrase):
    """[(anglais, français)] du glossaire présents dans la phrase (expressions longues d'abord)."""
    trouves, reste = [], phrase.lower()
    for en, fr in sorted(TERMES.items(), key=lambda x: -len(x[0])):
        if re.search(rf"\b{re.escape(en)}s?\b", reste):
            trouves.append((en, fr))
            reste = re.sub(rf"\b{re.escape(en)}s?\b", " ", reste)
    return trouves


def _normaliser(phrase):
    phrase = re.sub(r"\bover\s+heating\b", "overheating", phrase, flags=re.IGNORECASE)
    mots = phrase.split()
    if len(mots) <= 6 and sum(m[:1].isupper() for m in mots) >= max(2, len(mots) - 1):
        phrase = phrase[:1] + phrase[1:].lower()               # titre → phrase ordinaire
    return phrase


def _avec_termes(phrase, termes):
    for en, fr in termes:
        phrase = re.sub(rf"\b{re.escape(en)}s?\b", fr, phrase, flags=re.IGNORECASE)
    return phrase


@lru_cache
def _modele():
    from transformers import MarianMTModel, MarianTokenizer
    return MarianTokenizer.from_pretrained(MODELE), MarianMTModel.from_pretrained(MODELE)


def _traduire_lot(phrases):
    if not phrases:
        return []
    tok, modele = _modele()
    resultat = []
    for i in range(0, len(phrases), 8):
        entree = tok(phrases[i:i + 8], return_tensors="pt", padding=True, truncation=True)
        sortie = modele.generate(**entree, num_beams=4, max_new_tokens=256)
        resultat += tok.batch_decode(sortie, skip_special_tokens=True)
    return resultat


def _nombres(texte):
    return sorted(re.findall(r"\d+(?:[.,/]\d+)?", texte.replace(",", ".")))


def traduire(phrases, progression=print):
    """{anglais: {"fr": traduction, "termes_manquants": [...], "rejetee": bool}}, avec cache sur disque."""
    cache = json.loads(FICHIER_CACHE.read_text(encoding="utf-8")) if FICHIER_CACHE.exists() else {}
    a_faire = [p for p in dict.fromkeys(phrases) if p and p not in cache]
    for n, phrase in enumerate(a_faire, start=1):
        morceaux = [m for m in re.split(r"(?<=[.!?])\s+", _normaliser(phrase).strip()) if m]
        directes = _traduire_lot(morceaux)
        termes = [termes_imposes(m) for m in morceaux]
        a_refaire = [i for i, (t, fr) in enumerate(zip(termes, directes))
                     if any(not _present(f, fr) for _, f in t)]
        refaites = dict(zip(a_refaire, _traduire_lot([_avec_termes(morceaux[i], termes[i]) for i in a_refaire])))
        finales, manquants = [], []
        for i, fr in enumerate(directes):
            if i in refaites:
                score = lambda t: sum(_present(f, t) for _, f in termes[i])
                fr = max((fr, refaites[i]), key=score)
            finales.append(fr)
            manquants += [f"{en} = {f}" for en, f in termes[i] if not _present(f, fr)]
        francais = " ".join(finales)
        # rejetée : nombres différents, ou terme imposé encore absent (« Dirt in bearing » donnait une
        # grossièreté) ; seul le texte du manuel est alors affiché
        rejetee = _nombres(francais) != _nombres(phrase) or bool(manquants)
        cache[phrase] = {"fr": phrase if rejetee else francais, "proposee": francais,
                         "termes_manquants": manquants, "rejetee": rejetee}
        if n % 10 == 0 or n == len(a_faire):
            progression(f"Traduction opus-mt : {n}/{len(a_faire)}")
            FICHIER_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    relues = json.loads(FICHIER_RELUES.read_text(encoding="utf-8")) if FICHIER_RELUES.exists() else {}
    for phrase in dict.fromkeys(phrases):
        if phrase in relues and phrase in cache:
            fr = relues[phrase]
            cache[phrase] = {**cache[phrase], "fr": fr or phrase, "rejetee": fr is None, "relue": True}
    return cache
