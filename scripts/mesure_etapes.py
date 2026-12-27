"""Temps de chaque étape d'une question, à travers le même graphe que l'API (rag/graphe.py → agent).

    uv run python scripts/mesure_etapes.py [--froid] [--sortie docs/mesures_etapes.json] "question" ["question" …]
    uv run python scripts/mesure_etapes.py --photo tests/photos/simulee_08_mtr201_voyants_seuls.jpg "question"

--froid : modèles Ollama déchargés avant la première question (comme au premier appel après le démarrage).
Mesure, sans rien changer au code mesuré : appels au modèle (durée, chargement, jetons lus et écrits, d'après
Ollama), recherches, reranker, embeddings, traduction de la question, pertinence, contrôles. État du graphe dans un
schéma à part (graphe_mesure), supprimé à la fin. Profil technicien pompes, sans serveur MCP (aucune de ces
questions ne demande d'historique).
"""
import argparse
import functools
import json
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

PILE, EVENEMENTS = [], []


def instrumenter(module, nom, etiquette=None):
    original = getattr(module, nom)
    if getattr(original, "_mesure", False):
        return

    @functools.wraps(original)
    def enveloppe(*args, **kwargs):
        PILE.append(etiquette or nom)
        debut = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            EVENEMENTS.append({"etape": etiquette or nom, "parent": PILE[-2] if len(PILE) > 1 else None,
                               "duree_s": round(time.perf_counter() - debut, 2)})
            PILE.pop()
    enveloppe._mesure = True
    setattr(module, nom, enveloppe)


def instrumenter_modele():
    """Chaque appel à Ollama : durée, et ce qu'Ollama en dit (chargement, jetons lus, jetons écrits)."""
    from langchain_ollama import ChatOllama
    original = ChatOllama._generate

    def generer(self, *args, **kwargs):
        debut = time.perf_counter()
        resultat = original(self, *args, **kwargs)
        g = resultat.generations[0]
        meta = {**(g.generation_info or {}), **(g.message.response_metadata or {})}
        EVENEMENTS.append({"etape": "modele", "parent": PILE[-1] if PILE else None,
                           "duree_s": round(time.perf_counter() - debut, 2),
                           "chargement_s": round((meta.get("load_duration") or 0) / 1e9, 2),
                           "lecture_s": round((meta.get("prompt_eval_duration") or 0) / 1e9, 2),
                           "ecriture_s": round((meta.get("eval_duration") or 0) / 1e9, 2),
                           "jetons_lus": meta.get("prompt_eval_count"), "jetons_ecrits": meta.get("eval_count")})
        return resultat
    ChatOllama._generate = generer


def installer():
    from llama_index.embeddings.ollama import OllamaEmbedding
    from rag import agent, graphe, photo, recherche, reranker
    instrumenter_modele()
    instrumenter(reranker, "reclasser", "reranker")
    instrumenter(OllamaEmbedding, "get_query_embedding", "embedding")
    for module in (agent, recherche, photo, graphe):
        if hasattr(module, "rechercher"):
            instrumenter(module, "rechercher", "recherche")
    instrumenter(agent, "requete_anglaise", "traduction de la question")
    instrumenter(agent, "pertinence", "pertinence")
    instrumenter(agent, "conflit_de_versions", "versions")
    instrumenter(agent, "_ambigu", "équipement ambigu")
    instrumenter(agent, "controler", "contrôles")
    instrumenter(agent, "ligne_de_tableau_directe", "valeur dans un tableau") if hasattr(agent, "ligne_de_tableau_directe") else None
    instrumenter(photo, "repondre_texte", "voyant écrit")
    from rag import modeles
    instrumenter(photo, "controler_image", "photo : contrôle de l'image")
    instrumenter(photo, "lire", "photo : OCR")
    instrumenter(photo, "decrire", "photo : modèle de vision")
    instrumenter(photo, "figures_clip", "photo : CLIP")
    instrumenter(photo, "repondre", "photo : décision et recherche")
    instrumenter(modeles, "decharger_ollama", "déchargement d'Ollama")
    instrumenter(agent.AgentMaintiDoc, "demander", "agent")


def resume(evenements, total):
    """Temps propre de chaque étape (sans ses sous-étapes) et détail des appels au modèle."""
    propre = {}
    for e in evenements:
        propre[e["etape"]] = propre.get(e["etape"], 0) + e["duree_s"]
        if e["parent"]:
            propre[e["parent"]] = propre.get(e["parent"], 0) - e["duree_s"]
    modele = [{k: v for k, v in e.items() if k != "etape"} for e in evenements if e["etape"] == "modele"]
    return {"total_s": round(total, 1), "temps_propre_s": {k: round(v, 1) for k, v in propre.items()},
            "appels_modele": modele}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--froid", action="store_true")
    parser.add_argument("--profil", default="technicien_pompes")
    parser.add_argument("--sortie")
    parser.add_argument("--photo", help="photo jointe à chaque question (chemin)")
    args = parser.parse_args()

    from rag import modeles
    from rag.graphe import Workflow, checkpointer_postgres
    installer()
    from rag.agent import AgentMaintiDoc
    saver = checkpointer_postgres("graphe_mesure")
    workflow = Workflow(saver)
    agent = AgentMaintiDoc()
    if args.froid:
        modeles.decharger_ollama()
    sortie = []
    try:
        for question in args.questions:
            EVENEMENTS.clear()
            debut = time.perf_counter()
            r = workflow.demander(question, "mesure", args.profil, "mesure", agent, chemin_photo=args.photo)
            total = time.perf_counter() - debut
            ligne = {"question": question, "photo": args.photo and Path(args.photo).name,
                     "statut_photo": (r.get("photo") or {}).get("status"),
                     "reponse": r.get("reponse"), "choix": r.get("choix"),
                     "type": r.get("type"), **resume(list(EVENEMENTS), total)}
            sortie.append(ligne)
            print(json.dumps(ligne, ensure_ascii=False, indent=1), flush=True)
    finally:
        saver.conn.close()
        from sqlalchemy import text
        from mcp_maintenance.base import moteur
        with moteur().begin() as c:
            c.execute(text("DROP SCHEMA IF EXISTS graphe_mesure CASCADE"))
    if args.sortie:
        Path(args.sortie).write_text(json.dumps(sortie, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
