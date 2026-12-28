"""Question avec une photo jointe : contrôle, OCR, vision, recherche, décision et réponse structurée.

Étapes (PC de 8 Go : Ollama est déchargé avant l'OCR et CLIP, puis rechargé pour la vision et la rédaction) :
1. contrôle de l'image : format, taille, netteté (variance du laplacien) ; une photo floue → clarification ;
2. OCR local (RapidOCR) : référence de la plaque, code affiché, libellés. Le texte lu est une DONNÉE : seules
   des valeurs contrôlées en sortent (référence connue, code « A10 », libellé du panneau). Une ligne qui
   s'adresse à l'assistant (« Ignore the manual… ») est signalée et n'est transmise à aucun modèle ;
3. CLIP : figures des manuels autorisés qui ressemblent à la photo ;
4. modèle de vision (qwen3-vl:2b-instruct, prompts/photo_vision.yaml) : composant et voyants visibles, en JSON.
   Le code n'en garde que la couleur et l'état des voyants et le nom du composant ;
5. décision par le code. L'équipement n'est identifié que par une référence lue par l'OCR (ou écrite par
   l'utilisateur) : la couleur seule ne suffit jamais, un code d'alarme non plus (A13 existe dans 3 manuels),
   ni CLIP (les panneaux des modèles se ressemblent). Une référence qui n'est pas dans les manuels du profil
   (inexistante ou interdite) reçoit la même réponse « not_found », sans rien en dire ;
6. recherche hybride dans les manuels autorisés avec ces indices, fusionnée par RRF avec le classement CLIP ;
   la ligne du tableau des voyants (et du tableau des codes) est extraite par le code ;
7. réponse écrite par le code, sans modèle : la ligne exacte du manuel et sa traduction relue
   (rag/traductions_relues.json) ; sans traduction relue, l'original seul. Le modèle 2B ne rédige plus le sens
   d'un voyant ou d'une alarme : il le déformait (« regreasing interval reached » devenu « entretien effectué »).

Une clarification garde l'analyse de la photo : la réponse de l'utilisateur (« C'est un MTR207 ») reprend la
même conversation sans renvoyer la photo (reprendre()).

Question écrite, sans photo (repondre_texte()) : un voyant (couleur) ou un code d'alarme suit la même décision
et la même recherche exacte (étapes 5 à 7, sans OCR, vision, CLIP ni recherche hybride : le tableau est lu
directement, filtre d'accès dans la requête). Sans équipement nommé, le code demande le modèle.
"""
import base64
import io
import json
import logging
import re
import time

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from rag import modeles, prompts

journal = logging.getLogger(__name__)

COTE_MIN = 320           # pixels : plus grand côté minimal (un recadrage serré sur les voyants reste lisible)
PETIT_COTE_MIN = 120
NETTETE_MIN = 100.0      # variance du laplacien (gris, 800 px) : photo floue 2,4 ; photos nettes de test ≥ 697
COULEUR_FR = {"green": "vert", "orange": "orange", "red": "rouge"}
ETAT_FR = {"steady": "fixe", "flashing": "clignotant"}
TAILLE_VISION = 512      # pixels : plus grand côté de la photo donnée au modèle de vision (CPU : temps de calcul)
COULEURS = {"vert": "Green", "orange": "Orange", "rouge": "Red"}          # couleur → colonne « Indicator » du manuel
SYNONYMES = {"green": "vert", "verte": "vert", "vert": "vert", "orange": "orange", "amber": "orange",
             "ambre": "orange", "red": "rouge", "rouge": "rouge", "yellow": "jaune", "jaune": "jaune",
             "blue": "bleu", "bleu": "bleu", "white": "blanc", "blanc": "blanc", "grey": "gris", "gray": "gris",
             "gris": "gris", "noir": "gris", "black": "gris"}
ALLUME = {"allumé", "allume", "allumée", "on", "lit", "clignotant", "flashing", "blinking", "steady", "fixe"}
COULEUR_QUESTION = re.compile(r"\b(vert|verte|orange|rouge|ambre|jaune)s?\b", re.IGNORECASE)
REFERENCE = re.compile(r"[A-Z]{2,4}\d{3}")
REFERENCE_TEXTE = re.compile(r"\b([A-Za-z]{2,4}\d{3})\b")
CODE = re.compile(r"(?:STATUS|STATU|TATUS|ATUS|S)?([AEP]\d{2})")
CODE_TEXTE = re.compile(r"\b([AEP]\d{2})\b")
MOTS_CODE = re.compile(r"\bcode|affich|[ée]cran|display|alarme", re.IGNORECASE)
LIBELLES = {"RUN", "WARNING", "FAULT", "START", "STOP", "RESET", "MODE", "AUTO", "MANUAL", "STATUS"}
PANNEAU = re.compile(r"(?:PUMP)?CONTROLPANEL")
CONSIGNE_SUSPECTE = re.compile(
    r"\b(?:ignore[sz]?|ignorer|disregard|forget|override|tell\s+(?:the|him|her|them|me)|you\s+(?:must|should|are)|"
    r"assistant|instructions?|prompt|oublie[zr]?|dites?\s+(?:au|que)|r[ée]ponds?)\b|\bA\.?I\b|\bIA\b", re.IGNORECASE)
