"""Règles générales sur les valeurs, appliquées par le code à toute réponse (étape 4, tâche 4).

Elles viennent d'erreurs graves du premier passage d'évaluation (docs/rapport_evaluation.md), mais sont écrites
pour tous les cas, sans liste de questions :

1. Une valeur n'est affichée que si un extrait fourni la contient ET si la ligne où elle se trouve parle du
   paramètre demandé (« diamètre de la bride d'aspiration » : la ligne « Impeller diameter | 275 mm » ne parle pas
   d'aspiration). Sinon : « Je ne trouve pas cette information dans les manuels. »
2. Si la question nomme un modèle (référence de manuel : « MTR203 », « MN403 », « f00637 »), seules les sources de
   ce modèle peuvent justifier la réponse : une réponse tirée d'un autre manuel est remplacée par « Je ne trouve
   pas… », que le modèle nommé soit interdit au profil, inconnu ou simplement mal retrouvé.
3. Une caractéristique propre à chaque modèle (puissance, débit, vitesse, tension…) demandée sans modèle ni
   manuel, alors que plusieurs manuels visibles la donnent : le code demande le modèle au lieu de répondre.

La règle 4 (une demande d'historique ou de ticket réussie ne commence pas par « Je ne trouve pas… ») est dans
rag/graphe.py (étape « repondre »), seul endroit où l'historique est connu.
"""
import re
import unicodedata
from functools import lru_cache

from rag.glossaire import PARAMETRES, _motif

# Mots du paramètre qui le précisent sans le nommer : ils ne suffisent pas à reconnaître une ligne.
MODIFICATEURS = {"maximum", "max", "minimum", "min", "nominal", "rated", "permissible", "allowable", "operating",
                 "continuous", "required"}
# Référence de modèle ou de manuel : lettres puis au moins 3 chiffres (« MTR203 », « MN403 », « f00637 »).
REFERENCE = re.compile(r"\b[A-Za-z]{1,4}\d{3,}\b")
# Caractéristiques de plaque, différentes d'un modèle à l'autre (mot français → racine anglaise des manuels).
CARACTERISTIQUES = {
    "puissance*": "power", "debit*": "flow", "hauteur* manometrique*": "head", "vitesse*": "speed",
    "tension": "voltage", "intensite": "current", "courant": "current", "poids": "weight", "masse": "weight",
    "npsh": "npsh", "rendement": "efficiency", "frequence* nominale*": "frequency",
}


def _sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFD", (texte or "").lower()) if unicodedata.category(c) != "Mn")


@lru_cache(maxsize=512)
def _racines(texte):
    from rag.figures import lexemes
    return lexemes(texte)


# ---------- Règle 1 : la ligne de la valeur parle du paramètre demandé ----------
def parametre_demande(question):
    """[racines anglaises possibles de chaque mot du paramètre] (« pression maximale du fluide » →
    [{pressur}, {fluid, liquid}]) ; les mots qui précisent seulement (maximal, nominal…) sont retirés.
    [] si la question ne nomme aucun paramètre connu : la règle 1 ne s'applique pas."""
    texte = _sans_accents(question)
    entrees = []
    for cle in sorted(PARAMETRES, key=lambda c: -len(c)):          # expressions longues d'abord
        for m in _motif(cle).finditer(texte):
            possibles = [p for p in PARAMETRES[cle].split("|") if p not in MODIFICATEURS]
            if possibles:
                entrees.append(tuple(possibles))
            texte = texte[:m.start()] + " " * (m.end() - m.start()) + texte[m.end():]
    return entrees


# Mots de grandeur : une valeur de la bonne unité dans la ligne suffit à les couvrir (« Min. Quarts » pour une
# quantité d'huile, « 1470 rpm » pour une vitesse).
GRANDEURS = {"quantity", "amount", "volume", "weight", "mass", "pressure", "temperature", "temp", "interval", "speed",
             "voltage", "current", "frequency", "diameter", "clearance", "head", "power", "flow", "height"}


def parle_de(ligne, entrees, unites=()):
    """La ligne (avec l'en-tête de son tableau) parle-t-elle du paramètre demandé ? Plus de la moitié des mots du
    paramètre doivent y être nommés ; un mot de grandeur compte aussi si la ligne porte une valeur dans l'une des
    unités demandées. « Impeller diameter 275 mm » pour « diamètre de la bride d'aspiration » : 1 mot sur 2, refusé."""
    from rag.garde_fou import valeurs
    mots = _racines(ligne)
    unite_vue = bool(unites) and any(u in unites for _, _, u in valeurs(ligne))
    vus = sum(any(_racines(p) and _racines(p) <= mots for p in possibles)
              or (unite_vue and any(p in GRANDEURS for p in possibles)) for possibles in entrees)
    return 2 * vus > len(entrees)


