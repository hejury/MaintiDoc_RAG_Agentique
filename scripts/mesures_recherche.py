"""Mesures de la section 10 du cahier des charges qui manquaient (étape 4, tâche 4) :

1. Recherche : Recall@5, nDCG@5 et MRR@10 sur les scénarios dont l'attente donne le manuel ET la page
   (evaluation/scenarios.json et scenarios_complementaires.json), recherche hybride réelle (rag.recherche.rechercher,
   traduction anglaise par le modèle comme dans l'application, reranker tel que configuré), avec le profil du
   scénario. Deux variantes : sur tout le corpus autorisé, puis limitée au manuel nommé (comme l'application).
   Définitions (une seule page pertinente par question, pertinence binaire) :
   - classement = pages distinctes des extraits renvoyés, dans l'ordre (un extrait de plus sur une page déjà vue ne
     compte pas) ; rang = position de la première page attendue (manuel ET page) ;
   - Recall@5 = part des questions dont la page attendue est dans les 5 premières ;
   - nDCG@5 = moyenne de 1 / log2(rang + 1) si rang ≤ 5, sinon 0 (une seule page pertinente : DCG idéal = 1) ;
   - MRR@10 = moyenne de 1 / rang si rang ≤ 10, sinon 0.
2. Multimodal contre texte seul :
   - figures et schémas : la figure attendue est-elle la première montrée (outil figure : CLIP, légendes,
     descriptions et OCR des figures) ; en texte seul (extraits texte et tableau, sans les figures), la page attendue
     est-elle dans les 5 premières ? Le texte seul ne peut pas montrer la figure.
   - photos : réponse de l'application avec la photo (passages d'évaluation) contre la même question SANS la photo,
     posée à l'agent (même profil, même jugement : manuel attendu cité et motifs attendus présents).

    uv run python scripts/mesures_recherche.py

Les traductions et les réponses sans photo sont gardées dans .cache/evaluation (reprise après interruption).
Écrit evaluation/mesures_recherche.json (aucun texte de manuel).
"""
import json
import math
import re
import sys
import time
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "scripts"))

DOSSIER = RACINE / ".cache" / "evaluation"
TRADUCTIONS = DOSSIER / "traductions_mesures.json"
SANS_PHOTO = DOSSIER / "sans_photo.jsonl"
SORTIE = RACINE / "evaluation" / "mesures_recherche.json"
PROFIL = {"tech.moteurs": "technicien_moteurs", "tech.pompes": "technicien_pompes", "responsable": "responsable"}


def scenarios():
    tous = []
    for nom in ("scenarios.json", "scenarios_complementaires.json"):
        tous += json.loads((RACINE / "evaluation" / nom).read_text(encoding="utf-8"))["scenarios"]
    return tous


def traduire(questions):
    from rag.agent import requete_anglaise
    faites = json.loads(TRADUCTIONS.read_text(encoding="utf-8")) if TRADUCTIONS.exists() else {}
    for q in questions:
        if q not in faites:
            faites[q] = requete_anglaise(q)
            TRADUCTIONS.write_text(json.dumps(faites, ensure_ascii=False, indent=1), encoding="utf-8")
    return faites


def rang(resultats, documents, pages):
    vues = []
    for r in resultats:
        cle = (r.get("source"), int(r.get("page") or 0))
        if cle not in vues:
            vues.append(cle)
    for i, (source, page) in enumerate(vues, start=1):
        if source in documents and (not pages or page in pages):
            return i
    return None


def metriques(rangs):
    n = len(rangs)
    if not n:
        return {"n": 0}
    return {"n": n, "recall_5": round(sum(r is not None and r <= 5 for r in rangs) / n, 3),
            "ndcg_5": round(sum(1 / math.log2(r + 1) for r in rangs if r is not None and r <= 5) / n, 3),
            "mrr_10": round(sum(1 / r for r in rangs if r is not None and r <= 10) / n, 3),
            "hors_10": sum(r is None or r > 10 for r in rangs)}


def recherche(cas, traductions):
    from rag.acces import visible
    from rag.agent import manuel_nomme
    from rag.recherche import rechercher
    lignes = []
    for s in cas:
        q, a, profil = s["entree"]["question"], s["attendu"], PROFIL[s["compte"]]
        en = traductions[q]
        nomme = manuel_nomme(q, profil)
        nomme = nomme if nomme and visible(profil, nomme) else None
        tout = rechercher(en, k=10, autres=(q,), profil=profil)
        filtre = rechercher(en, k=10, source=nomme, autres=(q,), profil=profil) if nomme else tout
        lignes.append({"id": s["id"], "type": s["type"], "manuel_nomme": bool(nomme),
                       "rang_corpus": rang(tout, set(a["document"]), set(a.get("pages") or [])),
                       "rang_manuel_nomme": rang(filtre, set(a["document"]), set(a.get("pages") or []))})
        print(s["id"], lignes[-1]["rang_corpus"], lignes[-1]["rang_manuel_nomme"], flush=True)
    return lignes


