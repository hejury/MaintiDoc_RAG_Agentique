"""Jeu de données du reranker (livrable L2.3) : questions en français, passage pertinent, négatif difficile.

Lancer :  uv run python scripts/jeu_reranker.py            (base PGVector et Ollama démarrés ; environ 30 min)
          uv run python scripts/jeu_reranker.py --controles (relit data/reranker/ et refait les contrôles)

Sources : data/corpus/fiches.json (la réponse attendue de chaque question) et les passages réels de la base
(table data_chunks), seulement pour les 27 documents FICTIFS (MTR2xx, PMP3xx). Aucun texte d'ABB ni de Pentair.
Chaque passage commence par sa ligne « Reference | Version | Equipment | Section » (rag.documents.passage_complet,
la fonction que le reranker de l'application utilisera), y compris le dépannage et les figures.

Méthode (détail : docs/jeu_de_donnees.md) :
- un « fait » = une ligne de manuel connue d'avance (valeur, voyant, alarme, panne, entretien, étape de procédure,
  phrase de sécurité) ; sa « clé » est cette ligne normalisée, ses « valeurs » les nombres avec unité de la réponse ;
- pertinent = passage du bon document qui contient la clé (ou toutes les valeurs) ; pour une question qui ne nomme
  pas l'équipement, tous les passages valables de tous les documents fictifs sont pertinents ;
- négatif difficile = même sujet dans un autre modèle, autre version (MTR205), ou passage bien classé par la
  recherche actuelle ; le code vérifie qu'il ne contient ni la clé ni toutes les valeurs de la réponse ;
- séparation par équipement (70 / 15 / 15 %), MTR205 v1 et v2 ensemble ; modèles de phrases disjoints entre
  entraînement, validation et test ; questions de contrôle, inédites et des photos exclues de l'entraînement ;
- validation et test : les 20 premiers candidats de la recherche actuelle (traduction par le modèle, puis
  recherche hybride), avec leur pertinence, pour nDCG@5 et MRR@10.
"""
import csv
import hashlib
import json
import math
import random
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "scripts"))

DOSSIER = RACINE / "data" / "reranker"
FICHES = RACINE / "data" / "corpus" / "fiches.json"
GRAINE = 2026
PARTIES = ("entrainement", "validation", "test")
REF_PAR_PARTIE = {"entrainement": 9, "validation": 2, "test": 2}       # par famille (13 références chacune)
FICTIF = re.compile(r"^(MTR2\d\d|PMP3\d\d)_v\d+\.pdf$")
N_CANDIDATS = 20

# ---------- Normalisation et correspondance ----------
def norm(texte):
    texte = unicodedata.normalize("NFKD", str(texte)).encode("ascii", "ignore").decode().lower()
    texte = re.sub(r"<br\s*/?>", " ", texte)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", texte).split())


def contient(passage_norm, morceau):
    return bool(morceau) and f" {morceau} " in f" {passage_norm} "


def valeurs_de(texte):
    """Nombres avec leur unité (« 5 g », « 4000 operating hours », « 2.5 m3/h ») d'une phrase, normalisés."""
    return [norm(m.group(0)) for m in re.finditer(
        r"\d+(?:\.\d+)?\s*(?:operating hours|minutes|months|mm/s|m3/h|MOhm|bar|kW|kg|rpm|°C|Hz|mm|g|L|V|A|m)\b", texte)]


