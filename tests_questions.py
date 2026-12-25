"""Tests de bout en bout de MaintiDoc sur le vrai index et le vrai modèle Ollama.

Lancer :  uv run python tests_questions.py              (10 questions + 2 recherches par image)
          uv run python tests_questions.py --controle   (6 questions de contrôle, une seule fois, à la fin)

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


def verdict(q, reponse, sources, figures, douteuses=()):
    texte = reponse.lower()
    if q.get("sans_reponse"):
        return "juste" if "ne trouve pas" in texte else "faux"
    mots_ok = all(re.search(m, texte, flags=re.IGNORECASE) for m in q["mots"])
    attendus = [(q["source"], q["pages"])] + q.get("autres", [])       # autres manuels donnant la même info
    page_ok = any((s.get("source"), s.get("page")) in {(src, p) for src, pages in attendus for p in pages}
                  for s in sources)
    cite_ok = any(f"p. {p}" in reponse for _, pages in attendus for p in pages)   # page citée dans le texte
    figure_ok = "figure" not in q or any(Path(f["chemin_image"]).name == q["figure"] for f in figures)
    conditions = [mots_ok, page_ok and cite_ok and figure_ok]
    if sum(conditions) == 2 and douteuses:            # bonne valeur + valeur inventée (conversion) = partiel
        return "partiel"
    return {2: "juste", 1: "partiel", 0: "faux"}[sum(conditions)]


def page_attendue(q):
    return [f"[{Path(src).stem}, p. {p}]" for src, pages in [(q["source"], q["pages"])] + q.get("autres", [])
            for p in pages] if q["source"] else []


def une_question(q):
    """Pose une question à l'agent (dans le processus enfant) et renvoie la ligne de résultat."""
    debut = time.time()
    try:
        r = AgentMaintiDoc().demander(q["question"], thread_id=f"test-{q['id']}")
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
        "avertissement": r.get("avertissement", ""), "regeneree": r.get("regeneree", False),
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
        proches = figures_par_photo(chemin, k=3)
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
        q = next(q for q in QUESTIONS + QUESTIONS_CONTROLE if str(q["id"]) == identifiant)
        sortie.write_text(json.dumps(une_question(q), ensure_ascii=False), encoding="utf-8")
        sys.exit()

    controle = "--controle" in sys.argv
    fichier = FICHIER_CONTROLE if controle else FICHIER
    resultats = charger(fichier)
    if controle:
        tester_questions(resultats, QUESTIONS_CONTROLE, fichier)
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
