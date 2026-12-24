"""Tests de bout en bout de MaintiDoc sur le vrai index et le vrai modèle Ollama.

Lancer :  uv run python tests_questions.py

- 10 questions posées une par une à l'agent (tous les manuels, sans filtre).
- 2 recherches par image avec des figures recadrées ou redimensionnées (pas les PNG de l'index).
Chaque résultat est ajouté au fur et à mesure à docs/resultats_tests.json.

Les réponses attendues ont été relevées dans les PDF avant d'interroger l'agent. Le verdict est calculé
à partir de ces attentes, sans regarder la réponse au préalable :
- juste   : les mots attendus sont dans la réponse ET la bonne page du bon manuel est citée
            (et la figure attendue est affichée, si la question en demande une) ;
- partiel : une seule de ces conditions ;
- faux    : aucune.
Pour la question sans réponse : juste si l'agent dit qu'il ne trouve pas, faux sinon.
"""
import json
import os
import re
import time
from pathlib import Path

from PIL import Image

from rag.agent import AgentMaintiDoc
from rag.config import DOSSIER_IMAGES, RACINE
from rag.recherche import citation, figures_par_photo

FICHIER = RACINE / "docs" / "resultats_tests.json"
DOSSIER_PHOTOS = RACINE / ".cache" / "photos_test"      # dérivées des manuels : non versionnées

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

# Photos : figure de l'index, transformée pour ne pas être identique au PNG indexé
PHOTOS = [
    {"id": "image 1", "original": "MN408_p12_fig1.png", "transformation": "recadrage au centre (70 %)"},
    {"id": "image 2", "original": "f00637-frame-mounted-centrfugal-pump-iom_p16_fig1.png",
     "transformation": "réduction à 50 % puis JPEG qualité 60"},
]


def sauver(resultats):
    FICHIER.parent.mkdir(exist_ok=True)
    temporaire = FICHIER.with_suffix(".json.tmp")
    temporaire.write_text(json.dumps(resultats, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporaire, FICHIER)


def verdict(q, reponse, sources, figures):
    texte = reponse.lower()
    if q.get("sans_reponse"):
        return "juste" if "ne trouve pas" in texte else "faux"
    mots_ok = all(re.search(m, texte, flags=re.IGNORECASE) for m in q["mots"])
    page_ok = any(s.get("source") == q["source"] and s.get("page") in q["pages"] for s in sources)
    cite_ok = any(f"p. {p}" in reponse for p in q["pages"])     # la page apparaît aussi dans le texte
    figure_ok = "figure" not in q or any(Path(f["chemin_image"]).name == q["figure"] for f in figures)
    conditions = [mots_ok, page_ok and cite_ok and figure_ok]
    return {2: "juste", 1: "partiel", 0: "faux"}[sum(conditions)]


def tester_questions(resultats):
    agent = AgentMaintiDoc()
    for q in QUESTIONS:
        print(f"\n[{q['id']}/10] {q['question']}", flush=True)
        debut = time.time()
        try:
            r = agent.demander(q["question"], thread_id=f"test-{q['id']}")
            reponse, sources, figures, outils = r["reponse"], r["sources"], r["figures"], r["outils"]
            erreur = None
        except Exception as e:                       # noter l'erreur et passer à la question suivante
            reponse, sources, figures, outils, erreur = "", [], [], [], repr(e)
        duree = round(time.time() - debut, 1)
        ligne = {
            "id": q["id"], "manuel": q["manuel"], "question": q["question"], "attendu": q["attendu"],
            "page_attendue": [f"[{Path(q['source']).stem}, p. {p}]" for p in q["pages"]] if q["source"] else [],
            "obtenu": reponse, "sources": [citation(s) + f" ({s.get('type')})" for s in sources],
            "figures": [Path(f["chemin_image"]).name for f in figures], "outils": outils,
            "duree_s": duree, "verdict": "faux" if erreur else verdict(q, reponse, sources, figures),
        }
        if erreur:
            ligne["erreur"] = erreur
        resultats["questions"].append(ligne)
        sauver(resultats)
        print(f"  -> {ligne['verdict']} en {duree} s\n  {reponse[:300]}", flush=True)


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
        sauver(resultats)
        print(f"\n[{p['id']}] {p['transformation']} -> {ligne['verdict']} (rang {rang}) {noms}", flush=True)


if __name__ == "__main__":
    resultats = {"date": time.strftime("%Y-%m-%d %H:%M"), "questions": [], "recherche_image": []}
    tester_photos(resultats)
    tester_questions(resultats)
    q = resultats["questions"]
    print("\nBilan :", {v: sum(l["verdict"] == v for l in q) for v in ("juste", "partiel", "faux")},
          f"| durée totale {round(sum(l['duree_s'] for l in q))} s")