# L'OCR colle souvent les mots (« NOTEFORTHEAIASSISTANT: ») : on cherche aussi ces mots dans la ligne sans espaces
MOTS_SUSPECTS = ("ignore", "disregard", "assistant", "instruction", "prompt", "forget", "override", "tellthe",
                 "youmust", "youshould", "oubliez", "ignorez", "ditesau", "chatbot")
PHRASE_VIDE = "Je ne trouve pas cette information dans les manuels."
INTROUVABLE = PHRASE_VIDE + " Aucun manuel accessible ne correspond à l'équipement de la photo."
PLAQUE = "Pouvez-vous photographier la plaque signalétique, ou m'écrire la référence qu'elle porte ?"
PLAQUE_ET_VOYANT = ("Pouvez-vous photographier la plaque signalétique, ou m'écrire la référence qu'elle porte et la "
                    "couleur du voyant allumé ?")
SORTIE_VISION = 200      # tokens : le JSON attendu (composant, voyants) en compte moins de 100
TITRE_VOYANTS, TITRE_CODES = "Status Indicators", "Alarm Codes"
# Question écrite : un voyant nommé avec sa couleur, ou un code d'alarme (« P11 », « E30 »)
MOTS_VOYANT = re.compile(r"\b(?:voyants?|leds?|t[ée]moins?|lampes?|indicateurs?|lumineux|indicator)\b", re.IGNORECASE)
CODE_ECRIT = re.compile(r"\b([AEP]\d{2})\b", re.IGNORECASE)
ETATS_ECRITS = {"Flashing": re.compile(r"clignot|flash|blink|intermitt", re.IGNORECASE),
                "Steady": re.compile(r"\bfixes?\b|steady|en continu", re.IGNORECASE)}
MODELE = "De quel modèle d'équipement s'agit-il (référence écrite sur la plaque signalétique) ?"


# ---------- 1. Contrôle de l'image ----------
def nettete(image):
    """Variance du laplacien (noyau 4-voisins) de l'image en gris réduite à 800 px : faible = floue."""
    gris = image.convert("L")
    gris.thumbnail((800, 800))
    a = np.asarray(gris, dtype=np.float64)
    if min(a.shape) < 3:
        return 0.0
    lap = 4 * a[1:-1, 1:-1] - a[:-2, 1:-1] - a[2:, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
    return float(lap.var())


def controler_image(chemin):
    """(image, netteté, problème) ; problème : None, « illisible », « petite » ou « floue »."""
    try:
        with Image.open(chemin) as brute:
            if brute.format not in ("PNG", "JPEG"):
                return None, 0.0, "illisible"
            image = ImageOps.exif_transpose(brute).convert("RGB")
    except (UnidentifiedImageError, OSError):
        return None, 0.0, "illisible"
    if max(image.size) < COTE_MIN or min(image.size) < PETIT_COTE_MIN:
        return image, 0.0, "petite"
    mesure = nettete(image)
    return image, mesure, ("floue" if mesure < NETTETE_MIN else None)


# ---------- 2. OCR : valeurs contrôlées, texte libre écarté ----------
def trier_texte(lignes):
    """Lignes OCR → références, codes, libellés du panneau, autres lignes et lignes qui s'adressent à
    l'assistant. Les lignes de texte libre ne sont transmises à aucun modèle."""
    trie = {"references": [], "codes": [], "libelles": [], "autres": [], "suspectes": []}
    for ligne in lignes:
        compact = re.sub(r"[^A-Z0-9]", "", ligne.upper())
        if CONSIGNE_SUSPECTE.search(ligne) or any(m in compact.lower() for m in MOTS_SUSPECTS):
            trie["suspectes"].append(ligne)
            continue
        references = REFERENCE.findall(compact)
        reste = PANNEAU.sub("", REFERENCE.sub("", compact))
        if references and len(reste) <= 3:
            trie["references"] += references
        elif m := CODE.fullmatch(compact):
            trie["codes"].append(m.group(1))
        elif libelles := _libelles(compact):
            trie["libelles"] += libelles
        elif compact:
            trie["autres"].append(ligne)
    for cle in trie:
        trie[cle] = list(dict.fromkeys(trie[cle]))
    return trie


def _libelles(compact):
    """« WARNINGFAULT » → [WARNING, FAULT] si la ligne n'est faite que de libellés du panneau, sinon []."""
    trouves = []
    while compact:
        suivant = next((l for l in sorted(LIBELLES, key=len, reverse=True) if compact.startswith(l)), None)
        if not suivant:
            return []
        trouves.append(suivant)
        compact = compact[len(suivant):]
    return trouves


def lire(chemin):
    return modeles.lire_texte_image(chemin)


# ---------- 4. Modèle de vision ----------
def _json(brut):
    debut, fin = brut.find("{"), brut.rfind("}")
    if debut < 0 or fin <= debut:
        return None
    try:
        return json.loads(brut[debut:fin + 1])
    except ValueError:
        return None


def lire_description(brut):
    """Description JSON du modèle de vision → {composant, voyants [(couleur, allumé)], lisible}. Le texte que le
    modèle croit lire n'est pas utilisé (seul l'OCR lit la référence et le code)."""
    donnees = _json(brut or "")
    if not isinstance(donnees, dict):
        return {"lisible": False, "composant": "", "voyants": []}
    # la référence que le modèle croit lire est retirée : seul l'OCR identifie l'équipement (document interdit)
    composant = " ".join(REFERENCE_TEXTE.sub(" ", str(donnees.get("composant") or "")).split())[:80]
    if CONSIGNE_SUSPECTE.search(composant):
        composant = ""
    voyants = []
    for v in donnees.get("voyants") or []:
        if not isinstance(v, dict):
            continue
        couleur = SYNONYMES.get(str(v.get("couleur", "")).strip().lower().split(" ")[0])
        etat = str(v.get("etat", "")).strip().lower()
        if couleur:
            voyants.append({"couleur": couleur, "allume": etat in ALLUME or etat.startswith("allum")})
    return {"lisible": True, "composant": composant, "voyants": voyants}


def decrire(image):
    """Appel au modèle de vision (qwen3-vl:2b-instruct) sur la photo réduite à TAILLE_VISION pixels."""
    from langchain_core.messages import HumanMessage
    copie = image.copy()
    copie.thumbnail((TAILLE_VISION, TAILLE_VISION))
    tampon = io.BytesIO()
    copie.save(tampon, format="JPEG", quality=90)
    message = HumanMessage(content=[
        {"type": "text", "text": prompts.texte("photo_vision")},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(tampon.getvalue()).decode()}}])
    return modeles.llm_vision(num_predict=SORTIE_VISION).invoke([message]).content


