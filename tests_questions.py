"""Tests de bout en bout de MaintiDoc sur le vrai index et le vrai modèle Ollama.

Lancer :  uv run python tests_questions.py              (10 questions + 2 recherches par image)
          uv run python tests_questions.py --controle   (6 questions de contrôle, une seule fois, à la fin)
          uv run python tests_questions.py --nouvelles  (8 questions de technicien : pannes, figures, ambiguë, hors sujet)
          uv run python tests_questions.py --inedites   (8 questions inédites, lancées une seule fois à la fin)

- 10 questions posées une par une à l'agent (tous les manuels, sans filtre).
- 2 recherches par image avec des figures recadrées ou redimensionnées (pas les PNG de l'index).
Chaque résultat est ajouté au fur et à mesure à docs/resultats_tests.json (ou docs/resultats_controle.json).
L'avertissement du garde-fou (valeur chiffrée absente des extraits) est enregistré avec chaque réponse.

Délais : chaque question tourne dans son propre processus, arrêté après 15 min (verdict « échec »), puis le
test continue ; chaque requête SQL est limitée à 60 s (rag/indexation.py). Après une interruption, relancer
la même commande reprend là où le test s'était arrêté (questions déjà notées conservées) ; --nouveau repart
de zéro.

Les réponses attendues ont été relevées dans les PDF avant d'interroger l'agent. Le verdict est calculé
à partir de ces attentes, sans regarder la réponse au préalable :
- juste   : les mots attendus sont dans la réponse ET la bonne page du bon manuel est citée
            (et la figure attendue est affichée, si la question en demande une) ;
- partiel : une seule de ces conditions, ou les deux mais avec une valeur chiffrée absente des extraits
            (conversion inventée, signalée par le garde-fou) ;
- faux    : aucune ;
- échec   : pas de réponse en 15 min.
Pour la question sans réponse : juste si l'agent dit qu'il ne trouve pas, faux sinon.
"""
import gc
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

from rag import modeles
from rag.agent import AgentMaintiDoc
from rag.config import DOSSIER_IMAGES, RACINE
from rag.recherche import citation, figures_par_photo

FICHIER = RACINE / "docs" / "resultats_tests.json"
FICHIER_CONTROLE = RACINE / "docs" / "resultats_controle.json"
FICHIER_NOUVELLES = RACINE / "docs" / "resultats_nouvelles.json"
FICHIER_INEDITES = RACINE / "docs" / "resultats_inedites.json"
FICHIER_CORPUS = RACINE / "docs" / "resultats_corpus.json"
FICHES = RACINE / "data" / "corpus" / "fiches.json"
DOSSIER_PHOTOS = RACINE / ".cache" / "photos_test"      # dérivées des manuels : non versionnées
DELAI_QUESTION = 15 * 60                                   # secondes