# ---------- Formes françaises ----------
EQUIPEMENT = {
    "moteur": {"art": "le moteur {ref}", "du": "du moteur {ref}", "sur": "sur le moteur {ref}", "un": "un moteur",
               "mon": "Mon moteur", "un_cap": "Un moteur"},
    "pompe": {"art": "la pompe {ref}", "du": "de la pompe {ref}", "sur": "sur la pompe {ref}", "un": "une pompe",
              "mon": "Ma pompe", "un_cap": "Une pompe"},
}
PARAMETRES = {
    "rated_power_kw": "la puissance nominale", "rated_voltage_v": "la tension nominale", "frequency_hz": "la fréquence",
    "rated_speed_rpm": "la vitesse nominale", "rated_current_a": "le courant nominal à 400 V",
    "frame_size": "la taille de carcasse", "insulation_class": "la classe d'isolation",
    "protection": "l'indice de protection", "weight_kg": "le poids", "bearing_drive_end": "le roulement côté accouplement",
    "grease_type": "le type de graisse des roulements", "grease_per_bearing_g": "la quantité de graisse par roulement",
    "regrease_interval_h": "l'intervalle de regraissage", "max_ambient_c": "la température ambiante maximale",
    "max_altitude_m": "l'altitude maximale", "insulation_min_mohm": "la résistance d'isolement minimale",
    "vibration_limit_mm_s": "la limite de vibrations", "nominal_flow_m3h": "le débit nominal",
    "nominal_head_m": "la hauteur manométrique nominale", "min_flow_m3h": "le débit minimal continu",
    "speed_rpm": "la vitesse de rotation", "motor_power_kw": "la puissance du moteur",
    "max_operating_pressure_bar": "la pression de service maximale", "max_fluid_temp_c": "la température maximale du liquide",
    "npsh_required_m": "le NPSH requis", "impeller_diameter_mm": "le diamètre de la roue",
    "seal_type": "le type de garniture d'étanchéité", "wear_ring_max_clearance_mm": "le jeu maximal des bagues d'usure",
    "bearing_oil_change_h": "l'intervalle de vidange de l'huile des paliers", "oil_volume_l": "le volume d'huile du palier",
}
COULEURS = {"Green": "vert", "Orange": "orange", "Red": "rouge"}
ETATS = {"Steady": "fixe", "Flashing": "clignotant"}
SYMPTOMES = {
    "Motor will not start": "ne démarre pas", "Motor overheats": "chauffe trop", "Excessive vibration": "vibre trop",
    "Bearing noise": "a un roulement bruyant", "Insufficient flow or pressure": "manque de débit ou de pression",
    "No liquid delivered": "ne débite plus rien", "Noise and vibration": "fait du bruit et vibre",
    "Seal leakage": "fuit au niveau de la garniture",
}
TACHES = [
    (r"Check for abnormal noise", "contrôler le bruit, les vibrations et la température"),
    (r"Clean the cooling fins", "nettoyer les ailettes de refroidissement et le capot du ventilateur"),
    (r"Regrease each bearing", "regraisser les roulements"),
    (r"Measure insulation resistance", "mesurer la résistance d'isolement"),
    (r"Check for leaks at the seal", "vérifier l'absence de fuite à la garniture"),
    (r"Clean the suction strainer", "nettoyer la crépine d'aspiration"),
    (r"Measure wear ring clearance", "mesurer le jeu des bagues d'usure"),
    (r"Change the bearing housing oil", "vidanger l'huile du palier"),
]
ETAPES = [
    (r"Disconnect and lock out the power supply, then wait", "que faut-il faire avant de commencer le regraissage"),
    (r"Clean the grease nipple", "que faut-il faire du graisseur et du bouchon de sortie au début du regraissage"),
    (r"Inject .* into each bearing", "combien de graisse faut-il injecter dans chaque roulement au regraissage"),
    (r"Run the motor for", "combien de temps faut-il faire tourner le moteur bouchon de sortie retiré"),
    (r"Refit the outlet plug", "que faut-il faire à la fin du regraissage"),
    (r"Check that the power supply is disconnected", "que faut-il vérifier avant d'ouvrir le bouchon de purge"),
    (r"Open the suction valve fully", "comment régler les vannes d'aspiration et de refoulement avant l'amorçage"),
    (r"Fill the pump casing", "comment remplir le corps de pompe pour l'amorcer"),
    (r"Refit the vent plug", "que faut-il faire une fois le corps de pompe rempli"),
    (r"Open the discharge valve slowly", "comment ouvrir la vanne de refoulement au démarrage"),
]
PROCEDURES = {"Bearing regreasing procedure": ("le regraissage", "regraisser les roulements d'un moteur"),
              "Priming and start-up procedure": ("l'amorçage", "amorcer et démarrer une pompe")}
SECURITE = [
    (r"WARNING: Hazardous voltage\.$", "quel danger signale l'avertissement de sécurité"),
    (r"WARNING: Hazardous voltage and pressurised liquid\.", "quels dangers signale l'avertissement de sécurité"),
    (r"Before any inspection or maintenance", "que faut-il faire avant toute inspection ou intervention"),
    (r"Before any maintenance, disconnect", "que faut-il faire avant toute intervention de maintenance"),
    (r"Only qualified personnel", "qui a le droit d'intervenir"),
]


def intervalle_fr(texte):
    if m := re.fullmatch(r"Every (\d+) operating hours", texte):
        return f"toutes les {m.group(1)} heures de fonctionnement"
    if m := re.fullmatch(r"Every (\d+) months", texte):
        return f"tous les {m.group(1)} mois"
    return {"Every day": "chaque jour", "Every week": "chaque semaine", "Every month": "chaque mois",
            "Every year": "chaque année"}[texte]


def premiere(liste, texte):
    return next(fr for motif, fr in liste if re.search(motif, texte))


def cap(texte):
    return texte[:1].upper() + texte[1:]