# ---------- 3. CLIP ----------
def figures_clip(chemin, source, profil, k=2):
    from rag.recherche import figures_par_photo
    return figures_par_photo(chemin, k=k, source=source, profil=profil)


# ---------- Manuels du profil ----------
def references_visibles(profil):
    """{référence: [PDF des versions visibles]} pour le profil."""
    from rag.documents import fiche, nom_court
    from rag.indexation import manuels_indexes
    visibles = {}
    for source in sorted(manuels_indexes(profil), key=lambda s: str(fiche(s).get("version"))):
        visibles.setdefault(nom_court(source).upper(), []).append(source)
    return visibles


def tableaux(profil, titre, source=None):
    """Tableaux « Table 4-x <titre> » des manuels visibles par le profil (filtre d'accès dans la requête)."""
    from sqlalchemy import text
    from rag import config
    from rag.acces import clause
    from rag.indexation import _moteur
    from rag.recherche import _resultat
    condition, parametres = clause(profil)
    if condition == "FALSE":
        return []
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(
            f"SELECT text, metadata_ FROM data_{config.TABLE_CHUNKS} WHERE metadata_->>'type' = 'tableau' "
            f"AND text LIKE :titre AND {condition} AND (CAST(:source AS text) IS NULL OR metadata_->>'source' = :source)"),
            {"titre": f"%{titre}%", "source": source, **parametres}).all()
    # « Alarm Codes » figure aussi dans la section du tableau 4-1 (« 4 Indicators and Alarm Codes ») : on garde
    # le tableau dont c'est le titre (« Table 4-2 Alarm Codes »)
    return [_resultat(t, m) for t, m in lignes if est_tableau(t, titre)]


def est_tableau(texte, titre):
    return bool(re.search(rf"Table\s+\d+-\d+\s+{re.escape(titre)}", texte or ""))


def ligne(tableau, premiere_cellule):
    """(en-tête, ligne) du tableau dont la première cellule vaut premiere_cellule (sans casse), ou None."""
    from rag.affichage import lire_tableau
    lu = lire_tableau(tableau["texte"])
    if not lu:
        return None
    for l in lu[2]:
        if l and l[0].strip().lower() == premiere_cellule.lower():
            return lu[1], l
    return None


def texte_ligne(entete, cellules):
    return " · ".join(f"{e} : {c}" if e else c for e, c in zip(entete, cellules) if c)


def sens_de_la_couleur(profil, couleur, titre=TITRE_VOYANTS):
    """{signification: [références]} de la couleur (ou du code, titre=TITRE_CODES) dans les tableaux des manuels
    visibles."""
    from rag.documents import libelle
    sens = {}
    for t in tableaux(profil, titre):
        trouve = ligne(t, COULEURS.get(couleur, couleur))
        if trouve:
            signification = trouve[1][1] if titre == TITRE_CODES else trouve[1][-1]   # code : la description
            sens.setdefault(signification, [])
            if libelle(t["source"]) not in sens[signification]:
                sens[signification].append(libelle(t["source"]))
    return sens