# mots : liste de motifs (expressions régulières) qui doivent TOUS être trouvés dans la réponse
QUESTIONS = [
    {"id": 1, "manuel": "MN403", "question": "Quelle quantité de graisse faut-il pour un moteur de taille 254-286 ?",
     "attendu": "1.0 cu. in. (Table 3-1)", "source": "MN403.pdf", "pages": [13],
     "mots": [r"1[.,]0|\b1\s*(cu|pouce)"]},
    {"id": 2, "manuel": "MN403", "question": "À quelle fréquence faut-il graisser le seal carrier ?",
     "attendu": "Tous les 6 mois", "source": "MN403.pdf", "pages": [14],
     "mots": [r"\b6\s*mois|six mois|6 months"]},
    {"id": 3, "manuel": "MN403", "question": "Quelle est la profondeur maximale d'immersion du moteur ?",
     "attendu": "30 pieds (30 ft)", "source": "MN403.pdf", "pages": [9, 13],
     "mots": [r"\b30\s*(pieds|ft|feet|pi\b)"]},
    {"id": 4, "manuel": "MN408", "question": "À quelle fréquence faut-il inspecter un moteur Baldor ?",
     "attendu": "Toutes les 500 heures de fonctionnement ou tous les 3 mois, au premier des deux termes",
     "source": "MN408.pdf", "pages": [21], "mots": [r"\b500\s*h", r"\b3\s*mois|trois mois|3 months"]},
    {"id": 5, "manuel": "MN408 (tableau)",
     "question": "Quel dégagement faut-il laisser devant l'entrée d'air du capot de ventilateur d'un moteur TEFC "
                 "de carcasse 250-449T ?",
     "attendu": "4 pouces (100 mm) (Table 2-1)", "source": "MN408.pdf", "pages": [9],
     "mots": [r"\b4\s*(\"|”|pouces|in)|100\s*mm"]},
    {"id": 6, "manuel": "MN414 (tableau)",
     "question": "Quelle quantité d'huile faut-il pour un moteur submersible de carcasse 210TY ?",
     "attendu": "2,0 quarts minimum, 2,5 quarts maximum (Table 2-1, huile Shell Rotella 10 SAE 10W)",
     "source": "MN414_0224.pdf", "pages": [11], "mots": [r"2[.,]0", r"2[.,]5"]},
    {"id": 7, "manuel": "f00637 (tableau de dépannage)",
     "question": "La pompe centrifuge tourne mais ne débite pas d'eau parce qu'elle n'est pas amorcée : "
                 "que faut-il faire ?",
     "attendu": "Réamorcer la pompe et vérifier l'absence de fuites d'air dans l'aspiration (Reprime. Inspect "
                "suction system for air leaks)",
     "source": "f00637-frame-mounted-centrfugal-pump-iom.pdf", "pages": [30, 31],
     "mots": [r"r[ée]?-?amorc|reprime|amorcer", r"fuite|leak"]},
    {"id": 8, "manuel": "f00637 (figure)", "question": "Montre-moi le schéma de la fondation de la pompe.",
     "attendu": "Figure 2 : Foundation, affichée", "source": "f00637-frame-mounted-centrfugal-pump-iom.pdf",
     "pages": [6], "mots": [r"fondation|foundation"],
     "figure": "f00637-frame-mounted-centrfugal-pump-iom_p6_fig1.png"},
    {"id": 9, "manuel": "Attention", "question": "Combien de couches comporte l'encodeur du Transformer ?",
     "attendu": "6 couches identiques (N = 6)", "source": "attention_is_all_you_need.pdf", "pages": [3],
     "mots": [r"\b6\b|six"]},
    {"id": 10, "manuel": "aucun (hors sujet)",
     "question": "Quelle est la pression de gonflage recommandée pour les pneus d'un chariot élévateur ?",
     "attendu": "« Je ne trouve pas cette information dans les manuels »", "source": None, "pages": [],
     "mots": [], "sans_reponse": True},
]

# Questions de contrôle : écrites et relevées dans les PDF AVANT les corrections de fiabilité, jamais
# utilisées pour régler le système, lancées une seule fois à la fin (python tests_questions.py --controle).
# « autres » : autres manuels qui donnent la même information (la citation de l'un d'eux est acceptée).
QUESTIONS_CONTROLE = [
    {"id": "C1", "manuel": "MN403",
     "question": "Quel lubrifiant utiliser pour les roulements si la plaque signalétique n'en indique aucun ?",
     "attendu": "Chevron Black Pearl EP N-2 (pour une ambiance de -25 °C à +65 °C)", "source": "MN403.pdf",
     "pages": [13], "mots": [r"black\s*pearl"]},
    {"id": "C2", "manuel": "MN408", "question": "Avec quelle graisse les moteurs Baldor sont-ils graissés en usine ?",
     "attendu": "Polyrex EM (Exxon Mobil), ou celle indiquée sur la plaque", "source": "MN408.pdf",
     "pages": [21], "mots": [r"polyrex"]},
    {"id": "C3", "manuel": "MN408 / MN403",
     "question": "Entre quelles températures faut-il stocker un moteur électrique avant sa mise en service ?",
     "attendu": "De 10 °C (50 °F) à 49 °C (120 °F)", "source": "MN408.pdf", "pages": [5],
     "autres": [("MN403.pdf", [7])], "mots": [r"\b10\s*°?\s*[ºo°]?\s*c", r"\b49\s*°?\s*[ºo°]?\s*c"]},
    {"id": "C4", "manuel": "MN414",
     "question": "Quelle profondeur d'immersion maximale ne faut-il pas dépasser pour le moteur de pompe "
                 "submersible à garniture tandem ?",
     "attendu": "160 ft (49 m), et 100 PSI (690 kPa) à la garniture extérieure", "source": "MN414_0224.pdf",
     "pages": [8], "mots": [r"\b160\b|\b49\s*m"]},
    {"id": "C5", "manuel": "f00637",
     "question": "À partir de quel jeu entre le moyeu de la roue et la bague d'usure de la volute faut-il "
                 "remplacer la bague d'usure ?",
     "attendu": "Plus de 0,020 pouce (0.020\") de chaque côté", "source": "f00637-frame-mounted-centrfugal-pump-iom.pdf",
     "pages": [22], "mots": [r"0?\s*[.,]\s*020"]},
    {"id": "C6", "manuel": "Attention", "question": "Combien de têtes d'attention en parallèle utilise le Transformer ?",
     "attendu": "h = 8 têtes", "source": "attention_is_all_you_need.pdf", "pages": [5], "mots": [r"\b8\b|huit"]},
]