# ---------- Modèles de phrases : chaque partie a les siens (indices 0-5 entraînement, 6-7 validation, 8-9 test) ----
MODELES = {
    "valeur": [
        "{Param} {du} ?", "Quelle valeur pour {param} {du} ?", "Je cherche {param} {du}, c'est combien ?",
        "{param_en} {ref}", "Dans le manuel {du}, que vaut {param} ?",
        "Pour une intervention sur {art}, j'ai besoin de connaître {param} donnée dans les caractéristiques techniques.",
        "Donne-moi {param} {du}.", "C'est quoi {param} sur {art} ?",
        "Sur la fiche technique {du}, quelle est la valeur de « {param_en} » ?",
        "Avant de remplacer une pièce sur {art}, je dois vérifier {param} : que dit la documentation ?"],
    "voyant": [
        "Que signifie le voyant {couleur} {sur} ?", "Voyant {couleur} {etat} {sur}, ça veut dire quoi ?",
        "Signification du voyant {couleur_en} {du} ?", "Le voyant {couleur} s'allume {sur}, c'est grave ?",
        "J'ai un voyant {couleur} {etat} sur le panneau {du}, qu'est-ce qu'il indique ?", "{ref} voyant {couleur}",
        "Pourquoi le voyant {couleur} est-il allumé {sur} ?", "Que m'indique le témoin {couleur} {du} ?",
        "En arrivant sur site, je vois le témoin lumineux {couleur} {etat} sur le tableau de commande {du} ; que dois-je comprendre ?",
        "État « {couleur_en} » dans le tableau des voyants {du} : quelle signification ?"],
    "alarme": [
        "Que signifie le code {code} {sur} ?", "Alarme {code} {sur}, que faire ?", "{Art} affiche {code}, c'est quoi ?",
        "{code} {ref}", "Le code d'alarme {code} apparaît sur l'afficheur {du} : quelle est la cause et l'action à mener ?",
        "Description de l'alarme {code} {du} ?",
        "Que dois-je faire quand {art} affiche l'alarme {code} ?", "Code {code} {sur} : signification ?",
        "Message {code} sur l'écran {du} depuis le redémarrage, qu'est-ce que ça veut dire et comment réagir ?",
        "Dans le tableau « Alarm Codes » {du}, à quoi correspond {code} ?"],
    "panne": [
        "{Art} {sym}, que vérifier ?", "Pourquoi {art} {sym} ?", "{symptome_en} {ref} : causes ?",
        "{Art} {sym} depuis ce matin, quelles sont les causes possibles et les solutions ?",
        "Dépannage {du} : l'équipement {sym}.", "{ref} {sym}",
        "Que faire si {art} {sym} ?", "Causes possibles quand {art} {sym} ?",
        "Intervention en cours : {art} {sym} ; qu'est-ce que le manuel conseille de contrôler ?",
        "Selon le tableau de dépannage {du}, d'où peut venir le problème si l'équipement {sym} ?"],
    "entretien": [
        "À quelle fréquence faut-il {tache} {du} ?", "Tous les combien faut-il {tache} sur {art} ?",
        "Que faut-il faire {intervalle} sur {art} ?", "{ref} : quand {tache} ?",
        "Maintenance Schedule {du} : quelle tâche « {intervalle_en} » ?",
        "Pour préparer le planning d'entretien {du}, je dois savoir à quel intervalle il faut {tache}.",
        "Quel intervalle d'entretien pour {tache} {du} ?", "Quelle opération d'entretien est prévue {intervalle} pour {art} ?",
        "Combien de temps peut-on attendre avant de devoir {tache} sur {art} ?",
        "Dans le programme de maintenance {du}, qu'est-ce qui est demandé {intervalle} ?"],
    "procédure": [
        "{Etape} sur {art} ?", "Procédure {du} : {etape} ?", "{ref} {etape} ?",
        "Je fais {proc} sur {art} : {etape} ?", "Pour {art}, {etape} ?",
        "Étape de la procédure « {titre_en} » {du} : {etape} ?",
        "D'après le manuel {du}, {etape} ?", "{Etape}, pour {art} ?",
        "Je suis devant {art} pour {proc} et j'ai un doute : {etape} ?",
        "Rappelez-moi, pour {proc} {du}, {etape}."],
    "sécurité": [
        "{Secu} sur {art} ?", "Sécurité {du} : {secu} ?", "{ref} sécurité : {secu} ?",
        "Avant de travailler sur {art}, {secu} ?", "Consignes de sécurité {du} : {secu} ?",
        "Selon la partie « Safety » {du}, {secu} ?",
        "Côté sécurité, pour {art}, {secu} ?", "Le manuel {du} : {secu} ?",
        "Je dois intervenir demain sur {art} avec un apprenti ; {secu} ?",
        "Rappel des règles de sécurité pour {art} : {secu} ?"],
}
# Questions qui ne nomment pas l'équipement (indices 0-2 entraînement, 3 validation, 4 test)
MODELES_GENERAUX = {
    "alarme": ["Que signifie le code {code} ?", "Alarme {code}, que faire ?", "{code} sur l'afficheur, c'est quoi ?",
               "Code d'alarme {code} : signification ?",
               "Un équipement affiche {code}, comment réagir d'après les manuels ?"],
    "voyant": ["Que signifie un voyant {couleur} {etat} sur {un} ?", "Voyant {couleur} sur {un}, ça veut dire quoi ?",
               "{Un} avec le voyant {couleur} allumé : normal ?", "Témoin {couleur} allumé sur {un} : signification ?",
               "Sur le panneau d'{un}, le voyant {couleur} est {etat}, qu'est-ce que ça indique ?"],
    "panne": ["{Mon} {sym}, que vérifier ?", "{Mon} {sym}, pourquoi ?", "Que faire quand {un} {sym} ?",
              "Causes possibles quand {un} {sym} ?",
              "{Un} {sym} sur le chantier : qu'est-ce que les manuels conseillent de contrôler ?"],
    "procédure": ["Comment {proc_inf} ?", "Procédure pour {proc_inf} ?", "Étapes pour {proc_inf}",
                  "Quelles sont les étapes pour {proc_inf} ?", "Je n'ai jamais fait {proc} : comment on procède ?"],
    "sécurité": ["Qui a le droit d'intervenir sur {un} ?", "Personnel autorisé sur {un} ?",
                 "Qui peut travailler sur {un} ?", "Faut-il une qualification pour intervenir sur {un} ?",
                 "Un intérimaire non formé peut-il intervenir sur {un} ?"],
}
TABLEAU_DU_TYPE = {"valeur": "Table 2-1 Technical Data", "entretien": "Table 3-1 Maintenance Schedule",
                   "voyant": "Table 4-1 Status Indicators", "alarme": "Table 4-2 Alarm Codes"}
POOLS = {"entrainement": range(0, 6), "validation": range(6, 8), "test": range(8, 10)}
POOLS_GENERAUX = {"entrainement": range(0, 3), "validation": range(3, 4), "test": range(4, 5)}
QUESTIONS_PAR_FAIT = {"valeur": 1, "voyant": 2, "alarme": 1.5, "panne": 1.5, "entretien": 1.5, "procédure": 1,
                      "sécurité": 2}
VALEURS_PAR_DOCUMENT = 6