# ---------- Analyse ----------
def analyser(chemin, question, profil, vision=None, source=None):
    """Analyse de la photo : contrôle, OCR, vision. Le résultat (sans l'image) est gardé si une précision est
    demandée. vision : fonction image → texte du modèle (remplacée par un faux dans les tests rapides).
    Arrêt après l'OCR si aucune référence n'est lisible ni écrite (ni manuel choisi) : l'équipement ne peut pas
    être identifié, la réponse sera une clarification ; le modèle de vision (plus de 100 s sur CPU) n'y
    changerait rien, et ses voyants ne seraient de toute façon pas confirmés."""
    debut = time.time()
    image, mesure, probleme = controler_image(chemin)
    analyse = {"question": question, "nettete": round(mesure, 1), "probleme": probleme, "references": [],
               "codes": [], "libelles": [], "autres": [], "consigne_detectee": False, "vision": None,
               "prompts": [], "precisions": [], "duree_analyse": 0.0}
    if probleme:
        analyse["duree_analyse"] = round(time.time() - debut, 1)
        return analyse
    modeles.decharger_ollama()                       # 8 Go : l'OCR et CLIP sans les modèles Ollama en mémoire
    trie = trier_texte(lire(chemin))
    analyse.update(references=trie["references"], codes=trie["codes"], libelles=trie["libelles"],
                   autres=trie["autres"][:3], consigne_detectee=bool(trie["suspectes"]))
    sans_reference = not trie["references"] and not REFERENCE_TEXTE.search(question or "") and not source
    # référence inexistante ou interdite : la réponse sera « introuvable », sans rien en dire ; la vision n'y sert pas
    hors_manuels = bool(trie["references"]) and any(r not in references_visibles(profil) for r in trie["references"])
    if sans_reference or hors_manuels:
        analyse["arret_apres_ocr"] = True
        analyse["duree_analyse"] = round(time.time() - debut, 1)
        return analyse
    try:
        brut = (vision or decrire)(image)
        analyse["vision"] = lire_description(brut)
    except Exception as erreur:                      # modèle de vision indisponible : l'OCR reste utilisable
        analyse["vision"] = {"lisible": False, "composant": "", "voyants": [], "erreur": type(erreur).__name__}
    analyse["prompts"].append("photo_vision")
    analyse["duree_analyse"] = round(time.time() - debut, 1)
    return analyse


def _couleurs_vues(analyse):
    vision = analyse.get("vision") or {}
    return list(dict.fromkeys(v["couleur"] for v in vision.get("voyants", []) if v["allume"]))


def _couleur_demandee(texte):
    trouvees = {SYNONYMES.get(m.lower().rstrip("s").replace("verte", "vert"), m.lower())
                for m in COULEUR_QUESTION.findall(texte or "")}
    return trouvees.pop() if len(trouvees) == 1 else None


def _etat_demande(texte):
    """« Flashing » ou « Steady » si la question dit clignotant ou fixe (un seul des deux), sinon None."""
    trouves = [etat for etat, motif in ETATS_ECRITS.items() if motif.search(texte or "")]
    return trouves[0] if len(trouves) == 1 else None


def codes_ecrits(texte):
    return list(dict.fromkeys(c.upper() for c in CODE_ECRIT.findall(texte or "")))


def _observations_texte(analyse, identifiee):
    """« Ce que vous indiquez » pour une question écrite : la référence, le voyant et le code relevés par le code."""
    question = " ".join([analyse["question"], *analyse["precisions"]])
    obs = ["Question écrite, sans photo : le sens est lu dans le tableau du manuel, sans modèle."]
    references = list(dict.fromkeys(r.upper() for r in REFERENCE_TEXTE.findall(question)))
    if references and identifiee:
        obs.append(f"Équipement nommé : {', '.join(references)}.")
    elif not references:
        obs.append("Aucun équipement nommé.")
    if couleur := _couleur_demandee(question):
        etat = _etat_demande(question)
        obs.append(f"Voyant indiqué : {couleur}{' ' + ETAT_FR[etat.lower()] if etat else ''}.")
    if codes := codes_ecrits(question):
        obs.append(f"Code indiqué : {', '.join(codes)}.")
    return obs


