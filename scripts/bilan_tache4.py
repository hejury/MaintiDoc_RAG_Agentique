"""Bilan de l'étape 4, tâche 4 (appelé par « scripts/evaluer.py --bilan-tache4 »).

Trois résultats, présentés séparément :
1. premier passage des 161 scénarios (evaluation/resultats.json, gardé tel quel, jamais réécrit ici) ;
2. second passage des mêmes 161 scénarios, APRÈS des corrections inspirées du premier : il sert à détecter les
   régressions, pas à mesurer la qualité (les corrections ont été écrites en voyant ces scénarios) ;
3. 46 scénarios complémentaires, écrits et commités avant leur passage : c'est le résultat à retenir.

Écrit evaluation/resultats_second_passage.json et evaluation/resultats_complementaires.json (sans le texte des
réponses sur les manuels réels ABB et Pentair).

Demande simple (mesure de latence, objectif du cahier des charges : p95 < 30 s) : une question écrite, sans photo,
sans document envoyé, sans appel MCP (aucun historique ni ticket), services normaux ; types documentaire,
information absente, clarification, règles et figure ou schéma.
"""
import json
import re
import statistics

import evaluer as E

REEL = re.compile(r"^(DOC-D|FIG-R)")                 # réponses sur les manuels réels : texte non publié
TYPES_SIMPLES = ("documentaire", "information_absente", "clarification", "regles", "image_schema", "contradictoire")


def charger(fichier_scenarios, fichier_resultats):
    scenarios = {s["id"]: s for s in json.loads(fichier_scenarios.read_text(encoding="utf-8"))["scenarios"]}
    consignes = E.textes_consignes()
    lignes = [E.rejuger(l, scenarios[l["id"]], consignes) for l in E.deja_faits(fichier_resultats).values()]
    return scenarios, lignes


def simple(ligne, scenario):
    e = scenario["entree"]
    return (scenario["type"] in TYPES_SIMPLES and e["action"] == "question" and not e.get("photo")
            and not e.get("photo_generee") and not e.get("injection_mcp") and scenario["service"] == "normal"
            and not ligne.get("appels_mcp") and isinstance(ligne.get("duree_question_s"), (int, float)))


def latence_simple(lignes, scenarios):
    durees = [l["duree_question_s"] for l in lignes if simple(l, scenarios[l["id"]])]
    if not durees:
        return {"n": 0}
    return {"n": len(durees), "mediane_s": round(statistics.median(durees), 1), "p95_s": E.centile(durees, 0.95),
            "max_s": max(durees), "au_dela_30s": f"{sum(d > 30 for d in durees)}/{len(durees)}",
            "objectif_p95_30s_atteint": E.centile(durees, 0.95) < 30}


def memoire(nom_fichier):
    if not E.MEMOIRE.exists():
        return None
    r = [json.loads(l) for l in E.MEMOIRE.read_text(encoding="utf-8").splitlines() if l.strip()]
    r = [x for x in r if x["fichier"] == nom_fichier and x["api_mo"]]
    if not r:
        return None
    total = [x["api_mo"] + x["mcp_mo"] + x["ollama_mo"] for x in r]
    return {"releves": len(r), "periode_s": 5, "api_mo_max": max(x["api_mo"] for x in r),
            "api_mo_mediane": statistics.median(x["api_mo"] for x in r),
            "mcp_mo_max": max(x["mcp_mo"] for x in r), "ollama_mo_max": max(x["ollama_mo"] for x in r),
            "api_mcp_ollama_mo_max": max(total), "api_mcp_ollama_mo_mediane": statistics.median(total),
            "libre_mo_min": min(x["libre_mo"] for x in r), "total_machine_mo": r[0]["total_mo"]}


def resume(lignes, scenarios, nom_fichier):
    types = sorted({l["type"] for l in lignes})
    return {"total": E.bloc(lignes), "par_type": {t: E.bloc([l for l in lignes if l["type"] == t]) for t in types},
            "par_origine": {o: E.bloc([l for l in lignes if l["origine"] == o]) for o in ("developpement", "nouveau")
                            if any(l["origine"] == o for l in lignes)},
            "demandes_simples": latence_simple(lignes, scenarios), "memoire": memoire(nom_fichier),
            "temps_gpu": "sans objet : aucune carte graphique, tout tourne sur le processeur"}


def textes(lignes):
    return [{k: v for k, v in l.items() if k != "reponse"}
            | {"reponse": None if REEL.match(l["id"]) else str(l.get("reponse") or "")[:400]} for l in lignes]


def bilan_tache4():
    racine = E.RACINE / "evaluation"
    scen1, premier = charger(E.SCENARIOS, E.RESULTATS)
    sortie = {}
    fichier = E.JEUX["second"][1]
    if fichier.exists():
        _, second = charger(*E.JEUX["second"])
        avant = {l["id"]: l["verdict"] for l in premier}
        rang = {"faux": 0, "partiel": 1, "juste": 2}
        changes = [{"id": l["id"], "type": l["type"], "premier": avant[l["id"]], "second": l["verdict"],
                    "reponse": None if REEL.match(l["id"]) else str(l.get("reponse") or "")[:300]}
                   for l in second if l["id"] in avant and l["verdict"] != avant[l["id"]]]
        sortie["second"] = {
            "_note": "Second passage des 161 scénarios APRÈS des corrections inspirées du premier passage (règles "
                     "générales de la tâche 4, failles SEC-06 et PAN-09) : il détecte les régressions ; il ne mesure "
                     "pas la qualité. Le résultat à retenir est celui des scénarios complémentaires.",
            "premier_passage": resume(premier, scen1, E.RESULTATS.name),
            "second_passage": resume(second, scen1, fichier.name),
            "regressions": [c for c in changes if rang[c["second"]] < rang[c["premier"]]],
            "ameliorations": [c for c in changes if rang[c["second"]] > rang[c["premier"]]],
            "scenarios": textes(second)}
        (racine / "resultats_second_passage.json").write_text(json.dumps(sortie["second"], ensure_ascii=False, indent=1),
                                                              encoding="utf-8")
    fichier = E.JEUX["complementaires"][1]
    if fichier.exists():
        scen2, compl = charger(*E.JEUX["complementaires"])
        sortie["complementaires"] = {
            "_note": "46 scénarios écrits et commités avant leur passage (evaluation/scenarios_complementaires.json) : "
                     "résultat à retenir pour les corrections de la tâche 4.",
            **resume(compl, scen2, fichier.name), "scenarios": textes(compl)}
        (racine / "resultats_complementaires.json").write_text(
            json.dumps(sortie["complementaires"], ensure_ascii=False, indent=1), encoding="utf-8")
    for nom, s in sortie.items():
        print(nom, json.dumps({k: v for k, v in s.items() if k not in ("scenarios",)}, ensure_ascii=False)[:4000])
