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