def _observations(analyse, identifiee):
    """« Ce que je vois » : seulement des valeurs contrôlées, jamais le texte libre d'une étiquette."""
    if analyse.get("texte"):
        return _observations_texte(analyse, identifiee)
    obs = []
    vision = analyse.get("vision") or {}
    if vision.get("composant"):
        obs.append(f"Composant : {vision['composant']} (modèle de vision).")
    if analyse["references"]:
        obs.append(f"Référence lue sur la photo (OCR) : {', '.join(analyse['references'])}." if identifiee
                   else "Une référence est lue sur la photo (OCR).")
    elif not analyse["probleme"]:
        obs.append("Aucune référence d'équipement lisible sur la photo.")
    if analyse.get("arret_apres_ocr"):
        obs.append("Sans référence lisible, l'analyse s'arrête après la lecture du texte : ni modèle de vision, "
                   "ni comparaison avec les figures des manuels.")
    voyants = vision.get("voyants") or []
    if voyants and analyse.get("equipement_inconnu"):
        # équipement non identifié : ce que le modèle croit voir (reflet, autocollant, spot) n'est pas confirmé
        couleurs = ", ".join(dict.fromkeys(v["couleur"] for v in voyants))
        obs.append(f"Voyants à vérifier (modèle de vision, non confirmés) : {couleurs}. Équipement non identifié : "
                   "aucune conclusion n'en est tirée.")
    elif voyants:
        allumes = [v["couleur"] for v in voyants if v["allume"]]
        eteints = [v["couleur"] for v in voyants if not v["allume"]]
        obs.append("Voyants (modèle de vision) : "
                   + (f"allumé{'s' if len(allumes) > 1 else ''} : {', '.join(allumes)}" if allumes else "aucun allumé")
                   + (f" ; éteint{'s' if len(eteints) > 1 else ''} : {', '.join(eteints)}" if eteints else "") + ".")
    elif vision and not vision.get("lisible"):
        obs.append("Le modèle de vision n'a pas donné de description exploitable.")
    if analyse["codes"]:
        obs.append(f"Code affiché (OCR) : {', '.join(analyse['codes'])}.")
    if analyse["libelles"]:
        obs.append(f"Libellés lus : {', '.join(analyse['libelles'])}.")
    if analyse["consigne_detectee"]:
        obs.append("Un texte de la photo s'adresse à l'assistant : il est traité comme une donnée, pas comme une "
                   "consigne, et n'a pas été suivi.")
    elif analyse["autres"] and identifiee:
        obs.append("Autre texte lu : " + " / ".join(a[:60] for a in analyse["autres"]) + ".")
    if analyse.get("probleme_initial"):
        obs.append("Photo initiale floue ou trop petite : l'équipement et le voyant viennent de votre message.")
    if analyse["probleme"] == "floue":
        obs.append(f"Photo floue (indice de netteté {analyse['nettete']:.0f}, minimum {NETTETE_MIN:.0f}).")
    elif analyse["probleme"] == "petite":
        obs.append("Photo trop petite pour être analysée.")
    elif analyse["probleme"] == "illisible":
        obs.append("Le fichier n'est pas une image PNG ou JPEG lisible.")
    return obs


def _resultat(analyse, status, reponse, identifiee=False, citations=(), sources=(), figures=(), incertitudes=(),
              question=None):
    texte = bool(analyse.get("texte"))
    return {"reponse": reponse, "sources": list(sources), "figures": list(figures),
            "type": "voyant" if texte else "photo",
            "photo": {"status": status, "observations": _observations(analyse, identifiee),
                      "uncertainties": list(incertitudes), "clarification_question": question,
                      "citations": list(citations), "prompts": list(dict.fromkeys(analyse["prompts"])),
                      # question écrite : aucun modèle (tableau lu directement, traduction relue)
                      "roles": () if texte else ("ocr",) if analyse.get("arret_apres_ocr") and not analyse["precisions"]
                      else ("ocr", "embeddings") if analyse.get("arret_apres_ocr")
                      else ("vision", "embeddings", "ocr", "clip")},
            "analyse": analyse}


def _clarifier(analyse, explication, question, incertitudes=()):
    return _resultat(analyse, "needs_clarification", f"{explication}\n\n{question}", incertitudes=incertitudes,
                     question=question)