# ---------- Chargement ----------
def passages():
    """Passages des documents fictifs : element_id → {texte (tel qu'indexé), norm, source, page, type, …}."""
    from sqlalchemy import text
    from rag.documents import passage_complet
    from rag.indexation import _moteur
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(
            "SELECT text, metadata_ FROM data_chunks WHERE metadata_->>'source' ~ '^(MTR2[0-9][0-9]|PMP3[0-9][0-9])_v[0-9]+[.]pdf$'"
        )).all()
    sortie = {}
    for texte, meta in lignes:
        texte = passage_complet(texte, meta)             # dépannage et figures : ligne de contexte ajoutée
        corps = texte.split("\n", 1)[1] if "\n" in texte else texte
        symptome = re.search(r"symptom: ([^(\n]+)", texte) if meta.get("type") == "depannage" else None
        role = corps.splitlines()[0].strip() if meta.get("type") == "tableau" else \
            f"symptôme {symptome.group(1).strip()}" if symptome else f"{meta.get('type')} p{meta.get('page')}"
        sortie[meta["element_id"]] = {"element_id": meta["element_id"], "texte": texte, "norm": norm(texte),
                                      "source": meta["source"], "document_id": meta["document_id"],
                                      "famille": meta.get("famille"), "reference": meta.get("reference"),
                                      "page": meta.get("page"), "type": meta.get("type"), "role": role}
    return sortie


def fiches():
    import generer_corpus
    libelles = {"moteur": generer_corpus.LIBELLES_MOTEUR, "pompe": generer_corpus.LIBELLES_POMPE}
    documents = json.loads(FICHES.read_text(encoding="utf-8"))["documents"]
    for f in documents:
        f["source"] = f"{f['reference']}_v{f['version']}.pdf"
        f["libelles"] = libelles[f["famille"]]
        f["valeur_txt"] = generer_corpus.valeur
    return documents


def nom_ref(f, toutes):
    deux = sum(1 for g in toutes if g["reference"] == f["reference"]) > 1
    return f"{f['reference']} v{f['version']}" if deux else f["reference"]


# ---------- Faits ----------
def faits(documents):
    """Un fait par ligne de manuel connue : type, document, clé, valeurs et champs des modèles de phrases."""
    sortie = []
    for f in documents:
        ref, fam = nom_ref(f, documents), f["famille"]
        base = {"source": f["source"], "reference": f["reference"], "famille": fam, "ref": ref,
                **{k: v.format(ref=ref) for k, v in EQUIPEMENT[fam].items()}}
        for cle, libelle, unite in f["libelles"]:
            texte = f["valeur_txt"](f["valeurs"][cle], unite)
            v = valeurs_de(texte) if re.search(r"\d", texte) and unite else []
            sortie.append({**base, "type": "valeur", "cle": norm(f"{libelle} {texte}"), "valeurs": v,
                           "reponse": f"{libelle} : {texte}", "param": PARAMETRES[cle], "param_en": libelle})
        for e in f["entretien"]:
            sortie.append({**base, "type": "entretien", "cle": norm(f"{e['intervalle']} {e['tache']}"),
                           "valeurs": valeurs_de(e["intervalle"]), "reponse": f"{e['intervalle']} : {e['tache']}",
                           "tache": premiere(TACHES, e["tache"]), "intervalle": intervalle_fr(e["intervalle"]),
                           "intervalle_en": e["intervalle"]})
        for x in f["voyants"]:
            sortie.append({**base, "type": "voyant", "cle": norm(x["signification"]), "valeurs": [],
                           "reponse": f"{x['voyant']} ({x['etat']}) : {x['signification']}",
                           "couleur": COULEURS[x["voyant"]], "couleur_en": x["voyant"], "etat": ETATS[x["etat"]]})
        for a in f["alarmes"]:
            sortie.append({**base, "type": "alarme", "cle": norm(f"{a['code']} {a['description']}"), "valeurs": [],
                           "reponse": f"{a['code']} : {a['description']} — {a['action']}", "code": a["code"]})
        for s in f["depannage"]:
            if s["symptome"] not in SYMPTOMES:
                continue                                   # « Orange indicator on » : déjà couvert par les voyants
            sortie.append({**base, "type": "panne", "cle": norm(s["causes"][0]["cause"]), "valeurs": [],
                           "reponse": f"{s['symptome']} : " + " ; ".join(c["cause"] for c in s["causes"]),
                           "sym": SYMPTOMES[s["symptome"]], "symptome_en": s["symptome"]})
        proc, _ = PROCEDURES[f["procedure"]["titre"]]
        for etape in f["procedure"]["etapes"]:
            sortie.append({**base, "type": "procédure", "cle": norm(etape), "valeurs": valeurs_de(etape),
                           "reponse": etape, "etape": premiere(ETAPES, etape), "proc": proc,
                           "titre_en": f["procedure"]["titre"]})
        for phrase in re.split(r"(?<=\.)\s+", f["securite"].strip()):
            sortie.append({**base, "type": "sécurité", "cle": norm(phrase), "valeurs": [], "reponse": phrase,
                           "secu": premiere(SECURITE, phrase)})
    return sortie