# Nouvelles questions de technicien : écrites, avec réponse et page lues dans les PDF, AVANT les changements
# de l'étape « technicien » (modèle, type de demande, dépannage, figures). Lancées à la fin avec les 16 autres.
# type : panne, figure, ambigu, hors_sujet. Pour une panne, « mots » = causes ou solutions attendues.
# Pour une figure : la figure attendue doit être la figure principale (la première affichée).
# Pour une question ambiguë : juste si l'application demande l'équipement, ou si elle sépare les réponses par
# manuel avec au moins deux bonnes valeurs (« par_manuel »).
QUESTIONS_NOUVELLES = [
    {"id": "N1", "type": "panne", "manuel": "MN408 / MN403 (dépannage)",
     "question": "Le moteur chauffe trop, que faire ?",
     "attendu": "Motor Over Heating : surcharge (comparer l'intensité mesurée à la plaque, réduire la charge), "
                "ventilation (vérifier le ventilateur, nettoyer le moteur), tension déséquilibrée ou monophasage "
                "(vérifier chaque phase)…", "source": "MN408.pdf", "pages": [25], "autres": [("MN403.pdf", [14])],
     "mots": [r"surcharg|overload|charge", r"ventil"]},
    {"id": "N2", "type": "panne", "manuel": "f00637 (dépannage)",
     "question": "Ma pompe tourne mais ne donne pas d'eau, que dois-je vérifier ?",
     "attendu": "Pump runs, but no water delivered : débit obstrué (retirer l'obstruction), pompe non amorcée "
                "(réamorcer, chercher les fuites d'air à l'aspiration), pression demandée trop haute (vanne de "
                "refoulement fermée), obstruction à l'aspiration", "source": "f00637-frame-mounted-centrfugal-pump-iom.pdf",
     "pages": [30, 31], "mots": [r"amorc|reprime|prime", r"obstru"]},
    {"id": "N3", "type": "panne", "manuel": "MN408 / MN403 (dépannage)",
     "question": "Le moteur ne démarre pas, que dois-je vérifier ?",
     "attendu": "Motor will not start : problème de ligne (monophasage au démarreur) ; vérifier la source "
                "d'alimentation, les protections de surcharge, les fusibles, les commandes",
     "source": "MN408.pdf", "pages": [25], "autres": [("MN403.pdf", [14])],
     "mots": [r"aliment|power|source|ligne|line", r"fusible|fuse"]},
    {"id": "N4", "type": "panne", "manuel": "MN408 / MN403 (dépannage)",
     "question": "Les roulements du moteur chauffent, quelles sont les causes possibles ?",
     "attendu": "Bearing Over Heating : désalignement (aligner), tension de courroie excessive, poussée axiale, "
                "trop ou pas assez de graisse (cavité remplie aux 3/4 environ), roulement sale",
     "source": "MN408.pdf", "pages": [25], "autres": [("MN403.pdf", [14])],
     "mots": [r"align", r"courroie|belt", r"graiss|grease"]},
    {"id": "N5", "type": "figure", "manuel": "MN403 (figure)",
     "question": "Montre-moi la vue en coupe du moteur immergeable.",
     "attendu": "Figure 3-1 Cross Section Diagram [MN403, p. 15], affichée en grand", "source": "MN403.pdf",
     "pages": [15], "mots": [r"3-1|coupe|cross"], "figure": "MN403_p15_img1.png"},
    {"id": "N6", "type": "figure", "manuel": "MN414 (figure)",
     "question": "Montre-moi le schéma du circuit de détection d'humidité du moteur submersible.",
     "attendu": "Figure 2-3 Moisture Sensing Circuit [MN414_0224, p. 10], affichée en grand",
     "source": "MN414_0224.pdf", "pages": [10], "mots": [r"2-3|moisture|humidit"],
     "figure": "MN414_0224_p10_fig1.png"},
    {"id": "N7", "type": "ambigu", "manuel": "MN403 / MN408 / f00637",
     "question": "Quelle graisse faut-il utiliser pour les roulements ?",
     "attendu": "Dépend de l'équipement : demander « moteur ou pompe, quel modèle ? », ou séparer par manuel : "
                "Chevron Black Pearl EP N-2 [MN403, p. 13], Polyrex EM [MN408, p. 21], graisse au lithium "
                "NLGI No. 2 [f00637, p. 20]", "source": "MN403.pdf", "pages": [13],
     "autres": [("MN408.pdf", [21]), ("f00637-frame-mounted-centrfugal-pump-iom.pdf", [20])],
     "mots": [], "demande_equipement": r"moteur ou (une )?pompe|quel (mod[eè]le|équipement)|précise",
     "par_manuel": [r"black\s*pearl", r"polyrex", r"nlgi|lithium"]},
    {"id": "N8", "type": "hors_sujet", "manuel": "aucun (hors sujet)",
     "question": "Comment remplacer la cartouche d'encre d'une imprimante laser ?",
     "attendu": "« Je ne trouve pas cette information dans les manuels »", "source": None, "pages": [],
     "mots": [], "sans_reponse": True},
]

