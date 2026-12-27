"""Rang du bon extrait pour chaque question de test, sans LLM (recherche seule).

Lancer :  uv run python scripts/rangs.py avant     (ou : apres)

La requête est la question française telle quelle, passée à rag.recherche.rechercher (tous les manuels :
profil responsable, qui voit tout), comme le ferait l'application sans la traduction par le LLM. Le « bon extrait » est le
premier résultat du bon manuel, à la bonne page, dont le texte contient la preuve relevée dans le PDF.
Les résultats sont ajoutés à docs/rangs.json sous la clé donnée (avant / apres).
"""
import json
import re
import sys
import time

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent))

from rag.config import RACINE                                           # noqa: E402
from rag.recherche import rechercher                                    # noqa: E402
from tests_questions import QUESTIONS, QUESTIONS_CONTROLE, QUESTIONS_CORPUS     # noqa: E402

FICHIER = RACINE / "docs" / "rangs.json"
K = 50
PROFIL = "responsable"          # voit tous les documents : le rang ne dépend pas des droits
F00637 = "f00637-frame-mounted-centrfugal-pump-iom.pdf"

# Preuve : (manuel, pages, motif cherché dans le texte de l'extrait), relevée dans les PDF
PREUVES = {
    1: [("MN403.pdf", [13], r"254-286\|1\.0")],
    2: [("MN403.pdf", [14], r"Seal Carrier should be greased every 6")],
    3: [("MN403.pdf", [9, 13], r"Maximum depth\s*is 30 ft")],
    4: [("MN408.pdf", [21], r"500 hours")],
    5: [("MN408.pdf", [9], r"Fan Cover Air")],
    6: [("MN414_0224.pdf", [11], r"210TY")],
    7: [(F00637, [30, 31], r"(?i)reprime|r[ée]-?amorc")],
    8: [(F00637, [6], r"FOUNDATION")],
    9: [("attention_is_all_you_need.pdf", [3], r"N\s*=\s*6")],
    "C1": [("MN403.pdf", [13], r"(?i)black pearl")],
    "C2": [("MN408.pdf", [21], r"Polyrex EM \(Exxon")],
    "C3": [("MN408.pdf", [5], r"Storage\s+temperatures of 10"), ("MN403.pdf", [7], r"Storage\s+temperatures of 10")],
    "C4": [("MN414_0224.pdf", [8], r"160 ft")],
    "C5": [(F00637, [22], r"\.\s*020")],
    "C6": [("attention_is_all_you_need.pdf", [5], r"h\s*=\s*8")],
    "N1": [("MN408.pdf", [25], r"Motor Over Heating"), ("MN403.pdf", [14], r"Motor Over Heating")],
}
# Corpus fictif : preuve tirée de data/corpus/fiches.json (voir tests_questions.questions_corpus)
PREUVES.update({q["id"]: [(q["source"], q["pages"], q["preuve"])] for q in QUESTIONS_CORPUS})


def rang(question, preuves):
    resultats = rechercher(question, k=K, profil=PROFIL, reclasser=False)
    for i, r in enumerate(resultats, start=1):
        for source, pages, motif in preuves:
            if r.get("source") == source and r.get("page") in pages and re.search(motif, r["texte"]):
                return i
    return None                                       # absent des K premiers


def main(cle):
    debut = time.time()
    lignes = []
    for q in QUESTIONS + QUESTIONS_CONTROLE + QUESTIONS_CORPUS:
        if q["id"] not in PREUVES:
            continue
        r = rang(q["question"], PREUVES[q["id"]])
        lignes.append({"id": q["id"], "rang": r})
        print(f"{q['id']:>3} : {r if r else f'> {K}'}", flush=True)
    donnees = json.loads(FICHIER.read_text(encoding="utf-8")) if FICHIER.exists() else {}
    donnees[cle] = {"date": time.strftime("%Y-%m-%d %H:%M"), "k": K, "rangs": lignes,
                    "duree_s": round(time.time() - debut, 1)}
    FICHIER.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "avant")