def faits_generaux(documents):
    """Questions sans équipement : la même réponse dans plusieurs documents (code d'alarme, voyant vert ou rouge,
    symptôme, procédure, personnel qualifié)."""
    groupes = defaultdict(lambda: {"sources": set()})
    for f in documents:
        fam = f["famille"]
        for a in f["alarmes"]:
            g = groupes[("alarme", fam, a["code"], a["description"])]
            g.update(type="alarme", famille=fam, cle=norm(f"{a['code']} {a['description']}"), code=a["code"],
                     reponse=f"{a['code']} : {a['description']}")
            g["sources"].add(f["source"])
        for x in f["voyants"]:
            if x["voyant"] == "Orange":
                continue                                   # sens différent selon le modèle : clarification
            g = groupes[("voyant", fam, x["voyant"], x["signification"])]
            g.update(type="voyant", famille=fam, cle=norm(x["signification"]), couleur=COULEURS[x["voyant"]],
                     etat=ETATS[x["etat"]], reponse=f"{x['voyant']} : {x['signification']}")
            g["sources"].add(f["source"])
        for s in f["depannage"]:
            if s["symptome"] in SYMPTOMES:
                g = groupes[("panne", fam, s["symptome"])]
                g.update(type="panne", famille=fam, cle=norm(s["symptome"]), sym=SYMPTOMES[s["symptome"]],
                         reponse=s["symptome"])
                g["sources"].add(f["source"])
        proc, proc_inf = PROCEDURES[f["procedure"]["titre"]]
        g = groupes[("procédure", fam)]
        g.update(type="procédure", famille=fam, cle=norm(f["procedure"]["titre"]), proc=proc, proc_inf=proc_inf,
                 reponse=f["procedure"]["titre"])
        g["sources"].add(f["source"])
        if fam == "moteur":
            g = groupes[("sécurité", fam)]
            g.update(type="sécurité", famille=fam, cle=norm("Only qualified personnel may work on this motor."),
                     reponse="Only qualified personnel may work on this motor.")
            g["sources"].add(f["source"])
    sortie = []
    for g in groupes.values():
        if len(g["sources"]) >= 2:
            sortie.append({**g, "valeurs": [], **{k: v for k, v in EQUIPEMENT[g["famille"]].items() if k in ("un", "mon")},
                           "Un": EQUIPEMENT[g["famille"]]["un_cap"], "Mon": EQUIPEMENT[g["famille"]]["mon"]})
    return sortie


# ---------- Pertinence et négatifs ----------
def repond(p, fait):
    return contient(p["norm"], fait["cle"]) or (fait["valeurs"] and all(contient(p["norm"], v) for v in fait["valeurs"]))


def pertinents(fait, tous):
    sources = fait["sources"] if "sources" in fait else {fait["source"]}
    return [p for p in tous.values() if p["source"] in sources and repond(p, fait)]


def negatif_valide(p, fait, ids_pertinents):
    return p["element_id"] not in ids_pertinents and not repond(p, fait)


# ---------- Séparation ----------
def separer(documents):
    """Référence → partie, par famille : 9 / 2 / 2 références. MTR205 v1 et v2 ont la même référence."""
    aleas = random.Random(GRAINE)
    partie = {}
    for fam in ("moteur", "pompe"):
        refs = sorted({f["reference"] for f in documents if f["famille"] == fam})
        aleas.shuffle(refs)
        debut = 0
        for nom in PARTIES:
            for r in refs[debut:debut + REF_PAR_PARTIE[nom]]:
                partie[r] = nom
            debut += REF_PAR_PARTIE[nom]
    return partie


def questions_protegees():
    """Questions de contrôle, inédites, des 25 rangs et des photos : jamais dans l'entraînement."""
    import tests_questions as tq
    protegees = [q["question"] for liste in (tq.QUESTIONS, tq.QUESTIONS_CONTROLE, tq.QUESTIONS_CORPUS,
                                             tq.QUESTIONS_INEDITES, tq.QUESTIONS_NOUVELLES) for q in liste]
    attendus = json.loads((RACINE / "tests" / "photos" / "attendus.json").read_text(encoding="utf-8"))["photos"]
    return protegees + [a["question"] for a in attendus]


def proche(a, b):
    """Deux questions trop proches : 60 % de mots en commun (indice de Jaccard), ou même texte normalisé."""
    ma, mb = set(norm(a).split()), set(norm(b).split())
    return norm(a) == norm(b) or (ma and mb and len(ma & mb) / len(ma | mb) >= 0.6)