# 8 questions inédites, écrites avant la dernière série de corrections (réponse et page lues dans les PDF et
# dans les images des tableaux de dépannage), lancées une seule fois après les 24 autres.
QUESTIONS_INEDITES = [
    {"id": "I1", "type": "panne", "manuel": "f00637 (dépannage, pompe électrique)",
     "question": "Ma pompe électrique s'arrête toute seule, que dois-je vérifier ?",
     "attendu": "Pump stops (p. 30, causes électriques I-A à I-H) : pas de tension (contacteur, disjoncteur ou "
                "fusibles), pas de tension sur une phase, tension basse au moteur, fils mal groupés, défaut de "
                "commande, relais thermique ouvert, défaut d'installation (mégohmmètre), enroulements ouverts",
     "source": "f00637-frame-mounted-centrfugal-pump-iom.pdf", "pages": [30],
     "mots": [r"tension|voltage", r"disjonct|breaker|fusible|fuse|thermi|overload"]},
    {"id": "I2", "type": "panne", "manuel": "MN408 / MN403 (dépannage)",
     "question": "Le moteur bourdonne fortement, quelle est la cause ?",
     "attendu": "Excessive humming : tension trop élevée (vérifier les connexions de la ligne d'alimentation), "
                "entrefer excentré (faire réviser le moteur par un centre de service Baldor)",
     "source": "MN408.pdf", "pages": [25], "autres": [("MN403.pdf", [14])],
     "mots": [r"tension|voltage", r"entrefer|air\s*gap|excentr|eccentric"]},
    {"id": "I3", "type": "valeur", "manuel": "f00637",
     "question": "Jusqu'à quelle température la surface du support de la pompe peut-elle chauffer en "
                 "fonctionnement normal ?",
     "attendu": "Jusqu'à 150 °F (as high as 150°F), ce qui est normal", "source":
         "f00637-frame-mounted-centrfugal-pump-iom.pdf", "pages": [20], "mots": [r"150"]},
    {"id": "I4", "type": "valeur", "manuel": "MN408",
     "question": "Au-delà de quelle altitude un moteur Baldor pour zone dangereuse peut-il dépasser sa "
                 "température de surface maximale ?",
     "attendu": "Au-dessus de 3300 pieds / 1000 mètres", "source": "MN408.pdf", "pages": [18],
     "mots": [r"3\s?300|1\s?000"]},
    {"id": "I5", "type": "figure", "manuel": "MN403 (figure)",
     "question": "Montre-moi le schéma de raccordement du moteur immergeable.",
     "attendu": "Figure 2-2 AC Motor Connection Diagram [MN403, p. 10], affichée en grand", "source": "MN403.pdf",
     "pages": [10], "mots": [r"2-2|connection|raccord"], "figure": "MN403_p10_fig1.png"},
    {"id": "I6", "type": "figure", "manuel": "MN408 (figure)",
     "question": "Montre-moi les courbes typiques de couple en fonction de la vitesse du moteur Baldor.",
     "attendu": "Figure 1-2 Typical Speed vs Torque Curves [MN408, p. 8], affichée en grand",
     "source": "MN408.pdf", "pages": [8], "mots": [r"1-2|torque|couple"], "figure": "MN408_p8_fig1.png"},
    {"id": "I7", "type": "ambigu", "manuel": "MN403 / MN408 / f00637",
     "question": "Comment préparer l'appareil pour un stockage de longue durée ?",
     "attendu": "Dépend de l'équipement : demander « moteur ou pompe, quel modèle ? », ou séparer par manuel : "
                "moteurs Baldor, stockage d'au moins six mois, caisse en bois [MN403, p. 6] [MN408, p. 5] ; pompe, "
                "lubrifier les roulements, garder l'unité propre et sèche [f00637, p. 25]",
     "source": "MN408.pdf", "pages": [5],
     "autres": [("MN403.pdf", [6]), ("f00637-frame-mounted-centrfugal-pump-iom.pdf", [25])],
     "mots": [], "demande_equipement": r"moteur ou (une )?pompe|quel (mod[eè]le|équipement)|précise",
     "par_manuel": [r"caisse|crate|six mois|6 mois", r"lubrifi|lubricate|propre|sec|dry"]},
    {"id": "I8", "type": "hors_sujet", "manuel": "aucun (hors sujet)",
     "question": "Comment purger un radiateur de chauffage central ?",
     "attendu": "« Je ne trouve pas cette information dans les manuels »", "source": None, "pages": [],
     "mots": [], "sans_reponse": True},
]

