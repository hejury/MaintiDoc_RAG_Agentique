"""Comparer des modèles texte Ollama pour la rédaction des réponses, avec exactement les mêmes extraits.

Lancer :  uv run python scripts/comparer_modeles.py qwen3-vl:2b-instruct qwen2.5:3b qwen3:4b-instruct

1. Pour 6 questions de test, les extraits sont cherchés une seule fois (recherche hybride, glossaire, sans LLM) ;
   l'extrait de la page attendue y est ajouté s'il manque (on compare la rédaction, pas la recherche).
   Chaque modèle reçoit exactement le même prompt.
2. Chaque modèle est chargé seul (les autres sont déchargés) ; on mesure la durée de chaque réponse,
   la mémoire occupée par le modèle (API /api/ps d'Ollama) et la mémoire libre du PC.
3. Exactitude : verdict de tests_questions.py (valeur attendue, page citée, valeur absente des extraits ;
   une réponse qui se contredit est « partiel ») ; une réponse qui n'est pas en français est au mieux « partiel ».
Résultat : docs/comparaison_modeles.json.
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

import psutil
from langchain_ollama import ChatOllama

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rag import config, modeles                                          # noqa: E402
from rag.agent import CONSIGNE, _contexte, mots_requete                  # noqa: E402
from rag.garde_fou import verifier                                       # noqa: E402
from rag.glossaire import enrichir                                       # noqa: E402
from rag.recherche import rechercher                                     # noqa: E402
from rag.indexation import _moteur                                       # noqa: E402
from scripts.rangs import PREUVES                                        # noqa: E402
from sqlalchemy import text                                              # noqa: E402
from tests_questions import QUESTIONS, QUESTIONS_CONTROLE, QUESTIONS_NOUVELLES, verdict  # noqa: E402

IDS = [1, 3, 6, "C5", "N1", 10]       # table, valeur dans un long passage, unités, pouces, panne, hors sujet
FICHIER = config.RACINE / "docs" / "comparaison_modeles.json"


def preuve(source, pages, motif):
    """Passage de la page attendue qui contient la réponse, réduit à 900 caractères autour d'elle."""
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(f"SELECT text, metadata_ FROM data_{config.TABLE_CHUNKS} "
                                        "WHERE metadata_->>'source' = :s AND metadata_->>'type' <> 'depannage'"),
                                   {"s": source}).all()
    for texte, meta in lignes:
        if meta["page"] in pages and (m := re.search(motif, texte)):
            debut = max(0, m.start() - 300)
            return {**meta, "texte": texte[debut:debut + 900]}
    raise ValueError(f"preuve introuvable : {source} {pages} {motif}")


def memoire_modele(nom):
    """Mémoire occupée par le modèle chargé dans Ollama, en Go."""
    with urllib.request.urlopen(f"{config.OLLAMA_URL}/api/ps", timeout=10) as r:
        for m in json.load(r)["models"]:
            if m["name"].startswith(nom) or m["model"].startswith(nom):
                return round(m["size"] / 1e9, 2)
    return None


def decharger(nom):
    requete = urllib.request.Request(f"{config.OLLAMA_URL}/api/generate", method="POST",
                                     data=json.dumps({"model": nom, "keep_alive": 0}).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(requete, timeout=60).read()
    except OSError:
        pass


def main(noms):
    questions = {q["id"]: q for q in QUESTIONS + QUESTIONS_CONTROLE + QUESTIONS_NOUVELLES}
    prompts = {}
    for i in IDS:                                     # mêmes extraits pour tous les modèles
        q = questions[i]
        sources = rechercher(enrichir(q["question"]), k=4, autres=(q["question"],), profil="responsable")
        sources = [s for s in sources if s["type"] != "depannage"]
        if i in PREUVES:                              # passage qui contient la réponse (relevé dans les PDF)
            source, pages, motif = PREUVES[i][0]
            passage = preuve(source, pages, motif)
            sources = [passage] + [s for s in sources if (s["source"], s["page"]) != (source, passage["page"])][:3]
        contexte = _contexte(sources, mots_requete(q["question"]), 900)
        prompts[i] = (f"{CONSIGNE}\n\nExtraits :\n{contexte}\n\nQuestion : {q['question']}", sources)
    modeles.decharger_ollama()

    resultats = {"date": time.strftime("%Y-%m-%d %H:%M"), "questions": [str(i) for i in IDS], "modeles": []}
    for nom in noms:
        for autre in noms + [config.LLM, config.EMBED]:
            decharger(autre)
        llm = ChatOllama(model=nom, base_url=config.OLLAMA_URL, temperature=0, num_ctx=4096, num_predict=500,
                         repeat_penalty=1.15)
        debut = time.time()
        llm.invoke("Réponds OK.")                     # chargement du modèle, mesuré à part
        chargement = round(time.time() - debut, 1)
        ram_modele, libre_min = memoire_modele(nom), psutil.virtual_memory().available
        lignes = []
        for i in IDS:
            prompt, sources = prompts[i]
            debut = time.time()
            reponse = llm.invoke(prompt).content
            duree = round(time.time() - debut, 1)
            libre_min = min(libre_min, psutil.virtual_memory().available)
            douteuses = verifier(reponse, sources)
            v = verdict(questions[i], reponse, sources, [], douteuses)
            francais = bool(re.search(r"\b(le|la|les|est|faut|de|du|des|une?)\b", reponse.lower()))
            if v == "juste" and not francais:
                v = "partiel"
            lignes.append({"id": str(i), "verdict": v, "duree_s": duree, "francais": francais,
                           "extraits": [f"{s['source']} p. {s['page']} ({s['type']})" for s in sources],
                           "valeurs_non_verifiees": douteuses,
                           "reponse": reponse})
            print(f"{nom} | {i} | {v} | {duree} s | {reponse[:150]!r}", flush=True)
        resultats["modeles"].append({
            "modele": nom, "chargement_s": chargement, "ram_modele_go": ram_modele,
            "ram_libre_min_go": round(libre_min / 1e9, 2),
            "justes": sum(l["verdict"] == "juste" for l in lignes),
            "partiels": sum(l["verdict"] == "partiel" for l in lignes),
            "duree_moyenne_s": round(sum(l["duree_s"] for l in lignes) / len(lignes), 1),
            "reponses": lignes})
        FICHIER.write_text(json.dumps(resultats, ensure_ascii=False, indent=2), encoding="utf-8")
        decharger(nom)
    for m in resultats["modeles"]:
        print(m["modele"], m["justes"], "justes", m["partiels"], "partiels", m["duree_moyenne_s"], "s",
              m["ram_modele_go"], "Go")


if __name__ == "__main__":
    main(sys.argv[1:] or [config.LLM, "qwen2.5:3b", "qwen3:4b-instruct"])
