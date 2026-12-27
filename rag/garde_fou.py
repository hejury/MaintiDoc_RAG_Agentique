"""Garde-fou : chaque valeur chiffrée de la réponse (nombre + unité) doit exister dans les extraits fournis.

Le petit modèle peut inventer une valeur (« 1,4 gallons ») ou changer d'unité (« gallons » au lieu de
« quarts »). Après la réponse, on relève chaque nombre suivi d'une unité connue, en français ou en
anglais, et on le cherche dans les extraits donnés au modèle :
- texte : le même nombre suivi de la même unité (« 30 pieds » ↔ « 30 ft. ») ;
- tableau : le même nombre dans une cellule et l'unité dans le même tableau (en-tête « Min. Quarts »).
Les valeurs introuvables sont signalées : la réponse n'est pas modifiée, l'interface affiche un
avertissement avec les extraits sources.
"""
import re

# Unité canonique : formes en français et en anglais (minuscules). L'ordre compte : « cu. in. » avant « in ».
UNITES = {
    "cu_in": r"cu\.?\s*in\.?|pouces?\s+cubes?|cubic\s+inch(?:es)?|in3",
    "gal": r"gallons?|gal\.?",
    "quart": r"quarts?|qts?\.?",
    "litre": r"litres?|liters?",
    "ml": r"ml|millilitres?",
    "h": r"heures?|hours?|hrs?\.?|h",
    "min": r"minutes?|min\.?",
    "s": r"secondes?|seconds?|sec\.?",
    "jour": r"jours?|days?",
    "semaine": r"semaines?|weeks?",
    "mois": r"mois|months?",
    "an": r"ans|années?|years?",
    "ft": r"pieds?|ft\.?|feet|foot",
    "in": r"pouces?|po|inch(?:es)?|in\.?|\"|”|''",
    "mm": r"mm|millimètres?|millimeters?",
    "cm": r"cm|centimètres?|centimeters?",
    "m": r"m|mètres?|meters?|metres?",
    "°C": r"°\s*c|º\s*c|o\s*c|degrés?\s+c(?:elsius)?|degrees?\s+c(?:elsius)?",
    "°F": r"°\s*f|º\s*f|o\s*f|degrés?\s+f(?:ahrenheit)?|degrees?\s+f(?:ahrenheit)?",
    "psi": r"psi",
    "kPa": r"kpas?",
    "bar": r"bars?",
    "V": r"volts?|v|vac|vdc",
    "A": r"ampères?|amp(?:ere)?s?",
    "Hz": r"hz|hertz",
    "kW": r"kw",
    "hp": r"hp|ch|cv",
    "tr/min": r"tr/min|rpm|r/min",
    "%": r"%|pour\s*cent|percent",
    "mils": r"mils?",
    "MΩ": r"m[ée]gohms?|meg\s*-?\s*ohms?|mΩ|mohms?",
    "lb": r"lbs?\.?|livres?|pounds?",
    "kg": r"kg|kilogrammes?|kilograms?",
    "g": r"g|grammes?|grams?",
    "lb-ft": r"lb-?ft|ft-?lbs?|pieds?-livres?",
    "N.m": r"n\.?m",
}
_UNITE = "|".join(f"(?P<u{i}>{motif})" for i, motif in enumerate(UNITES.values()))
_NOMBRE = r"\d+(?:[.,]\d+)?|[.,]\d+"
# nombre, éventuellement intervalle (« 2,0 à 2,5 »), puis unité suivie d'une fin de mot
VALEUR = re.compile(rf"(?<![\w.,])(?P<n1>{_NOMBRE})(?:\s*(?:à|-|–|to|et|and)\s*(?P<n2>{_NOMBRE}))?"
                    rf"\s*(?:{_UNITE})(?![\w])", re.IGNORECASE)
CITATION = re.compile(r"\[[^\]]*p\.\s*\d+[^\]]*\]|\b(?:table|tableau|figure|fig\.|section|page|p\.)\s*[\d-]+",
                      re.IGNORECASE)


EN_LETTRES = {mot: str(i) for i, mot in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split()) if i}
EN_LETTRES |= {"deux": "2", "trois": "3", "quatre": "4", "cinq": "5", "six": "6", "huit": "8", "dix": "10",
               "douze": "12"}


def _recoller(texte):
    """Espaces parasites de l'extraction PDF dans les nombres : « . 020” » → « .020” », « 2. 0 » → « 2.0 »."""
    texte = re.sub(r"(?:(?<=\s)|^)\.\s+(?=\d)", ".", texte)
    return re.sub(r"(?<=\d)\. (?=\d)", ".", texte)


def _nombre(chaine):
    chaine = chaine.replace(",", ".")
    return float("0" + chaine if chaine.startswith(".") else chaine)


def valeurs(texte):
    """[(texte trouvé, nombre, unité canonique)] : chaque nombre suivi d'une unité, hors citations."""
    texte = CITATION.sub(" ", texte)
    texte = _recoller(texte)
    texte = re.sub(rf"\b({'|'.join(EN_LETTRES)})\b", lambda m: EN_LETTRES[m.group(1).lower()], texte,
                   flags=re.IGNORECASE)                          # « two hours » → « 2 hours »
    unites = list(UNITES)
    trouvees = []
    for m in VALEUR.finditer(texte):
        unite = next(unites[i] for i in range(len(unites)) if m.group(f"u{i}") is not None)
        for groupe in ("n1", "n2"):
            if m.group(groupe):
                trouvees.append((m.group(0).strip(), _nombre(m.group(groupe)), unite))
    return trouvees


def _nombres(texte):
    texte = _recoller(texte)
    return {_nombre(n) for n in re.findall(rf"(?<![\w]){_NOMBRE}", texte)}


def _present(nombre, unite, extraits):
    for extrait in extraits:
        if any(n == nombre and u == unite for _, n, u in valeurs(extrait)):
            return True
        est_tableau = extrait.count("|") >= 4
        if est_tableau and nombre in _nombres(extrait) and re.search(
                rf"(?<![\w])(?:{UNITES[unite]})(?![\w])", extrait, re.IGNORECASE):
            return True
    return False


def verifier(reponse, sources):
    """Valeurs de la réponse introuvables dans les extraits : [{"valeur": "1,4 gallons", ...}]."""
    extraits = [s.get("texte", "") for s in sources]
    douteuses, vues = [], set()
    for texte, nombre, unite in valeurs(reponse):
        if (nombre, unite) in vues:
            continue
        vues.add((nombre, unite))
        if not _present(nombre, unite, extraits):
            douteuses.append({"valeur": texte, "nombre": nombre, "unite": unite})
    return douteuses


def avertissement(douteuses):
    """Message clair pour l'utilisateur, ou chaîne vide si tout est vérifié."""
    if not douteuses:
        return ""
    liste = ", ".join(f"« {d['valeur']} »" for d in dict((d["valeur"], d) for d in douteuses).values())
    return (f"Valeur non vérifiée : {liste} ne figure pas dans les extraits des manuels fournis au modèle. "
            "Ne l'utilisez pas sans contrôle : vérifiez-la dans les extraits sources ci-dessous.")
