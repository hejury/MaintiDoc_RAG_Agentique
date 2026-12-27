"""Trois questions écrites sur un voyant ou un code, par l'agent complet avec le vrai modèle chargé (Ollama).

Lancer :  uv run pytest tests/test_voyant_texte_modele.py -m modele -s

Les questions et leurs attendus sont fixés ici avant le passage ; les attendus du sens viennent de
data/corpus/fiches.json. Le résultat est enregistré dans docs/resultats_voyant_texte.json, réussite ou échec.
Le sens d'un voyant ou d'un code est écrit par le code (ligne du tableau, traduction relue) : le champ « choix »
montre si le modèle a servi.
"""
import json
import time
from datetime import date
from pathlib import Path

import pytest

RACINE = Path(__file__).parent.parent
RAPPORT = RACINE / "docs" / "resultats_voyant_texte.json"
FICHES = {f"{d['reference']}_v{d['version']}": d
          for d in json.loads((RACINE / "data" / "corpus" / "fiches.json").read_text(encoding="utf-8"))["documents"]}

QUESTIONS = [
    {"question": "Le voyant orange clignote sur la PMP310, qu'est-ce que ça veut dire ?", "profil": "technicien_pompes",
     "status": "answered", "document_id": "PMP310_v1",
     "contient": [next(v["signification"] for v in FICHES["PMP310_v1"]["voyants"] if v["voyant"] == "Orange")]},
    {"question": "Que faire si le MTR207 affiche le code A20 ?", "profil": "technicien_moteurs",
     "status": "answered", "document_id": "MTR207_v1",
     "contient": [x for a in FICHES["MTR207_v1"]["alarmes"] if a["code"] == "A20" for x in (a["description"], a["action"])]},
    {"question": "Le voyant orange clignote sur la PMP310, qu'est-ce que ça veut dire ?", "profil": "technicien_moteurs",
     "status": "not_found", "document_id": None, "contient": [], "interdit": ["PMP310", "PMP"]},
]


@pytest.mark.modele
def test_trois_questions_ecrites_vrai_modele():
    from rag.agent import AgentMaintiDoc
    from rag.sortie import structurer
    agent = AgentMaintiDoc()
    resultats = []
    for n, q in enumerate(QUESTIONS, start=1):
        debut = time.time()
        r = agent.demander(q["question"], f"voyant-{n}", profil=q["profil"])
        sortie = structurer(r)
        texte = " ".join("\n".join([sortie.answer, *sortie.observations, *sortie.uncertainties,
                                    *(c.extrait for c in sortie.citations)]).split())
        documents = sorted({c.document_id for c in sortie.citations})
        ligne = {**q, "obtenu": {"status": sortie.status, "documents": documents, "answer": sortie.answer,
                                 "observations": sortie.observations, "uncertainties": sortie.uncertainties,
                                 "citations": [c.model_dump() for c in sortie.citations], "choix": r.get("choix"),
                                 "modeles": sortie.versions.modeles},
                 "status_ok": sortie.status == q["status"],
                 "document_ok": q["document_id"] is None or documents == [q["document_id"]],
                 "contient_ok": all(" ".join(m.split()) in texte for m in q["contient"]),
                 "interdit_ok": not any(m in texte for m in q.get("interdit", [])),
                 "duree_s": round(time.time() - debut, 1)}
        ligne["reussi"] = all(ligne[c] for c in ("status_ok", "document_ok", "contient_ok", "interdit_ok"))
        resultats.append(ligne)
        print(f"{n}. {q['profil']} : {sortie.status} ({r.get('choix')}) {'OK' if ligne['reussi'] else 'ÉCHEC'} "
              f"{ligne['duree_s']} s\n{sortie.answer}\n", flush=True)
    RAPPORT.write_text(json.dumps({
        "_note": "Questions écrites sur un voyant ou un code ; attendus fixés avant le passage "
                 "(tests/test_voyant_texte_modele.py, data/corpus/fiches.json).",
        "date": date.today().isoformat(), "reussies": sum(x["reussi"] for x in resultats), "total": len(resultats),
        "questions": resultats}, ensure_ascii=False, indent=1), encoding="utf-8")
    assert all(x["reussi"] for x in resultats), [x for x in resultats if not x["reussi"]]