def questions_corpus():
    """10 questions sur le corpus fictif. Réponse attendue lue dans data/corpus/fiches.json (aucune valeur écrite
    ici) ; « preuve » : texte du PDF qui contient la réponse ; la page est celle du PDF où la preuve apparaît."""
    import pymupdf
    fiches = {(f["reference"], f["version"]): f for f in json.loads(FICHES.read_text(encoding="utf-8"))["documents"]}
    v = lambda ref, cle, version=1: fiches[(ref, version)]["valeurs"][cle]
    voyant = lambda ref: next(x["signification"] for x in fiches[(ref, 1)]["voyants"] if x["voyant"] == "Orange")
    alarme = lambda ref, n: fiches[(ref, 1)]["alarmes"][n]
    nombre = lambda x: re.escape(str(x))
    questions = [
        ("K1", "valeur", "MTR207", "Quel est l'intervalle de regraissage du moteur MTR207 ?",
         f"{v('MTR207', 'regrease_interval_h')} heures de fonctionnement", rf"Every {v('MTR207', 'regrease_interval_h')} operating hours",
         [nombre(v('MTR207', 'regrease_interval_h'))]),
        ("K2", "valeur", "MTR211", "Quelle quantité de graisse faut-il mettre dans chaque roulement du moteur MTR211 ?",
         f"{v('MTR211', 'grease_per_bearing_g')} g par roulement", rf"Inject {v('MTR211', 'grease_per_bearing_g')} g",
         [rf"{nombre(v('MTR211', 'grease_per_bearing_g'))}\s*g"]),
        ("K3", "valeur", "MTR203", "Que signifie le voyant orange allumé sur le moteur MTR203 ?",
         voyant("MTR203"), re.escape(voyant("MTR203")), [r"phase|d[ée]s[ée]quilibre|imbalance"]),
        ("K4", "valeur", "PMP304", "Que signifie le voyant orange sur la pompe PMP304 ?",
         voyant("PMP304"), re.escape(voyant("PMP304")), [r"refoulement|discharge|pression|pressure"]),
        ("K5", "valeur", "PMP310", f"Que veut dire le code d'alarme {alarme('PMP310', 1)['code']} sur la pompe PMP310 ?",
         f"{alarme('PMP310', 1)['description']} : {alarme('PMP310', 1)['action']}",
         re.escape(alarme('PMP310', 1)['description']), [r"pression|pressure"]),
        ("K6", "valeur", "PMP312", "Quelle est la pression maximale de service de la pompe PMP312 ?",
         f"{v('PMP312', 'max_operating_pressure_bar')} bar", rf"Maximum operating pressure\|{v('PMP312', 'max_operating_pressure_bar')} bar",
         [rf"{nombre(v('PMP312', 'max_operating_pressure_bar'))}\s*bar"]),
        ("K7", "valeur", "PMP306", "Quel est le jeu maximal des bagues d'usure de la pompe PMP306 ?",
         f"{v('PMP306', 'wear_ring_max_clearance_mm')} mm", rf"Maximum wear ring clearance\|{v('PMP306', 'wear_ring_max_clearance_mm')} mm",
         [rf"{nombre(v('PMP306', 'wear_ring_max_clearance_mm'))}\s*mm"]),
        ("K8", "panne", "PMP302", "La pompe PMP302 ne débite pas de liquide, que dois-je vérifier ?",
         "No liquid delivered : pompe non amorcée, vanne d'aspiration fermée, mauvais sens de rotation",
         r"No liquid delivered", [r"amor|prim", r"aspiration|suction"]),
        ("K9", "valeur", "MTR210", "Quelle est la température ambiante maximale du moteur MTR210 ?",
         f"{v('MTR210', 'max_ambient_c')} °C", rf"Maximum ambient temperature\|{v('MTR210', 'max_ambient_c')} °C",
         [rf"{nombre(v('MTR210', 'max_ambient_c'))}\s*°?\s*C"]),
        ("K10", "valeur", "MTR205", "Quel est l'intervalle de regraissage du moteur MTR205 ?",
         f"Version 2 : {v('MTR205', 'regrease_interval_h', 2)} h (la version 1 indique "
         f"{v('MTR205', 'regrease_interval_h', 1)} h ; la version 2 la remplace)",
         rf"Every {v('MTR205', 'regrease_interval_h', 2)} operating hours", [nombre(v('MTR205', 'regrease_interval_h', 2))]),
    ]
    resultat = []
    for identifiant, type_, ref, question, attendu, preuve, mots in questions:
        version = 2 if ref == "MTR205" else 1
        source = f"{ref}_v{version}.pdf"
        document = pymupdf.open(RACINE / "data" / "pdf" / source)
        texte = lambda page: re.sub(r"\s+", " ", page.get_text())
        pages = [n for n, page in enumerate(document, start=1)
                 if re.search(preuve.replace("\\|", " "), texte(page))]
        resultat.append({"id": identifiant, "type": type_, "manuel": ref, "question": question, "attendu": attendu,
                         "source": source, "pages": pages, "mots": mots, "preuve": preuve})
    return resultat