# ---------- Construction ----------
def construire():
    from rag.recherche import rechercher
    aleas = random.Random(GRAINE)
    tous = passages()
    documents = fiches()
    partie_de = separer(documents)
    protegees = questions_protegees()
    exemples, ecartes = [], Counter()

    def recherche(question, partie_docs):
        resultats = rechercher(question, k=30, profil="responsable", reclasser=False)
        return [tous[r["element_id"]] for r in resultats
                if r.get("element_id") in tous and tous[r["element_id"]]["source"] in partie_docs]

    def ajouter(fait, question, modele, partie, partie_docs):
        pert = pertinents(fait, tous)
        ids = {p["element_id"] for p in pert}
        positifs = [p for p in pert if p["source"] in partie_docs]
        if not positifs:
            ecartes["aucun passage pertinent"] += 1
            return
        prefere = TABLEAU_DU_TYPE.get(fait["type"])          # le passage qui répond le plus directement
        panne, texte = fait["type"] == "panne", fait["type"] in ("procédure", "sécurité")
        positif = sorted(positifs, key=lambda p: (p["role"] != prefere, p["role"].startswith("symptôme") != panne,
                                                  p["type"] != ("texte" if texte else "tableau"), p["element_id"]))[0]
        if partie == "entrainement" and any(proche(question, q) for q in protegees):
            ecartes["question protégée (contrôle, inédite, photo)"] += 1
            return
        candidats = {"autre version": [], "autre modèle": [], "recherche": []}
        for p in tous.values():
            if p["source"] not in partie_docs or not negatif_valide(p, fait, ids):
                continue
            if p["role"] == positif["role"] and p["source"] != positif["source"]:
                meme_ref = p["reference"] == positif["reference"]
                candidats["autre version" if meme_ref else "autre modèle"].append(p)
        candidats["autre modèle"] = [p for p in candidats["autre modèle"] if p["famille"] == positif["famille"]] \
            or candidats["autre modèle"]
        candidats["recherche"] = [p for p in recherche(question, partie_docs) if negatif_valide(p, fait, ids)][:3]
        if candidats["autre version"] and aleas.random() < 0.7:
            genre = "autre version"
        else:
            possibles = [g for g in ("autre modèle", "recherche") if candidats[g]]
            if not possibles:
                ecartes["aucun négatif valide"] += 1
                return
            genre = aleas.choice(possibles)
        negatif = candidats[genre][0] if genre == "recherche" else aleas.choice(candidats[genre])
        exemples.append({
            "partie": partie, "question": question, "passage_pertinent": positif["texte"],
            "passage_negatif": negatif["texte"], "element_id": positif["element_id"],
            "element_id_negatif": negatif["element_id"], "type_negatif": genre,
            "document_id": positif["document_id"], "document_id_negatif": negatif["document_id"],
            "famille": fait["famille"], "type": fait["type"], "reponse": fait["reponse"],
            "nomme_equipement": "sources" not in fait, "pertinents": sorted(ids), "modele_phrase": modele,
            "cle": fait["cle"], "valeurs": fait["valeurs"]})

    # Questions qui nomment l'équipement
    par_type = defaultdict(list)
    for fait in faits(documents):
        par_type[fait["type"]].append(fait)
    for type_, liste in par_type.items():
        if type_ == "valeur":                          # 6 caractéristiques tirées au hasard par document
            par_doc = defaultdict(list)
            for f in liste:
                par_doc[f["source"]].append(f)
            liste = [f for s in sorted(par_doc) for f in aleas.sample(par_doc[s], VALEURS_PAR_DOCUMENT)]
        for fait in liste:
            partie = partie_de[fait["reference"]]
            docs = {f["source"] for f in documents if partie_de[f["reference"]] == partie}
            nombre = QUESTIONS_PAR_FAIT[type_]
            nombre = int(nombre) + (aleas.random() < nombre - int(nombre))
            for modele in aleas.sample(list(POOLS[partie]), min(nombre, len(POOLS[partie]))):
                champs = {**fait, **{cap(k): cap(v) for k, v in fait.items() if isinstance(v, str)}}
                question = " ".join(MODELES[type_][modele].format(**champs).split())
                ajouter(fait, question, f"{type_}-{modele}", partie, docs)

    # Questions qui ne nomment pas l'équipement : la partie est tirée, les passages sont pris dans ses documents
    for n, fait in enumerate(sorted(faits_generaux(documents), key=lambda f: (f["type"], f["famille"], f["cle"]))):
        partie = ("entrainement",) * 14 + ("validation",) * 3 + ("test",) * 3
        partie = partie[n % 20]
        docs = {f["source"] for f in documents if partie_de[f["reference"]] == partie}
        for modele in aleas.sample(list(POOLS_GENERAUX[partie]), min(2, len(POOLS_GENERAUX[partie]))):
            champs = {**fait, **{cap(k): cap(v) for k, v in fait.items() if isinstance(v, str)}}
            question = " ".join(MODELES_GENERAUX[fait["type"]][modele].format(**champs).split())
            ajouter(fait, question, f"general-{fait['type']}-{modele}", partie, docs)

    # Doublons de question : on garde le premier
    vues, uniques = set(), []
    for e in exemples:
        if norm(e["question"]) in vues:
            ecartes["question en double"] += 1
            continue
        vues.add(norm(e["question"]))
        uniques.append(e)
    return uniques, tous, partie_de, ecartes


# ---------- Classement actuel (validation et test) ----------
def candidats_actuels(exemples, tous):
    """Les 20 premiers candidats de la recherche actuelle de l'agent : traduction anglaise par le modèle
    (rag.agent.requete_anglaise), puis recherche hybride avec la question et sa traduction ; seuls les documents
    fictifs sont gardés (les manuels réels ne doivent pas entrer dans le jeu)."""
    from rag.agent import requete_anglaise
    from rag.recherche import rechercher
    cache_fichier = RACINE / ".cache" / "traductions_reranker.json"
    cache = json.loads(cache_fichier.read_text(encoding="utf-8")) if cache_fichier.exists() else {}
    sortie = []
    for n, e in enumerate(exemples, start=1):
        if e["question"] not in cache:
            cache[e["question"]] = requete_anglaise(e["question"])
            cache_fichier.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
        resultats = rechercher(cache[e["question"]], k=80, autres=(e["question"],), profil="responsable",
                                reclasser=False)
        ids = [r["element_id"] for r in resultats if r.get("element_id") in tous][:N_CANDIDATS]
        pertinents_ = set(e["pertinents"])
        sortie.append({"id": e["id"], "question": e["question"], "requete_anglaise": cache[e["question"]],
                       "candidats": [{"rang": i, "element_id": x, "document_id": tous[x]["document_id"],
                                      "pertinent": x in pertinents_} for i, x in enumerate(ids, start=1)],
                       "nombre_pertinents": len(pertinents_)})
        if n % 25 == 0:
            print(f"  candidats : {n}/{len(exemples)}", flush=True)
    return sortie


def ndcg_a_5(c):
    dcg = sum(1 / math.log2(x["rang"] + 1) for x in c["candidats"][:5] if x["pertinent"])
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(5, c["nombre_pertinents"]) + 1))
    return dcg / ideal if ideal else 0.0


def rr_a_10(c):
    return next((1 / x["rang"] for x in c["candidats"][:10] if x["pertinent"]), 0.0)