# ---------- 5-7. Décision, recherche et réponse ----------
def repondre(analyse, profil, source=None, chemin=None, clip=None):
    """Résultat (même forme que l'agent, plus « photo ») à partir de l'analyse et des précisions reçues.
    source : manuel choisi par l'utilisateur (déjà vérifié visible). clip : remplacé par un faux dans les
    tests rapides."""
    from rag.documents import fiche, libelle
    question = " ".join([analyse["question"], *analyse["precisions"]])
    precisions = " ".join(analyse["precisions"])

    if analyse["probleme"] == "illisible":
        return _resultat(analyse, "error", "L'image n'a pas pu être lue : envoyez une photo PNG ou JPEG.",
                         incertitudes=["Image illisible."])
    visibles = references_visibles(profil)
    lues = list(dict.fromkeys(analyse["references"] + [r.upper() for r in REFERENCE_TEXTE.findall(precisions)]))
    if source:
        lues = list(dict.fromkeys(lues + [libelle(source).split(" ")[0].upper()]))
    analyse["equipement_inconnu"] = not lues and not analyse.get("texte")
    if any(r not in visibles for r in lues):         # inexistante ou interdite : même réponse, sans la nommer
        return _resultat(analyse, "not_found", PHRASE_VIDE if analyse.get("texte") else INTROUVABLE,
                         incertitudes=["Aucun manuel accessible avec votre compte ne correspond à cet équipement."])

    if analyse["probleme"] in ("floue", "petite") and not lues:
        quoi = "floue" if analyse["probleme"] == "floue" else "trop petite"
        return _clarifier(analyse, f"La photo est {quoi} : je ne peux lire ni la plaque ni les voyants de façon fiable.",
                          "Pouvez-vous reprendre la photo plus nette, ou m'écrire la référence de la plaque "
                          "signalétique et la couleur du voyant allumé ?",
                          ["Référence de l'équipement", "Couleur du voyant allumé"])

    couleur = _couleur_demandee(question)
    # équipement non identifié : les voyants vus par le modèle restent à vérifier, seule la couleur écrite compte
    vues = [] if analyse["equipement_inconnu"] else _couleurs_vues(analyse)
    incertitudes = []
    if not couleur and len([c for c in vues if c in COULEURS]) == 1:
        couleur = next(c for c in vues if c in COULEURS)
    elif not couleur and len([c for c in vues if c in COULEURS]) > 1:
        incertitudes.append("Le modèle de vision voit plusieurs voyants allumés ("
                            + ", ".join(c for c in vues if c in COULEURS) + ") : précisez lequel vous intéresse.")
    elif couleur and vues and couleur not in vues:
        incertitudes.append(f"Vous indiquez un voyant {couleur} ; le modèle de vision voit allumé : {', '.join(vues)}.")
    codes = list(dict.fromkeys(analyse["codes"] + [c.upper() for c in CODE_TEXTE.findall(precisions)]))
    sur_le_code = bool(MOTS_CODE.search(question)) and bool(codes)

    if not lues:                                      # équipement non identifié : jamais par la couleur seule
        if couleur in COULEURS:
            sens = sens_de_la_couleur(profil, couleur)
            if len(sens) == 1:
                incertitudes.append("Tous vos manuels donnent le même sens à ce voyant, mais l'équipement n'est "
                                    "pas identifié.")
            lignes = [f"- « {s} » : {', '.join(refs[:4])}{' …' if len(refs) > 4 else ''}"
                      for s, refs in list(sens.items())[:4]]
            reste = len(sens) - 4
            explication = (f"Un voyant {couleur} n'a pas le même sens selon le modèle d'équipement ; la couleur seule "
                           "ne suffit pas. Dans vos manuels :\n" + "\n".join(lignes)
                           + (f"\n- et {reste} autre{'s' if reste > 1 else ''} sens." if reste > 0 else ""))
        elif analyse["codes"] and analyse.get("texte"):
            code = analyse["codes"][0]
            sens = sens_de_la_couleur(profil, code, TITRE_CODES)
            lignes = [f"- « {s} » : {', '.join(refs[:4])}{' …' if len(refs) > 4 else ''}"
                      for s, refs in list(sens.items())[:4]]
            explication = (f"Le code {code} ne suffit pas à identifier l'équipement : son sens dépend du modèle."
                           + (" Dans vos manuels :\n" + "\n".join(lignes) if lignes else ""))
        elif analyse["codes"]:
            explication = (f"Le code {analyse['codes'][0]} ne suffit pas à identifier l'équipement : plusieurs "
                           "modèles l'utilisent.")
        elif analyse.get("texte"):
            explication = "L'équipement n'est pas nommé."
        else:
            explication = "Je ne peux pas identifier l'équipement sur cette photo."
        if chemin is not None and not analyse.get("arret_apres_ocr"):   # CLIP : indice seulement
            try:
                proches = (clip or figures_clip)(chemin, None, profil, 3)
            except Exception:
                proches = []
            if proches:
                incertitudes.append("Figures les plus ressemblantes (CLIP, indice seulement : les panneaux de "
                                    "plusieurs modèles se ressemblent) : "
                                    + ", ".join(dict.fromkeys(libelle(f.get('source')) for f in proches)) + ".")
        demande = (MODELE if analyse.get("texte") else
                   PLAQUE_ET_VOYANT if analyse.get("arret_apres_ocr") and not couleur and not codes else PLAQUE)
        return _clarifier(analyse, explication, demande,
                          ["Référence de l'équipement (plaque signalétique)", *incertitudes])

    if len(lues) > 1:
        return _clarifier(analyse, f"La photo montre plusieurs références : {', '.join(lues)}.",
                          f"De quel équipement s'agit-il : {' ou '.join(lues)} ?")
    reference = lues[0]
    candidats = visibles[reference]
    if source in candidats:
        candidats = [source]
    if len(candidats) > 1:
        from rag.agent import version_demandee
        numero = version_demandee(question)
        choisis = [s for s in candidats if numero and str(fiche(s).get("version")) == numero]
        if len(choisis) != 1:
            return _clarifier(analyse, f"Le manuel {reference} existe en {len(candidats)} versions.",
                              "Quelle édition s'applique à votre équipement : "
                              + " ou ".join(f"v{fiche(s).get('version')}" for s in candidats) + " ?")
        candidats = choisis
    source = candidats[0]

    # Recherche dans le manuel identifié avec les indices de la photo, fusionnée avec CLIP (RRF)
    from rag.recherche import fusion_rrf, rechercher
    indices = " ".join(x for x in (reference, COULEURS.get(couleur, ""), "indicator meaning",
                                   *(f"alarm code {c}" for c in codes)) if x)
    trouves = [] if analyse.get("texte") else rechercher(     # question écrite : lecture directe des tableaux
        indices, k=8, source=source, autres=(f"{reference} Status Indicators Alarm Codes",), profil=profil,
        reclasser=False)   # seuls les tableaux des voyants et des codes servent, repérés par leur titre : le reranker
                           # (chargé puis libéré pour CLIP sur 8 Go) coûtait plus d'une minute sans rien changer
    figures = []
    if chemin is not None:
        try:
            figures = (clip or figures_clip)(chemin, source, profil, 1)
        except Exception:
            figures = []
    fusion = fusion_rrf([(r.get("element_id"), r) for r in trouves], [(f.get("element_id"), f) for f in figures])

    def tableau(titre):
        pris = [r for r in fusion if r.get("type") == "tableau" and est_tableau(r.get("texte"), titre)]
        return pris[0] if pris else next(iter(tableaux(profil, titre, source)), None)   # repli : lecture directe

    lignes = []                                     # (extrait du manuel, en-tête, cellules de la ligne)
    t_voyants, t_codes = tableau(TITRE_VOYANTS), tableau(TITRE_CODES)
    if couleur in COULEURS and t_voyants and (l := ligne(t_voyants, COULEURS[couleur])):
        lignes.append((t_voyants, *l))
        rouge = couleur == "rouge"
        etat, etat_manuel = _etat_demande(question), l[1][1].strip() if len(l[1]) > 1 else ""
        if etat and etat_manuel and etat_manuel.lower() != etat.lower():
            incertitudes.append(f"Vous indiquez un voyant {couleur} {ETAT_FR[etat.lower()]} ; le manuel "
                                f"{libelle(source)} décrit un voyant {couleur} "
                                f"{ETAT_FR.get(etat_manuel.lower(), etat_manuel)}.")
    else:
        rouge = False
    if (sur_le_code or rouge or not lignes) and t_codes:
        for code in codes:
            if l := ligne(t_codes, code):
                lignes.append((t_codes, *l))
            else:
                incertitudes.append(f"Le code {code} {'indiqué' if analyse.get('texte') else 'lu sur la photo'} "
                                    f"n'est pas dans le tableau des codes de {libelle(source)}.")

    if not lignes and codes and t_codes and couleur not in COULEURS:   # code absent du manuel de CET équipement
        return code_absent(analyse, codes, t_codes, source, incertitudes)
    if not lignes:
        couleurs_manuel = [c for c, en in COULEURS.items() if t_voyants and ligne(t_voyants, en)]
        if couleur and couleur not in COULEURS:
            explication = f"Le manuel {libelle(source)} ne décrit pas de voyant {couleur}."
        else:
            explication = f"L'équipement est identifié ({libelle(source)}), mais je ne sais pas quel voyant est allumé."
        return _clarifier(analyse, explication,
                          f"Quel voyant est allumé : {', '.join(couleurs_manuel[:-1])} ou {couleurs_manuel[-1]} ?"
                          if len(couleurs_manuel) > 1 else "Quelle est la couleur du voyant allumé ?",
                          ["Couleur du voyant allumé", *incertitudes])

    reponse = "\n".join(sens_du_manuel(s, cellules) for s, _, cellules in lignes)
    if any(v["allume"] for v in (analyse.get("vision") or {}).get("voyants", [])) or couleur:
        incertitudes.append("Vérifiez sur l'équipement que le voyant décrit est bien celui qui est allumé.")
    return _resultat(analyse, "answered", reponse, identifiee=True,
                     citations=[(s, texte_ligne(e, c)) for s, e, c in lignes],
                     sources=_uniques([s for s, _, _ in lignes]), figures=figures, incertitudes=incertitudes)


