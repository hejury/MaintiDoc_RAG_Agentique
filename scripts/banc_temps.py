"""Banc de temps et de non-régression : les 42 questions de tests_questions.py (10 de test, 6 de contrôle,
8 nouvelles, 8 inédites, 10 sur le corpus fictif), posées au vrai agent et au vrai modèle, dans UN seul processus
(comme l'API : modèles chargés une fois, premier appel à froid).

    uv run python scripts/banc_temps.py --sortie docs/banc_avant.json [--prechauffer] [--ids 1,2,K3]

Verdict calculé par tests_questions.verdict (attentes écrites avant), durée de chaque question, part au-delà de
60 s. --prechauffer : préchargement fait au démarrage de l'API (rag/modeles.prechauffer), hors du temps mesuré.
Tous les modules rag sont importés au départ : un fichier modifié pendant le passage ne change pas ce passage.
"""
import argparse
import importlib
import json
import pkgutil
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sortie", required=True)
    parser.add_argument("--prechauffer", action="store_true")
    parser.add_argument("--ids")
    args = parser.parse_args()

    import rag
    for m in pkgutil.iter_modules(rag.__path__):
        importlib.import_module(f"rag.{m.name}")
    import tests_questions as tq
    from rag import modeles
    from rag.agent import AgentMaintiDoc

    questions = tq.QUESTIONS + tq.QUESTIONS_CONTROLE + tq.QUESTIONS_NOUVELLES + tq.QUESTIONS_INEDITES \
        + tq.QUESTIONS_CORPUS
    if args.ids:
        ids = args.ids.split(",")
        questions = [q for q in questions if str(q["id"]) in ids]
    modeles.decharger_ollama()                               # départ à froid, comme au démarrage
    prechauffage = None
    if args.prechauffer:
        debut = time.time()
        modeles.prechauffer()
        prechauffage = round(time.time() - debut, 1)
    agent = AgentMaintiDoc()
    lignes = []
    for q in questions:
        debut = time.time()
        r = agent.demander(q["question"], thread_id=f"banc-{q['id']}", profil=q.get("profil", tq.PROFIL))
        duree = round(time.time() - debut, 1)
        lignes.append({"id": q["id"], "question": q["question"], "duree_s": duree, "choix": r.get("choix"),
                       "type": r.get("type"), "verdict": tq.verdict(q, r["reponse"], r["sources"], r["figures"],
                                                                     r.get("valeurs_non_verifiees", [])),
                       "obtenu": r["reponse"]})
        print(f"[{q['id']}] {lignes[-1]['verdict']} {duree} s {r.get('choix')}", flush=True)
        Path(args.sortie).write_text(json.dumps({"prechauffage_s": prechauffage, "questions": lignes},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    durees = [l["duree_s"] for l in lignes]
    bilan = {"verdicts": {v: sum(l["verdict"] == v for l in lignes) for v in ("juste", "partiel", "faux")},
             "duree_totale_s": round(sum(durees), 1), "duree_mediane_s": sorted(durees)[len(durees) // 2],
             "au_dela_60s": sum(d > 60 for d in durees), "nombre": len(durees), "prechauffage_s": prechauffage}
    Path(args.sortie).write_text(json.dumps({**bilan, "questions": lignes}, ensure_ascii=False, indent=1),
                                 encoding="utf-8")
    print(json.dumps(bilan, ensure_ascii=False))


if __name__ == "__main__":
    main()
