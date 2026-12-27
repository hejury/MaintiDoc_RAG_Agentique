"""Petit glossaire français → anglais de la maintenance (moteurs électriques, pompes).

Les manuels sont en anglais. Une traduction automatique peut se tromper de terme technique
(« graisse » traduit par « oil » au lieu de « grease »). Le glossaire sert à deux endroits :
- termes_anglais() ajoute les termes anglais à la requête de recherche (vectorielle et plein texte) ;
- consigne_traduction() les donne au LLM qui traduit la question.
Il s'applique à toutes les questions. Vocabulaire général du domaine, pas de réponse.
"""
import re
import unicodedata

# Clé : forme française (sans accents, minuscules ; « * » = toute fin de mot). Valeur : terme anglais.
GLOSSAIRE = {
    "graisse*": "grease", "graisser": "grease", "graissage": "greasing lubrication",
    "lubrifiant*": "lubricant", "lubrification": "lubrication", "huile*": "oil",
    "roulement*": "bearing", "palier*": "bearing", "garniture* mecanique*": "mechanical seal",
    "garniture*": "seal", "joint* torique*": "o-ring", "joint*": "gasket seal",
    "presse-etoupe": "stuffing box packing", "amorcage": "priming", "amorce*": "prime primed",
    "amorcer": "prime", "reamorcer": "reprime", "desamorce*": "loss of prime",
    "pompe*": "pump", "moteur*": "motor", "carcasse*": "frame", "roue*": "impeller",
    "turbine*": "impeller", "volute*": "volute casing", "bague* d'usure": "wear ring",
    "arbre*": "shaft", "accouplement*": "coupling", "alignement": "alignment",
    "enroulement*": "winding", "bobinage*": "winding", "isolement": "insulation",
    "isolation": "insulation", "plaque* signaletique*": "nameplate", "capot*": "cover",
    "ventilateur*": "fan", "degagement*": "clearance", "jeu": "clearance", "profondeur": "depth",
    "immersion": "submergence depth", "immergeable*": "immersible", "immerge": "submerged",
    "immergee*": "submerged", "immerges": "submerged", "submersible*": "submersible",
    "stockage": "storage", "stocker": "store storage", "entretien": "maintenance",
    "maintenance": "maintenance", "inspecter": "inspect", "inspection*": "inspection",
    "depannage": "troubleshooting", "panne*": "failure trouble", "debit*": "flow delivered",
    "debiter": "deliver", "aspiration": "suction", "refoulement": "discharge", "fuite*": "leak",
    "surchauffe*": "overheating", "bruit*": "noise", "couple": "torque", "tension": "voltage",
    "courant": "current", "fondation*": "foundation", "socle*": "base", "chassis": "base frame",
    "schema*": "diagram", "vue* en coupe": "cross section", "vue* eclatee*": "exploded view parts breakdown", "quantite*": "amount quantity", "frequence": "interval frequency",
    "temperature*": "temperature", "humidite": "humidity", "vanne*": "valve", "clapet*": "valve",
    "crepine*": "strainer", "tuyauterie*": "piping", "boulon*": "bolt", "serrage": "tightening",
    "capteur*": "sensor", "sonde*": "probe", "cable*": "cable", "demarrage": "starting",
    "sens de rotation": "direction of rotation", "entree d'air": "air inlet",
    "etancheite": "sealing", "cavitation": "cavitation", "usure": "wear", "remplacer": "replace",
    "demontage": "disassembly", "remontage": "reassembly", "levage": "lifting",
    "anneau* de levage": "lifting eye", "mise a la terre": "grounding", "protection thermique": "thermal protector",
}


def _sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFD", texte.lower()) if unicodedata.category(c) != "Mn")


def _motif(cle):
    mots = [re.escape(m).replace(r"\*", r"\w*") for m in cle.split()]
    return re.compile(r"\b" + r"\s+".join(mots) + r"\b")


_MOTIFS = [(_motif(cle), anglais) for cle, anglais in GLOSSAIRE.items()]


def termes_trouves(question):
    """[(terme français trouvé, terme anglais)] dans l'ordre du glossaire, sans doublon."""
    texte, trouves = _sans_accents(question), []
    for motif, anglais in _MOTIFS:
        m = motif.search(texte)
        if m and anglais not in (a for _, a in trouves):
            trouves.append((m.group(0), anglais))
    return trouves


def termes_anglais(question):
    """Termes anglais du glossaire correspondant aux mots de la question (chaîne, éventuellement vide)."""
    return " ".join(anglais for _, anglais in termes_trouves(question))


def enrichir(requete):
    """Requête + termes anglais du glossaire (pour la recherche)."""
    termes = termes_anglais(requete)
    return f"{requete} {termes}" if termes else requete


def consigne_traduction(question):
    """Lignes « français = anglais » à donner au LLM qui traduit la question."""
    return "; ".join(f"{fr} = {en}" for fr, en in termes_trouves(question))