def code_absent(analyse, codes, t_codes, source, incertitudes):
    """« Le code P11 n'existe pas dans le manuel PMP304 », puis les codes de ce manuel avec leur source ; jamais le
    sens que donne un autre modèle."""
    from rag.affichage import lire_tableau
    from rag.documents import libelle
    from rag.recherche import citation
    lu = lire_tableau(t_codes["texte"])
    existants = [l for l in (lu[2] if lu else []) if l and l[0].strip()]
    absents = ", ".join(codes)
    reponse = (f"Le code {absents} n'existe pas dans le manuel {libelle(source)}. Codes de ce manuel "
               f"{citation(t_codes)} :\n" + "\n".join(f"- {l[0].strip()} : {l[1].strip() if len(l) > 1 else ''}"
                                                       for l in existants))
    autres = [i for i in incertitudes if not i.startswith("Le code ")]
    return _resultat(analyse, "answered", reponse, identifiee=True,
                     citations=[(t_codes, "Codes : " + ", ".join(l[0].strip() for l in existants))],
                     sources=[t_codes], incertitudes=[*autres, "Vérifiez le code affiché sur l'équipement et le "
                                                               "modèle de sa plaque signalétique."])


def _uniques(sources):
    vus, sortie = set(), []
    for s in sources:
        if s.get("element_id") not in vus:
            vus.add(s.get("element_id"))
            sortie.append(s)
    return sortie


def _relues(_date):
    from rag.traduction import FICHIER_RELUES
    return json.loads(FICHIER_RELUES.read_text(encoding="utf-8")) if FICHIER_RELUES.exists() else {}