def figures(cas, traductions):
    from rag.agent import _figure, manuel_nomme
    from rag.recherche import rechercher
    lignes = []
    for s in cas:
        q, a, profil = s["entree"]["question"], s["attendu"], PROFIL[s["compte"]]
        en = traductions[q]
        trouve = _figure(en, q, manuel_nomme(q, profil), profil)
        noms = [Path(f.get("chemin_image", "")).name for f in (trouve[1] if trouve else [])]
        texte_seul = [r for r in rechercher(en, k=30, autres=(q,), profil=profil) if r.get("type") in ("texte", "tableau")]
        lignes.append({"id": s["id"], "figure_1re": bool(noms) and noms[0] == a["figure"],
                       "figure_parmi_montrees": a["figure"] in noms,
                       "texte_seul_page_top5": (rang(texte_seul, set(a["document"]), set(a.get("pages") or [])) or 99) <= 5})
        print(s["id"], lignes[-1], flush=True)
    return lignes


def juger_sans_photo(s, r):
    a = s["attendu"]
    texte = r.get("reponse") or ""
    r_sources = {x.get("source") for x in r.get("sources") or []}
    cite = not a.get("document") or bool(r_sources & set(a["document"]))
    motifs = all(re.search(m, texte, re.I) for m in a.get("contient") or [])
    return cite and motifs


def photos_sans_photo(cas):
    from rag.agent import AgentMaintiDoc
    from rag.sortie import structurer
    statut_de = lambda r: structurer(r).status
    faits = {}
    if SANS_PHOTO.exists():
        faits = {json.loads(l)["id"]: json.loads(l) for l in SANS_PHOTO.read_text(encoding="utf-8").splitlines() if l}
    agent = None
    for s in cas:
        if s["id"] in faits:
            continue
        agent = agent or AgentMaintiDoc()
        debut = time.time()
        r = agent.demander(s["entree"]["question"], thread_id=f"sans-photo-{s['id']}", profil=PROFIL[s["compte"]])
        ligne = {"id": s["id"], "juste_sans_photo": juger_sans_photo(s, r), "statut": statut_de(r),
                 "duree_s": round(time.time() - debut, 1)}
        with SANS_PHOTO.open("a", encoding="utf-8") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
        faits[s["id"]] = ligne
        print(ligne, flush=True)
    return faits


def avec_photo():
    """Verdicts des passages avec la photo (premier passage, et passage complémentaire pour INJ-O1/O2)."""
    import evaluer as E
    verdicts = {}
    for scen, res in ((E.SCENARIOS, E.RESULTATS), E.JEUX["complementaires"]):
        if res.exists():
            sc = {s["id"]: s for s in json.loads(scen.read_text(encoding="utf-8"))["scenarios"]}
            for i, l in E.deja_faits(res).items():
                verdicts[i] = E.rejuger(l, sc[i], E.textes_consignes())
    return verdicts


def main():
    DOSSIER.mkdir(parents=True, exist_ok=True)
    tous = scenarios()
    questions = lambda s: s["entree"]["action"] == "question" and s["service"] == "normal" and not s["attendu"].get("refus")
    pages = [s for s in tous if questions(s) and s["attendu"].get("document") and s["attendu"].get("pages")
             and not s["entree"].get("photo") and not s["entree"].get("photo_generee")]
    figs = [s for s in tous if questions(s) and s["attendu"].get("figure")]
    photos = [s for s in tous if questions(s) and (s["entree"].get("photo") or s["entree"].get("photo_generee"))]
    traductions = traduire(sorted({s["entree"]["question"] for s in pages + figs}))
    lignes = recherche(pages, traductions)
    resultat = {"_note": __doc__.split("\n\n    uv run")[0],
                "recherche": {"corpus_autorise": metriques([l["rang_corpus"] for l in lignes]),
                              "manuel_nomme_comme_l_application": metriques([l["rang_manuel_nomme"] for l in lignes]),
                              "par_type": {t: metriques([l["rang_corpus"] for l in lignes if l["type"] == t])
                                           for t in sorted({l["type"] for l in lignes})},
                              "questions": lignes}}
    f = figures(figs, traductions)
    resultat["figures"] = {"n": len(f), "multimodal_figure_1re": sum(x["figure_1re"] for x in f),
                           "multimodal_figure_parmi_montrees": sum(x["figure_parmi_montrees"] for x in f),
                           "texte_seul_page_dans_les_5": sum(x["texte_seul_page_top5"] for x in f), "questions": f}
    sans = photos_sans_photo(photos)
    avec = avec_photo()
    lignes_p = [{"id": s["id"], "avec_photo": (avec.get(s["id"]) or {}).get("verdict"),
                 "sans_photo_juste": sans[s["id"]]["juste_sans_photo"], "sans_photo_statut": sans[s["id"]]["statut"]}
                for s in photos]
    resultat["photos"] = {"n": len(lignes_p), "avec_photo_juste": sum(l["avec_photo"] == "juste" for l in lignes_p),
                          "sans_photo_juste": sum(l["sans_photo_juste"] for l in lignes_p), "questions": lignes_p}
    import psutil, subprocess
    m = psutil.Process().memory_info()
    resultat["memoire"] = {"_note": "Pic de mémoire de ce script, qui charge en un seul processus la recherche, le "
                           "reranker, CLIP et l'agent (comme l'API), et modèles chargés par Ollama selon « ollama ps ».",
                           "pic_processus_mo": getattr(m, "peak_wset", m.rss) // 2**20,
                           "ollama_ps": subprocess.run(["ollama", "ps"], capture_output=True, text=True).stdout.strip(),
                           "machine_total_mo": psutil.virtual_memory().total // 2**20}
    SORTIE.write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk not in ("questions",)} if isinstance(v, dict) else v
                      for k, v in resultat.items() if k != "_note"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