def mesures(candidats):
    n = len(candidats)
    return {"questions": n, "ndcg@5": round(sum(map(ndcg_a_5, candidats)) / n, 3),
            "mrr@10": round(sum(map(rr_a_10, candidats)) / n, 3),
            "bon_passage_absent_des_20": sum(not any(x["pertinent"] for x in c["candidats"]) for c in candidats)}


# ---------- Contrôles automatiques ----------
def controles(exemples, tous, partie_de, candidats=None):
    """Liste des problèmes (vide si tout va bien) et statistiques."""
    problemes = []
    if not 1000 <= len(exemples) <= 1200:
        problemes.append(f"{len(exemples)} exemples (attendu : 1 000 à 1 200)")
    ids = [e["id"] for e in exemples]
    if len(ids) != len(set(ids)):
        problemes.append("identifiants en double")
    questions = Counter(norm(e["question"]) for e in exemples)
    problemes += [f"question en double : {q}" for q, n in questions.items() if n > 1]
    paires = Counter((norm(e["question"]), e["element_id"], e["element_id_negatif"]) for e in exemples)
    problemes += [f"exemple en double : {p}" for p, n in paires.items() if n > 1]
    for e in exemples:
        for cle in ("element_id", "element_id_negatif"):
            if e[cle] not in tous:
                problemes.append(f"{e['id']} : élément inexistant {e[cle]}")
        if e["element_id"] in tous and tous[e["element_id"]]["texte"] != e["passage_pertinent"]:
            problemes.append(f"{e['id']} : passage pertinent différent de la base")
        neg = tous.get(e["element_id_negatif"])
        fait = {"cle": e["cle"], "valeurs": e["valeurs"]}
        if neg is None or neg["element_id"] in e["pertinents"] or repond(neg, fait):
            problemes.append(f"{e['id']} : négatif faux (il contient la réponse ou il est pertinent)")
        pos = tous.get(e["element_id"])
        if pos is None or not repond(pos, fait) or e["element_id"] not in e["pertinents"]:
            problemes.append(f"{e['id']} : le passage pertinent ne contient pas la réponse")
        for cle in ("element_id", "element_id_negatif"):
            if cle in e and e[cle] in tous and partie_de[tous[e[cle]]["reference"]] != e["partie"]:
                problemes.append(f"{e['id']} : fuite, {cle} d'un document d'une autre partie")
        if not FICTIF.match(tous.get(e["element_id"], {}).get("source", "")) or \
                not FICTIF.match(tous.get(e["element_id_negatif"], {}).get("source", "")):
            problemes.append(f"{e['id']} : passage d'un document non fictif")
        for cle in ("element_id", "element_id_negatif"):
            p = tous.get(e[cle])
            texte = e["passage_pertinent" if cle == "element_id" else "passage_negatif"]
            if p and not texte.startswith(f"Reference: {p['reference']} | "):
                problemes.append(f"{e['id']} : le passage {e[cle]} ne commence pas par sa référence")
        if re.search(r"\bABB\b|Pentair", e["passage_pertinent"] + e["passage_negatif"], flags=re.IGNORECASE):
            problemes.append(f"{e['id']} : texte ABB ou Pentair")
    problemes += [f"passage sans sa référence : {i}" for i, p in tous.items()
                  if not p["texte"].startswith(f"Reference: {p['reference']} | ")]
    # Fuites entre parties : documents, questions, modèles de phrases
    docs = {p: {e["document_id"] for e in exemples if e["partie"] == p} for p in PARTIES}
    for a in PARTIES:
        for b in PARTIES:
            if a < b and docs[a] & docs[b]:
                problemes.append(f"documents communs à {a} et {b} : {sorted(docs[a] & docs[b])}")
    questions_par_partie = {p: {norm(e["question"]) for e in exemples if e["partie"] == p} for p in PARTIES}
    if questions_par_partie["entrainement"] & (questions_par_partie["validation"] | questions_par_partie["test"]):
        problemes.append("une question de l'entraînement est aussi en validation ou en test")
    modeles = {p: {e["modele_phrase"] for e in exemples if e["partie"] == p} for p in PARTIES}
    for a, b in (("entrainement", "test"), ("entrainement", "validation"), ("validation", "test")):
        if modeles[a] & modeles[b]:
            problemes.append(f"modèles de phrases communs à {a} et {b} : {sorted(modeles[a] & modeles[b])}")
    if len({partie_de["MTR205"]}) != 1:
        problemes.append("MTR205 v1 et v2 séparés")
    protegees = questions_protegees()
    for e in exemples:
        if e["partie"] == "entrainement" and any(proche(e["question"], q) for q in protegees):
            problemes.append(f"{e['id']} : question protégée dans l'entraînement")
    # Équilibre
    types = Counter(e["type"] for e in exemples)
    familles = Counter(e["famille"] for e in exemples)
    parties = Counter(e["partie"] for e in exemples)
    if min(types.values()) < 0.08 * len(exemples) or max(types.values()) > 0.25 * len(exemples):
        problemes.append(f"types déséquilibrés : {dict(types)}")
    if min(familles.values()) < 0.4 * len(exemples):
        problemes.append(f"familles déséquilibrées : {dict(familles)}")
    if not (0.62 <= parties["entrainement"] / len(exemples) <= 0.78):
        problemes.append(f"parties hors de 70/15/15 : {dict(parties)}")
    if candidats is not None:
        attendus = {e["id"] for e in exemples if e["partie"] != "entrainement"}
        if {c["id"] for c in candidats} != attendus:
            problemes.append("candidats manquants pour la validation ou le test")
    stats = {"exemples": len(exemples), "parties": dict(parties), "types": dict(types), "familles": dict(familles),
             "types_negatifs": dict(Counter(e["type_negatif"] for e in exemples)),
             "sans_equipement": sum(not e["nomme_equipement"] for e in exemples),
             "references_par_partie": {p: sorted({r for r, q in partie_de.items() if q == p}) for p in PARTIES},
             "types_par_partie": {p: dict(Counter(e["type"] for e in exemples if e["partie"] == p)) for p in PARTIES}}
    return problemes, stats