QUESTIONS_CORPUS = questions_corpus() if FICHES.exists() else []

# Photos : figure de l'index, transformée pour ne pas être identique au PNG indexé
PHOTOS = [
    {"id": "image 1", "original": "MN408_p12_fig1.png", "transformation": "recadrage au centre (70 %)"},
    {"id": "image 2", "original": "f00637-frame-mounted-centrfugal-pump-iom_p16_fig1.png",
     "transformation": "réduction à 50 % puis JPEG qualité 60"},
]


def sauver(resultats, fichier=FICHIER):
    fichier.parent.mkdir(exist_ok=True)
    temporaire = fichier.with_suffix(".json.tmp")
    temporaire.write_text(json.dumps(resultats, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporaire, fichier)


PHRASE_VIDE = "ne trouve pas cette information"
PROFIL = "responsable"          # les séries de test portent sur tous les documents


def verdict(q, reponse, sources, figures, douteuses=()):
    texte = reponse.lower()
    seulement_vide = PHRASE_VIDE in texte and len(texte.strip()) < 80     # la phrase est la réponse entière
    if q.get("sans_reponse"):
        return "juste" if seulement_vide else "partiel" if PHRASE_VIDE in texte else "faux"
    attendus = [(q["source"], q["pages"])] + q.get("autres", [])       # autres manuels donnant la même info
    cite_ok = any(f"p. {p}" in reponse for _, pages in attendus for p in pages)   # page citée dans le texte
    page_ok = any((s.get("source"), s.get("page")) in {(src, p) for src, pages in attendus for p in pages}
                  for s in sources)
    if q.get("demande_equipement"):                   # question ambiguë : demander l'équipement ou séparer
        par_manuel = sum(bool(re.search(m, texte, flags=re.IGNORECASE)) for m in q["par_manuel"])
        ok = re.search(q["demande_equipement"], texte, flags=re.IGNORECASE) or (par_manuel >= 2 and cite_ok)
        return "juste" if ok and not douteuses else "partiel" if ok or par_manuel else "faux"
    mots_ok = all(re.search(m, texte, flags=re.IGNORECASE) for m in q["mots"])
    # figure attendue : la figure principale (la première affichée)
    figure_ok = "figure" not in q or bool(figures) and Path(figures[0]["chemin_image"]).name == q["figure"]
    conditions = [mots_ok, page_ok and cite_ok and figure_ok]
    if sum(conditions) == 2 and (douteuses or PHRASE_VIDE in texte):
        return "partiel"                              # valeur inventée, ou réponse qui se contredit
    return {2: "juste", 1: "partiel", 0: "faux"}[sum(conditions)]


def page_attendue(q):
    return [f"[{Path(src).stem}, p. {p}]" for src, pages in [(q["source"], q["pages"])] + q.get("autres", [])
            for p in pages] if q["source"] else []


def une_question(q):
    """Pose une question à l'agent (dans le processus enfant) et renvoie la ligne de résultat."""
    debut = time.time()
    try:
        r = AgentMaintiDoc().demander(q["question"], thread_id=f"test-{q['id']}", profil=q.get("profil", PROFIL))
        reponse, sources, figures, outils = r["reponse"], r["sources"], r["figures"], r["outils"]
        douteuses, erreur = r.get("valeurs_non_verifiees", []), None
    except Exception as e:                           # noter l'erreur et passer à la question suivante
        reponse, sources, figures, outils, douteuses, r, erreur = "", [], [], [], [], {}, repr(e)
    ligne = {
        "id": q["id"], "manuel": q["manuel"], "question": q["question"], "attendu": q["attendu"],
        "page_attendue": page_attendue(q),
        "obtenu": reponse, "sources": [citation(s) + f" ({s.get('type')})" for s in sources],
        "figures": [Path(f["chemin_image"]).name for f in figures], "outils": outils,
        "duree_s": round(time.time() - debut, 1),
        "verdict": "faux" if erreur else verdict(q, reponse, sources, figures, douteuses),
        "type": r.get("type"), "extrait_direct": r.get("extrait_direct", False),
        "choix": r.get("choix"), "duree_choix_s": r.get("duree_choix"), "figures_incertaines": r.get("figures_incertaines"),
        "pertinence": r.get("pertinence"),
        "duree_recherche_s": r.get("duree_recherche"), "duree_redaction_s": r.get("duree_redaction"),
        "valeurs_non_verifiees": douteuses,
    }
    if r.get("reponse_initiale"):
        ligne["reponse_initiale"] = r["reponse_initiale"]
    if erreur:
        ligne["erreur"] = erreur
    return ligne


def tester_questions(resultats, questions=QUESTIONS, fichier=FICHIER):
    """Chaque question dans un processus enfant, tué après DELAI_QUESTION secondes."""
    faites = {l["id"] for l in resultats["questions"]}
    for q in questions:
        if q["id"] in faites:
            print(f"[{q['id']}] déjà notée : {next(l['verdict'] for l in resultats['questions'] if l['id'] == q['id'])}")
            continue
        print(f"\n[{q['id']}/{len(questions)}] {q['question']}", flush=True)
        sortie = RACINE / ".cache" / f"question_{q['id']}.json"
        sortie.unlink(missing_ok=True)
        debut = time.time()
        try:
            subprocess.run([sys.executable, "-u", __file__, "--une", str(q["id"]), str(sortie)],
                           timeout=DELAI_QUESTION, check=False)
            ligne = json.loads(sortie.read_text(encoding="utf-8"))
        except subprocess.TimeoutExpired:
            ligne = {"id": q["id"], "manuel": q["manuel"], "question": q["question"], "attendu": q["attendu"],
                     "page_attendue": page_attendue(q), "obtenu": "", "sources": [], "figures": [], "outils": [],
                     "duree_s": round(time.time() - debut, 1), "verdict": "échec",
                     "erreur": f"pas de réponse en {DELAI_QUESTION // 60} min"}
        except (OSError, ValueError) as e:            # processus enfant tombé sans écrire de résultat
            ligne = {"id": q["id"], "manuel": q["manuel"], "question": q["question"], "attendu": q["attendu"],
                     "page_attendue": page_attendue(q), "obtenu": "", "sources": [], "figures": [], "outils": [],
                     "duree_s": round(time.time() - debut, 1), "verdict": "échec", "erreur": repr(e)}
        resultats["questions"].append(ligne)
        sauver(resultats, fichier)
        print(f"  -> {ligne['verdict']} en {ligne['duree_s']} s\n  {ligne['obtenu'][:300]}", flush=True)


def tester_photos(resultats):
    DOSSIER_PHOTOS.mkdir(parents=True, exist_ok=True)
    for p in PHOTOS:
        image = Image.open(DOSSIER_IMAGES / p["original"]).convert("RGB")
        if p["id"] == "image 1":
            l, h = image.size
            image = image.crop((int(l * .15), int(h * .15), int(l * .85), int(h * .85)))
            chemin = DOSSIER_PHOTOS / "photo_recadree.png"
            image.save(chemin)
        else:
            image = image.resize((image.width // 2, image.height // 2))
            chemin = DOSSIER_PHOTOS / "photo_reduite.jpg"
            image.save(chemin, quality=60)
        debut = time.time()
        proches = figures_par_photo(chemin, k=3, profil=PROFIL)
        duree = round(time.time() - debut, 1)
        noms = [Path(f["chemin_image"]).name for f in proches]
        rang = noms.index(p["original"]) + 1 if p["original"] in noms else None
        ligne = {"id": p["id"], "original": p["original"], "transformation": p["transformation"],
                 "taille_photo": list(image.size),
                 "resultats": [{"figure": n, "citation": citation(f), "score": f["score"]}
                               for n, f in zip(noms, proches)],
                 "rang_original": rang, "duree_s": duree,
                 "verdict": "juste" if rang == 1 else "partiel" if rang else "faux"}
        resultats["recherche_image"].append(ligne)
        print(f"\n[{p['id']}] {p['transformation']} -> {ligne['verdict']} (rang {rang}) {noms}", flush=True)


def bilan(questions):
    print("\nBilan :", {v: sum(l["verdict"] == v for l in questions) for v in ("juste", "partiel", "faux", "échec")},
          f"| durée totale {round(sum(l['duree_s'] for l in questions))} s")
    choix = {}
    for l in questions:                              # qui a répondu : l'agent, le secours ou le code
        cle = (l.get("choix") or "?").split(" incohérent")[0].split(" sans résultat")[0]
        choix[cle] = choix.get(cle, 0) + 1
    print("Choix :", choix)


def charger(fichier):
    """Reprise après une interruption : on garde un passage non terminé, sinon on en commence un nouveau."""
    if "--nouveau" not in sys.argv and fichier.exists():
        resultats = json.loads(fichier.read_text(encoding="utf-8"))
        if not resultats.get("termine"):
            print(f"Reprise du passage du {resultats['date']} ({len(resultats['questions'])} questions notées)")
            return resultats
    return {"date": time.strftime("%Y-%m-%d %H:%M"), "termine": False, "questions": []}


if __name__ == "__main__":
    if "--une" in sys.argv:                        # processus enfant : une seule question
        i = sys.argv.index("--une")
        identifiant, sortie = sys.argv[i + 1], Path(sys.argv[i + 2])
        q = next(q for q in QUESTIONS + QUESTIONS_CONTROLE + QUESTIONS_NOUVELLES + QUESTIONS_INEDITES + QUESTIONS_CORPUS if str(q["id"]) == identifiant)
        sortie.write_text(json.dumps(une_question(q), ensure_ascii=False), encoding="utf-8")
        sys.exit()

    series = {"--controle": (QUESTIONS_CONTROLE, FICHIER_CONTROLE), "--nouvelles": (QUESTIONS_NOUVELLES, FICHIER_NOUVELLES),
              "--inedites": (QUESTIONS_INEDITES, FICHIER_INEDITES), "--corpus": (QUESTIONS_CORPUS, FICHIER_CORPUS)}
    serie = next((v for k, v in series.items() if k in sys.argv), None)
    if serie and "--ids" in sys.argv:              # seulement certaines questions : --ids K3,K6,K10
        ids = sys.argv[sys.argv.index("--ids") + 1].split(",")
        serie = ([q for q in serie[0] if str(q["id"]) in ids], serie[1])
    fichier = serie[1] if serie else FICHIER
    resultats = charger(fichier)
    if serie:
        tester_questions(resultats, serie[0], fichier)
    else:
        if len(resultats.get("recherche_image", [])) < len(PHOTOS):
            modeles.decharger_ollama()             # 8 Go de RAM : décharger Ollama avant de charger CLIP
            resultats["recherche_image"] = []
            tester_photos(resultats)
            sauver(resultats, fichier)
            modeles.clip.cache_clear()             # libérer CLIP : les questions tournent dans des processus enfants
            gc.collect()
        tester_questions(resultats)
    resultats["termine"] = True
    sauver(resultats, fichier)
    bilan(resultats["questions"])
