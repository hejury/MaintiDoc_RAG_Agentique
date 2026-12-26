"""Ajoute à rag/traductions_relues.json les traductions des voyants et des alarmes des documents fictifs, et écrit
docs/traductions_a_verifier.md pour la relecture.

Lancer :  uv run python scripts/traductions_voyants.py

Les traductions sont écrites à la main ci-dessous (pas par un modèle). Une action qui ne diffère que par un nombre
(« … below 100 °C », « … below 110 °C ») suit le même modèle de phrase : le nombre et son unité sont recopiés tels
quels. Un texte sans traduction ici est affiché seulement dans sa version originale.
"""
import json
import re
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
FICHES = RACINE / "data" / "corpus" / "fiches.json"
RELUES = RACINE / "rag" / "traductions_relues.json"
LISTE = RACINE / "docs" / "traductions_a_verifier.md"

SIGNIFICATIONS = {
    "Motor running normally": "Moteur en marche normale",
    "Pump running normally": "Pompe en marche normale",
    "Maintenance due: regreasing interval reached": "Entretien à faire : intervalle de regraissage atteint",
    "Communication with the drive lost": "Communication perdue avec le variateur",
    "Phase imbalance above 5 % detected": "Déséquilibre de phases supérieur à 5 % détecté",
    "Running in reduced-speed eco mode (normal)": "Marche en mode éco à vitesse réduite (normal)",
    "Winding temperature above warning limit (not yet a trip)":
        "Température du bobinage au-dessus du seuil d'alerte (pas encore de déclenchement)",
    "Fault: motor stopped, see alarm code on the display": "Défaut : moteur arrêté, voir le code d'alarme sur l'afficheur",
    "Fault: pump stopped, see alarm code on the display": "Défaut : pompe arrêtée, voir le code d'alarme sur l'afficheur",
    "Discharge pressure above the set limit": "Pression de refoulement au-dessus de la limite réglée",
    "Dry-run warning: suction pressure too low": "Alerte de marche à sec : pression d'aspiration trop basse",
    "Mechanical seal leak detected by the leak sensor": "Fuite de la garniture mécanique détectée par le capteur de fuite",
    "Service interval reached: inspect seal and bearings":
        "Intervalle d'entretien atteint : inspecter la garniture et les roulements",
    "Suction strainer clogged: differential pressure high":
        "Crépine d'aspiration colmatée : pression différentielle élevée",
}
DESCRIPTIONS = {
    "Winding temperature high (PTC sensor)": "Température du bobinage élevée (sonde CTP)",
    "Bearing temperature high": "Température des roulements élevée",
    "Insulation resistance below limit": "Résistance d'isolement sous la limite",
    "Vibration above limit": "Vibrations au-dessus de la limite",
    "Dry running (no liquid at suction)": "Marche à sec (pas de liquide à l'aspiration)",
    "Discharge pressure too high": "Pression de refoulement trop élevée",
    "Seal leak detected": "Fuite de garniture détectée",
    "Motor overload": "Surcharge du moteur",
}
# Actions : modèle de phrase anglais (le nombre en groupe) → modèle français
ACTIONS = [
    (r"Reduce load; check cooling air flow\. The motor may restart after cooling below (\S+) °C\.",
     "Réduire la charge ; vérifier le débit d'air de refroidissement. Le moteur peut redémarrer après "
     "refroidissement sous {} °C."),
    (r"Stop the motor; check grease quantity and bearing condition\.",
     "Arrêter le moteur ; vérifier la quantité de graisse et l'état des roulements."),
    (r"Do not restart\. Measure insulation; minimum (\S+) MOhm at 500 V DC\.",
     "Ne pas redémarrer. Mesurer l'isolement : minimum {} MOhm sous 500 V continu."),
    (r"Check alignment and fixing bolts; limit (\S+) mm/s RMS\.",
     "Vérifier l'alignement et les boulons de fixation ; limite {} mm/s RMS."),
    (r"Stop the pump; check suction valve and tank level, then prime\.",
     "Arrêter la pompe ; vérifier la vanne d'aspiration et le niveau du réservoir, puis amorcer."),
    (r"Check discharge valve; maximum operating pressure (\S+) bar\.",
     "Vérifier la vanne de refoulement ; pression de service maximale {} bar."),
    (r"Stop the pump and replace the mechanical seal\.", "Arrêter la pompe et remplacer la garniture mécanique."),
    (r"Check impeller for clogging and the motor current\.",
     "Vérifier que la roue n'est pas obstruée et contrôler le courant du moteur."),
]