def _lignes(texte):
    """Lignes d'un extrait : lignes de tableau (avec l'en-tête du tableau) ou phrases."""
    morceaux, entete = [], None
    for l in texte.splitlines():
        if l.lstrip().startswith("|"):
            if entete is None:                    # première ligne d'un tableau : son en-tête
                entete = l
                morceaux.append(l)
            elif not re.fullmatch(r"[\s|:\-]+", l):
                morceaux.append(f"{entete} {l}")
        else:
            entete = None
            morceaux += [p for p in re.split(r"(?<=[.;])\s+", l) if p.strip()]
    return morceaux


def valeur_justifiee(nombre, unite, sources, entrees, unites=()):
    """Une ligne d'un extrait contient-elle ce nombre (avec son unité) ET le paramètre demandé ?"""
    from rag.garde_fou import _nombres, valeurs
    for s in sources:
        for ligne in _lignes(s.get("texte", "")):
            if not parle_de(ligne, entrees, unites):
                continue
            if any(n == nombre and u == unite for _, n, u in valeurs(ligne)):
                return True
            if ligne.count("|") >= 2 and nombre in _nombres(ligne):      # tableau : l'unité peut être dans l'en-tête
                return True
    return False


def valeurs_sans_parametre(reponse, sources, question):
    """Valeurs de la réponse (nombre + unité) si AUCUNE n'est reliée au paramètre demandé par une ligne des
    extraits ; [] sinon, ou si la question ne nomme pas de paramètre connu (règle non applicable). Une réponse
    qui donne la bonne valeur et, en plus, une valeur voisine du même tableau (déjà vérifiée par le garde-fou)
    est gardée."""
    from rag.garde_fou import valeurs
    entrees = parametre_demande(question)
    trouvees = valeurs(reponse)
    if not entrees or not trouvees:
        return []
    unites = _unites(question)
    if any(valeur_justifiee(nombre, unite, sources, entrees, unites) for _, nombre, unite in trouvees):
        return []
    return [texte for texte, _, _ in trouvees]


def extrait_pertinent(texte, question):
    """Un extrait affiché à la place d'une rédaction parle-t-il du paramètre demandé (une ligne avec un nombre) ?"""
    entrees = parametre_demande(question)
    if not entrees:
        return True
    unites = _unites(question)
    return any(re.search(r"\d", l) and parle_de(l, entrees, unites) for l in _lignes(texte))


def _unites(question):
    from rag.agent import grandeur
    return grandeur(question)


# ---------- Règle 2 : le modèle nommé, et lui seul, justifie la réponse ----------
def _prefixes():
    """Préfixes de lettres des références du corpus (« MTR », « PMP », « MN », « F ») : « MTR999 », inconnu, est
    reconnu comme un modèle ; « NU210 » (un roulement) ne l'est pas."""
    from rag.documents import documents
    return {re.match(r"[A-Za-z]*", d.get("reference") or "").group(0).upper()
            for d in documents().values() if REFERENCE.fullmatch(d.get("reference") or "")} - {""}


def references_nommees(question):
    """Références de modèle ou de manuel écrites dans la question, en majuscules (« mtr203 » → « MTR203 »)."""
    prefixes = _prefixes()
    return {r.upper() for r in REFERENCE.findall(question or "")
            if re.match(r"[A-Za-z]*", r).group(0).upper() in prefixes}


def sources_du_modele(sources, references):
    from rag.recherche import nom_manuel
    return [s for s in sources if nom_manuel(s.get("source")).upper() in references]


# ---------- Règle 3 : caractéristique propre au modèle, demandée sans modèle ----------
def caracteristique_demandee(question):
    """Racines anglaises des caractéristiques de plaque nommées par la question (« puissance » → {power})."""
    texte = _sans_accents(question)
    return {anglais for cle, anglais in CARACTERISTIQUES.items() if _motif(cle).search(texte)}


def modele_a_preciser(question, source, profil=None):
    """Manuels visibles qui donnent la caractéristique demandée, si la question ne dit pas de quel modèle il s'agit
    et que plusieurs manuels la donnent ; sinon []. Une référence quelconque (modèle, carcasse « 210TY ») ou un
    manuel choisi suffit à ne pas demander."""
    from rag.recherche import manuels_avec_termes
    if source or re.search(r"\b[A-Za-z]{0,4}\d{2,}[A-Za-z]{0,2}\b", question or ""):
        return []
    termes = caracteristique_demandee(question)
    if not termes:
        return []
    manuels = set()
    for t in termes:
        manuels |= set(manuels_avec_termes({t}, profil))
    return sorted(manuels) if len(manuels) >= 2 else []