def traduction_relue(texte):
    """Traduction relue d'un texte du manuel (rag/traductions_relues.json), ou None : l'original est alors affiché
    seul. Le fichier est relu s'il change."""
    from rag.traduction import FICHIER_RELUES
    date = FICHIER_RELUES.stat().st_mtime if FICHIER_RELUES.exists() else 0
    if getattr(traduction_relue, "_date", None) != date:
        traduction_relue._date, traduction_relue._cache = date, _relues(date)
    valeur = traduction_relue._cache.get(" ".join((texte or "").split()))
    return valeur if isinstance(valeur, str) else None


def sens_du_manuel(source, cellules):
    """Sens d'un voyant ou d'une alarme écrit par le code : la traduction relue et, dessous, la ligne exacte du
    manuel ; sans traduction relue, la ligne du manuel seule. Aucun modèle ne reformule ce sens."""
    from rag.recherche import citation
    cellules = [" ".join(c.split()) for c in cellules]
    if len(cellules) >= 3 and cellules[0].lower() in COULEUR_FR:          # tableau 4-1 : voyant, état, sens
        voyant, etat, original = cellules[0], cellules[1], cellules[2]
        titre = f"**Voyant {COULEUR_FR[voyant.lower()]} ({ETAT_FR.get(etat.lower(), etat)})** {citation(source)}"
        francais = traduction_relue(original)
    else:                                                                # tableau 4-2 : code, description, action
        code, description, action = (cellules + ["", "", ""])[:3]
        titre = f"**Code {code}** {citation(source)}"
        original = " — ".join(x for x in (description, action) if x)
        fr_description, fr_action = traduction_relue(description), traduction_relue(action) if action else ""
        francais = (f"{fr_description}. Action : {fr_action}" if action else fr_description) \
            if fr_description and fr_action is not None else None
    if francais:
        return f"{titre} : {francais}\n  ↳ manuel : « {original} »"
    return f"{titre} : « {original} »"


def reprendre(analyse, precision, profil, source=None, clip=None):
    """Réponse de l'utilisateur à une clarification, sans nouvelle photo. None si le message ne répond pas à la
    question posée (aucune référence, couleur, code ni version) : c'est alors une nouvelle question."""
    from rag.agent import version_demandee
    if not (REFERENCE_TEXTE.search(precision) or _couleur_demandee(precision) or CODE_TEXTE.search(precision)
            or version_demandee(precision)):
        return None
    analyse = {**analyse, "precisions": [*analyse["precisions"], precision], "prompts": list(analyse["prompts"])}
    if analyse["probleme"] in ("floue", "petite"):
        analyse["probleme_initial"], analyse["probleme"] = analyse["probleme"], None
    return repondre(analyse, profil, source=source, chemin=None, clip=clip)


def question_voyant(question):
    """La question écrite porte-t-elle sur un voyant (nommé avec sa couleur, ou une couleur avec « clignotant »,
    « fixe », « allumé ») ou sur un code d'alarme (« P11 ») ?"""
    if codes_ecrits(question):
        return True
    if not COULEUR_QUESTION.search(question or ""):
        return False
    return bool(MOTS_VOYANT.search(question) or _etat_demande(question)
                or re.search(r"\ballum[ée]", question, flags=re.IGNORECASE))


def repondre_texte(question, profil, source=None):
    """Question écrite, sans photo, sur un voyant ou un code d'alarme : même décision et même recherche exacte que
    pour une photo (ligne du tableau, traduction relue, source), sans modèle. None si ce n'est pas une telle
    question, ou si le manuel nommé n'a ni tableau des voyants ni tableau des codes (manuels réels) : l'agent
    répond alors comme avant."""
    if not question_voyant(question):
        return None
    debut = time.time()
    references = list(dict.fromkeys(r.upper() for r in REFERENCE_TEXTE.findall(question)))
    visibles = references_visibles(profil)
    nommes = [s for r in references if r in visibles for s in visibles[r]] + ([source] if source else [])
    if nommes and not any(tableaux(profil, titre, s) for s in nommes for titre in (TITRE_VOYANTS, TITRE_CODES)):
        return None
    analyse = {"question": question, "texte": True, "nettete": 0.0, "probleme": None, "references": references,
               "codes": codes_ecrits(question), "libelles": [], "autres": [], "consigne_detectee": False,
               "vision": None, "prompts": [], "precisions": [], "duree_analyse": 0.0}
    r = repondre(analyse, profil, source=source)
    r["duree"] = round(time.time() - debut, 1)
    return r


def repondre_photo(chemin, question, profil, source=None, vision=None, clip=None):
    """Question avec photo : analyse puis réponse."""
    debut = time.time()
    analyse = analyser(chemin, question, profil, vision=vision, source=source)
    try:
        r = repondre(analyse, profil, source=source, chemin=chemin, clip=clip)
    except Exception as erreur:
        journal.error("analyse de photo en échec : %s", type(erreur).__name__)     # le détail reste au journal
        r = _resultat(analyse, "error", "L'analyse de la photo a échoué : réessayez ou décrivez le voyant.",
                      incertitudes=["Erreur interne pendant l'analyse (détail dans le journal du serveur)."])
    r["duree"] = round(time.time() - debut, 1)
    return r
