"""Valeur d'un paramètre lue directement dans un tableau du manuel nommé, sans modèle (comme les voyants).

Conditions, toutes vérifiées par le code :
1. la question nomme un modèle précis (manuel visible par le profil, une seule version : rag.agent.manuel_nomme) ;
2. chaque mot utile de la question est connu du glossaire des paramètres (rag/glossaire.py, PARAMETRES) : un mot
   inconnu (« pression d'essai ») pourrait changer le sens, on ne répond pas ;
3. une seule ligne des tableaux de ce manuel a, dans sa première cellule, une racine anglaise de chacun de ces
   mots (« pression maximale » → pressure + maximum → « Maximum operating pressure »), et une seule cellule de
   valeur, dans l'unité de la grandeur demandée si elle est connue.
Plusieurs lignes ou plusieurs valeurs (conditions différentes) : on ne choisit pas, la question suit le chemin
habituel (agent). Les tableaux sont lus dans la base avec la condition d'accès du profil dans le WHERE.
"""
import re

from sqlalchemy import text

from rag import config
from rag.acces import clause
from rag.glossaire import mots_du_parametre, parametre_ecrit

DEPANNAGE = re.compile(r"symptom|cause|solution|problem|trouble|remed", re.IGNORECASE)

def racines(textes):
    """Racines anglaises (to_tsvector('english')) de chaque texte, en une seule requête."""
    from rag.indexation import _moteur
    if not textes:
        return []
    with _moteur().connect() as c:
        lignes = c.execute(text("SELECT to_tsvector('english', t)::text FROM unnest(CAST(:t AS text[])) "
                                "WITH ORDINALITY AS u(t, i) ORDER BY i"), {"t": list(textes)}).scalars().all()
    return [frozenset(re.findall(r"'([^']+)'", v or "")) for v in lignes]


def tableaux(source, profil):
    """Extraits « tableau » du manuel, visibles par le profil (condition d'accès dans le WHERE)."""
    from rag.indexation import _moteur
    from rag.recherche import _resultat
    condition, parametres = clause(profil)
    if condition == "FALSE":
        return []
    with _moteur().connect() as c:
        lignes = c.execute(text(
            f"SELECT text, metadata_ FROM data_{config.TABLE_CHUNKS} WHERE {condition} "
            "AND metadata_->>'source' = :s AND metadata_->>'type' = 'tableau' ORDER BY node_id"),
            {"s": source, **parametres}).all()
    return [_resultat(t, m) for t, m in lignes]


def candidates(question, source, profil):
    """[(extrait, tableau, ligne)] : lignes dont la première cellule contient chaque mot du paramètre demandé.
    None si un mot de la question n'est pas compris (on ne répond pas par le code)."""
    from rag.affichage import lire_tableau
    mots = mots_du_parametre(question)
    if not mots:
        return None
    alternatives = [a for m in mots for a in m]
    lignes = []
    for s in tableaux(source, profil):
        t = lire_tableau(s["texte"])
        if t and not DEPANNAGE.search(" ".join(t[1])):           # tableau de dépannage : pas des paramètres
            lignes += [(s, t, l) for l in t[2] if l and l[0].strip() and any(re.search(r"\d", c) for c in l[1:])]
    r = racines(alternatives + [l[0] for _, _, l in lignes])
    par_alternative = dict(zip(alternatives, r[:len(alternatives)]))
    trouvees = []
    for (s, t, l), etiquette in zip(lignes, r[len(alternatives):]):
        if all(any(par_alternative[a] and par_alternative[a] <= etiquette for a in m) for m in mots):
            trouvees.append((s, t, l))
    uniques = {}
    for s, t, l in trouvees:                       # un même tableau répété dans deux extraits : une seule ligne
        uniques.setdefault(tuple(c.lower() for c in l), (s, t, l))
    return list(uniques.values())


def valeur_unique(ligne, entete, unites):
    """La seule cellule de valeur de la ligne (hors première cellule), dans une unité demandée si elles sont
    connues ; None s'il y en a zéro ou plusieurs."""
    from rag.garde_fou import valeurs
    cellules = [(e, c) for e, c in zip(entete[1:], ligne[1:]) if re.search(r"\d", c)]
    if len(cellules) != 1:
        return None
    entete_valeur, cellule = cellules[0]
    if unites and not any(u in unites for _, _, u in valeurs(f"{cellule} {entete_valeur}")):
        return None
    return cellule


def phrase(question, etiquette, valeur, mots):
    """« Température maximale du fluide : **90 °C** (manuel : « Maximum fluid temperature ») ». Le paramètre est
    écrit en français avec les mots de la question seulement si chaque racine anglaise de l'étiquette du manuel
    vient de ces mots (traduction sûre) ; sinon le terme du manuel est gardé tel quel."""
    ecrit = parametre_ecrit(question)
    alternatives = [a for m in mots for a in m]
    r = racines([etiquette] + alternatives)
    couvertes = frozenset().union(*r[1:]) if len(r) > 1 else frozenset()
    if ecrit and r[0] and r[0] <= couvertes:
        return f"{ecrit[0].upper()}{ecrit[1:]} : **{valeur}** (manuel : « {etiquette} »)"
    return f"« {etiquette} » (terme du manuel) : **{valeur}**"


def valeur_de_tableau(question, source, profil):
    """{reponse, sources} si une seule ligne d'un tableau du manuel répond clairement ; sinon None."""
    from rag.agent import grandeur
    from rag.recherche import citation
    if not source:
        return None
    trouvees = candidates(question, source, profil)
    if not trouvees or len(trouvees) != 1:
        return None
    s, tableau, ligne = trouvees[0]
    valeur = valeur_unique(ligne, tableau[1], grandeur(question))
    if valeur is None:
        return None
    entete = tableau[1][ligne.index(valeur)] if valeur in ligne else ""
    unite = re.search(r"\(([^)]+)\)\s*$", entete)          # « Value (bar) » | « 10 » → « 10 bar »
    if unite and not re.search(r"[^\d\s.,/-]", valeur):
        valeur = f"{valeur} {unite.group(1)}"
    texte = phrase(question, ligne[0].strip(), valeur.strip(), mots_du_parametre(question))
    return {"reponse": f"{texte} {citation(s)}", "sources": [s], "ligne": ligne}