# ---------- Paramètres d'un tableau de caractéristiques (rag/valeurs.py) ----------
# Mot ou expression français (même forme que GLOSSAIRE) → racines anglaises possibles, séparées par « | ». Sert
# seulement à reconnaître le paramètre demandé dans la première cellule d'une ligne de tableau.
PARAMETRES = {
    "pression*": "pressure", "temperature*": "temperature|temp", "maxima*": "maximum|max", "maximum": "maximum|max",
    "max": "maximum|max", "minima*": "minimum|min", "minimum": "minimum|min", "min": "minimum|min",
    "nominal*": "nominal|rated", "assigne*": "rated|nominal", "admissible*": "maximum|permissible|allowable",
    "fluide*": "fluid|liquid", "liquide*": "liquid|fluid", "debit*": "flow|capacity", "hauteur* manometrique*": "head",
    "hauteur*": "head|height", "vitesse*": "speed", "puissance*": "power", "diametre*": "diameter",
    "roue*": "impeller", "jeu": "clearance", "degagement*": "clearance", "bague* d'usure": "wear ring",
    "bague*": "ring", "usure": "wear", "huile*": "oil", "graisse*": "grease", "volume*": "volume",
    "quantite*": "quantity|amount", "intervalle*": "interval", "periodicite": "interval", "vidange*": "change",
    "regraissage": "regreasing", "palier*": "bearing", "roulement*": "bearing", "carter*": "housing",
    "logement*": "housing", "poids": "weight", "masse": "weight|mass", "tension": "voltage", "courant": "current",
    "intensite": "current", "frequence": "frequency", "rendement": "efficiency", "service": "operating",
    "fonctionnement": "operating", "continu*": "continuous", "aspiration": "suction", "refoulement": "discharge",
    "requis*": "required", "isolement": "insulation", "isolation": "insulation", "classe": "class",
    "indice* de protection": "protection", "degre* de protection": "protection", "protection": "protection",
    "couple": "torque", "ambiante*": "ambient", "ambiant*": "ambient", "altitude": "altitude",
    "resistance": "resistance", "taille*": "size", "carcasse*": "frame", "arbre*": "shaft",
    "garniture* mecanique*": "mechanical seal", "garniture*": "seal", "etancheite": "seal", "npsh": "npsh",
    "cote* entrainement": "drive-end|drive", "graisse* de roulement*": "bearing grease",
}
# Mots qui ne changent pas le paramètre demandé (questions, articles, équipement nommé à part).
MOTS_NEUTRES = set("""quelle quel quels quelles est sont c ce cet cette ces la le les l de du des d un une a au aux en
    pour par sur dans avec et ou qui que qu quoi combien faut il elle valeur valeurs donne donnez indique indiquez
    manuel modele type selon son sa ses leur me nous peux pouvez dire connaitre svp quelles quelle exacte exact
    pompe pompes moteur moteurs equipement machine version edition""".split())


LIAISONS = {"de", "du", "des", "d", "la", "le", "les", "l", "en", "a", "au", "aux", "par"}


def parametre_ecrit(question):
    """Le paramètre tel que la question l'écrit (« température maximale du fluide »), ou None : les mots du
    glossaire doivent se suivre, reliés seulement par « de », « du », « la »…"""
    texte = _sans_accents(question)
    if len(texte) != len(question):                  # caractères décomposés : positions incertaines
        return None
    places = []
    for cle in sorted(PARAMETRES, key=lambda c: -len(c)):
        for m in _motif(cle).finditer(texte):
            places.append((m.start(), m.end()))
            texte = texte[:m.start()] + " " * (m.end() - m.start()) + texte[m.end():]
    if not places:
        return None
    debut, fin = min(d for d, _ in places), max(f for _, f in places)
    if any(mot not in LIAISONS for mot in re.findall(r"[a-z0-9]+", texte[debut:fin])):
        return None
    return " ".join(question[debut:fin].split())


def mots_du_parametre(question):
    """[{racines anglaises possibles}] : une entrée par mot ou expression du paramètre demandé. [] si un mot
    de la question n'est ni neutre, ni une référence (« PMP301 », « v2 »), ni connu de PARAMETRES : la
    question n'est alors pas assez claire pour lire un tableau sans modèle."""
    texte = _sans_accents(question)
    trouves = []
    for cle in sorted(PARAMETRES, key=lambda c: -len(c)):          # expressions longues d'abord
        motif = _motif(cle)
        for m in motif.finditer(texte):
            trouves.append(set(PARAMETRES[cle].split("|")))
            texte = texte[:m.start()] + " " * (m.end() - m.start()) + texte[m.end():]
    for mot in re.findall(r"[a-z0-9]+", texte):
        if mot in MOTS_NEUTRES or re.search(r"\d", mot):
            continue
        return []
    return trouves