# ---------- Écriture ----------
def ecrire_jsonl(chemin, lignes):
    chemin.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lignes), encoding="utf-8")


def lire_jsonl(chemin):
    return [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines() if l.strip()]


def a_verifier(exemples, nombre=100):
    """100 exemples tirés au hasard, équilibrés par type puis par partie ; CSV pour Excel (UTF-8 avec BOM, « ; »)."""
    aleas = random.Random(GRAINE + 1)
    par_type = defaultdict(list)
    for e in exemples:
        par_type[e["type"]].append(e)
    choisis, types = [], sorted(par_type)
    quota = {t: nombre // len(types) + (i < nombre % len(types)) for i, t in enumerate(types)}
    for t in types:
        par_partie = defaultdict(list)
        for e in par_type[t]:
            par_partie[e["partie"]].append(e)
        voulu = {"entrainement": round(quota[t] * 0.6), "validation": round(quota[t] * 0.2)}
        voulu["test"] = quota[t] - voulu["entrainement"] - voulu["validation"]
        for p, n in voulu.items():
            choisis += aleas.sample(par_partie[p], min(n, len(par_partie[p])))
    aleas.shuffle(choisis)
    chemin = DOSSIER / "a_verifier.csv"
    deja = {}                                    # colonne « ok » remplie à la main : jamais effacée
    if chemin.exists():
        with chemin.open(encoding="utf-8-sig", newline="") as f:
            deja = {l["id"]: l.get("ok", "") for l in csv.DictReader(f, delimiter=";")}
    colonnes = ["id", "partie", "type", "famille", "document_id", "question", "reponse_attendue", "passage_pertinent",
                "passage_negatif", "type_negatif", "document_id_negatif", "ok"]
    with chemin.open("w", encoding="utf-8-sig", newline="") as fichier:
        ecrivain = csv.writer(fichier, delimiter=";", quoting=csv.QUOTE_ALL)
        ecrivain.writerow(colonnes)
        for e in choisis:
            ecrivain.writerow([e["id"], e["partie"], e["type"], e["famille"], e["document_id"], e["question"],
                               e["reponse"], e["passage_pertinent"], e["passage_negatif"], e["type_negatif"],
                               e["document_id_negatif"], deja.get(e["id"], "")])
    return choisis


def main():
    debut = time.time()
    DOSSIER.mkdir(parents=True, exist_ok=True)
    if "--controles" in sys.argv:
        exemples = [e for p in PARTIES for e in lire_jsonl(DOSSIER / f"{p}.jsonl")]
        tous = passages()
        partie_de = separer(fiches())
        candidats = [c for p in ("validation", "test") for c in lire_jsonl(DOSSIER / f"candidats_{p}.jsonl")]
        problemes, stats = controles(exemples, tous, partie_de, candidats)
        print(json.dumps(stats, ensure_ascii=False, indent=1))
        print("\n".join(problemes) or "Contrôles : aucun problème.")
        sys.exit(1 if problemes else 0)

    exemples, tous, partie_de, ecartes = construire()
    compteurs = Counter()
    for e in sorted(exemples, key=lambda e: (PARTIES.index(e["partie"]), e["type"], e["question"])):
        compteurs[e["partie"]] += 1
        e["id"] = f"{e['partie'][:3]}-{compteurs[e['partie']]:04d}"
    exemples.sort(key=lambda e: e["id"])
    print(f"{len(exemples)} exemples ; écartés : {dict(ecartes)}", flush=True)

    candidats = {}
    for p in ("validation", "test"):
        candidats[p] = candidats_actuels([e for e in exemples if e["partie"] == p], tous)
    problemes, stats = controles(exemples, tous, partie_de, candidats["validation"] + candidats["test"])
    stats["ecartes"] = dict(ecartes)
    stats["classement_actuel"] = {p: mesures(candidats[p]) for p in candidats}

    ordre = ["id", "partie", "question", "passage_pertinent", "passage_negatif", "element_id", "document_id",
             "famille", "type", "type_negatif", "element_id_negatif", "document_id_negatif", "reponse",
             "nomme_equipement", "pertinents", "modele_phrase", "cle", "valeurs"]
    for p in PARTIES:
        ecrire_jsonl(DOSSIER / f"{p}.jsonl", [{k: e[k] for k in ordre} for e in exemples if e["partie"] == p])
    for p in candidats:
        ecrire_jsonl(DOSSIER / f"candidats_{p}.jsonl", candidats[p])
    ecrire_jsonl(DOSSIER / "passages.jsonl", [{k: v for k, v in p.items() if k not in ("norm", "role")}
                                             for p in sorted(tous.values(), key=lambda p: p["element_id"])])
    a_verifier(exemples)
    stats["empreinte"] = hashlib.md5("".join(e["id"] + e["question"] for e in exemples).encode()).hexdigest()[:12]
    stats["duree_s"] = round(time.time() - debut)
    (DOSSIER / "statistiques.json").write_text(json.dumps({**stats, "problemes": problemes}, ensure_ascii=False,
                                                          indent=1), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    print("\n".join(problemes) or "Contrôles : aucun problème.")


if __name__ == "__main__":
    main()
