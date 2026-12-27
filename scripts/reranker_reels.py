"""Test séparé du reranker sur les VRAIS manuels, en local seulement (textes d'ABB et de Pentair : jamais dans git).

Lancer :  uv run python scripts/reranker_reels.py preparer
              → .cache/reranker_reels/candidats.jsonl : pour chaque question de contrôle existante sur un vrai
                manuel, les 20 premiers candidats de la recherche actuelle, leur texte et leur pertinence
          uv run python scripts/reranker_reels.py evaluer chemin/reranker_maintidoc.zip   (ou le dossier dézippé)
              → .cache/reranker_reels/resultats.json : sans reranker, reranker d'origine, reranker adapté
                (inférence sur CPU, environ 2 min ; aucun entraînement)

Questions : celles de tests_questions.py dont la preuve a été relevée dans les PDF (scripts/rangs.py, PREUVES) et
qui portent sur un manuel d'équipement réel (MN403, MN408, MN414, f00637) : 1 à 8, C1 à C5, N1. Les questions
sur l'article « Attention » ne sont pas des questions de maintenance et sont laissées de côté.
Pertinent = bon manuel, bonne page, et texte qui contient la preuve (même règle que scripts/rangs.py).
"""
import json
import math
import re
import sys
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "scripts"))

DOSSIER = RACINE / ".cache" / "reranker_reels"
CANDIDATS = DOSSIER / "candidats.jsonl"
MODELE_ORIGINE = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
REVISION_ORIGINE = "1427fd652930e4ba29e8149678df786c240d8825"
MANUELS_REELS = ("MN403.pdf", "MN408.pdf", "MN414_0224.pdf", "f00637-frame-mounted-centrfugal-pump-iom.pdf")
N_CANDIDATS = 20


def preparer():
    from rag.agent import requete_anglaise
    from rag.documents import passage_complet
    from rag.recherche import rechercher
    from rangs import PREUVES
    from tests_questions import QUESTIONS, QUESTIONS_CONTROLE, QUESTIONS_NOUVELLES
    questions = [q for q in QUESTIONS + QUESTIONS_CONTROLE + QUESTIONS_NOUVELLES if q["id"] in PREUVES
                 and all(source in MANUELS_REELS for source, _, _ in PREUVES[q["id"]])]
    DOSSIER.mkdir(parents=True, exist_ok=True)
    lignes = []
    for q in questions:
        anglais = requete_anglaise(q["question"])
        resultats = rechercher(anglais, k=N_CANDIDATS, autres=(q["question"],), profil="responsable",
                                reclasser=False)
        candidats = [{"rang": i, "element_id": r.get("element_id"), "source": r.get("source"), "page": r.get("page"),
                      "texte": passage_complet(r["texte"], r),
                      "pertinent": any(r.get("source") == s and r.get("page") in pages and re.search(motif, r["texte"])
                                       for s, pages, motif in PREUVES[q["id"]])}
                     for i, r in enumerate(resultats, start=1)]
        lignes.append({"id": str(q["id"]), "question": q["question"], "requete_anglaise": anglais,
                       "candidats": candidats, "nombre_pertinents": max(1, sum(c["pertinent"] for c in candidats))})
        print(f"{q['id']:>3} : premier pertinent au rang "
              f"{next((c['rang'] for c in candidats if c['pertinent']), 'absent des 20')}", flush=True)
    CANDIDATS.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in lignes), encoding="utf-8")
    print(f"{len(lignes)} questions → {CANDIDATS.relative_to(RACINE)} (local, hors git)")


def ndcg_a_5(pertinences, nombre_pertinents):
    dcg = sum(1 / math.log2(i + 2) for i, p in enumerate(pertinences[:5]) if p)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(5, nombre_pertinents)))
    return dcg / ideal if ideal else 0.0


def rr_a_10(pertinences):
    return next((1 / (i + 1) for i, p in enumerate(pertinences[:10]) if p), 0.0)


def scorer(modele, tokenizer, question, textes, longueur):
    import torch
    with torch.no_grad():
        entree = tokenizer([question] * len(textes), textes, truncation="only_second", max_length=longueur,
                           padding=True, return_tensors="pt")
        return modele(**entree).logits.view(-1).tolist()


def evaluer(chemin):
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    chemin = Path(chemin)
    if chemin.suffix == ".zip":
        cible = DOSSIER / "reranker_maintidoc"
        with zipfile.ZipFile(chemin) as z:
            z.extractall(cible)
        chemin = cible
    parametres = json.loads((chemin / "parametres.json").read_text(encoding="utf-8"))
    longueur = parametres["max_longueur"]
    questions = [json.loads(l) for l in CANDIDATS.read_text(encoding="utf-8").splitlines() if l.strip()]
    systemes = {"sans_reranker": None,
                "reranker_origine": (MODELE_ORIGINE, REVISION_ORIGINE),
                "reranker_adapte": (str(chemin / "modele"), None)}
    resultats = {}
    for nom, source in systemes.items():
        if source:
            tokenizer = AutoTokenizer.from_pretrained(source[0], revision=source[1])
            modele = AutoModelForSequenceClassification.from_pretrained(source[0], revision=source[1]).eval()
        ndcg, rr, rangs = [], [], {}
        for q in questions:
            pert = [c["pertinent"] for c in q["candidats"]]
            if source:
                scores = scorer(modele, tokenizer, q["question"], [c["texte"] for c in q["candidats"]], longueur)
                pert = [p for _, p in sorted(zip(scores, pert), key=lambda x: -x[0])]
            ndcg.append(ndcg_a_5(pert, q["nombre_pertinents"]))
            rr.append(rr_a_10(pert))
            rangs[q["id"]] = next((i for i, p in enumerate(pert, start=1) if p), None)
        resultats[nom] = {"questions": len(questions), "ndcg@5": round(sum(ndcg) / len(ndcg), 3),
                          "mrr@10": round(sum(rr) / len(rr), 3), "premier_pertinent": rangs}
        print(nom, resultats[nom], flush=True)
    resultats["absent_des_20"] = sum(not any(c["pertinent"] for c in q["candidats"]) for q in questions)
    (DOSSIER / "resultats.json").write_text(json.dumps(resultats, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["preparer"]:
        preparer()
    elif sys.argv[1:2] == ["evaluer"] and len(sys.argv) == 3:
        evaluer(sys.argv[2])
    else:
        print(__doc__)