def action(texte):
    for motif, francais in ACTIONS:
        if m := re.fullmatch(motif, texte):
            return francais.format(*m.groups())
    return None


DEBUT, FIN = "<!-- voyants : début (scripts/traductions_voyants.py) -->", "<!-- voyants : fin -->"


def avec_bloc(document, bloc):
    """Le fichier liste aussi le dépannage (rag/depannage.py) : le bloc des voyants est remplacé, ou mis après le
    titre et l'introduction, sans toucher au reste."""
    if DEBUT in document and FIN in document:
        return document[:document.index(DEBUT)] + bloc + document[document.index(FIN) + len(FIN):]
    tete, _, reste = document.partition("\n## ")
    return f"{tete.rstrip()}\n\n{bloc}\n\n## {reste}" if reste else f"{document.rstrip()}\n\n{bloc}\n"


def main():
    fiches = json.loads(FICHES.read_text(encoding="utf-8"))["documents"]
    voyants = sorted({v["signification"] for f in fiches for v in f["voyants"]})
    descriptions = sorted({a["description"] for f in fiches for a in f["alarmes"]})
    actions = sorted({a["action"] for f in fiches for a in f["alarmes"]})
    nouvelles = {}
    for texte in voyants:
        nouvelles[texte] = SIGNIFICATIONS.get(texte)
    for texte in descriptions:
        nouvelles[texte] = DESCRIPTIONS.get(texte)
    for texte in actions:
        nouvelles[texte] = action(texte)
    manquantes = [t for t, fr in nouvelles.items() if fr is None]
    relues = json.loads(RELUES.read_text(encoding="utf-8"))
    relues["_note"] = ("Traductions relues : consignes de sécurité des manuels réels, voyants et alarmes des documents "
                       "fictifs (scripts/traductions_voyants.py, liste : docs/traductions_a_verifier.md). Elles "
                       "remplacent toute traduction automatique. Une valeur null affiche seulement le texte du manuel.")
    relues.update({t: fr for t, fr in nouvelles.items() if fr is not None})
    RELUES.write_text(json.dumps(relues, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    lignes = [DEBUT, "## Voyants et alarmes des documents fictifs (traductions relues à la main)", "",
              "Écrites à la main pour les documents fictifs (`scripts/traductions_voyants.py`), rangées dans",
              "`rag/traductions_relues.json`. L'interface affiche toujours la ligne exacte du manuel, puis cette",
              "traduction ; un texte sans traduction est affiché seulement en anglais. Pour corriger : modifier le",
              "script (ou le fichier JSON), puis relancer le script. Les nombres et unités sont recopiés tels quels.", ""]
    for titre, textes in (("Signification des voyants (tableau 4-1)", voyants),
                          ("Description des alarmes (tableau 4-2)", descriptions),
                          ("Action des alarmes (tableau 4-2)", actions)):
        lignes += [f"### {titre} ({len(textes)})", "", "| Manuel | Traduction | OK ? |", "|---|---|---|"]
        lignes += [f"| {t} | {nouvelles[t] or '*(aucune : original seul)*'} |  |" for t in textes]
        lignes.append("")
    lignes.append(FIN)
    LISTE.write_text(avec_bloc(LISTE.read_text(encoding="utf-8") if LISTE.exists() else "", "\n".join(lignes)),
                     encoding="utf-8")
    print(f"{len(nouvelles)} textes, {len(manquantes)} sans traduction : {manquantes}")


if __name__ == "__main__":
    main()
