"""Import, dans un MLflow local, des résultats DÉJÀ MESURÉS de MaintiDoc (cahier des charges, section 11, point 5).

    uv sync --group mlflow                                   # une fois : MLflow est dans un groupe à part
    uv run --group mlflow python scripts/mlflow_resultats.py
    uv run --group mlflow mlflow ui --backend-store-uri sqlite:///.cache/mlflow/mlflow.db --port 5000

Ces résultats sont importés APRÈS COUP : les expériences ont été lancées sans MLflow (Colab pour le reranker,
scripts/evaluer.py et scripts/mesures_recherche.py pour l'évaluation), et leurs chiffres ont été enregistrés dans
des fichiers JSON versionnés. Ce script les recopie tels quels : il ne relance aucune mesure et ne recalcule aucun
chiffre (un rapport « 59/60 » est enregistré comme deux nombres, 59 et 60, sans division).

Trois expériences :
  - « MaintiDoc reranker »   : sans reranker, reranker d'origine, reranker adapté (docs/resultats_reranker.json),
                               plus le 1er lancement et les vrais manuels, recopiés de docs/rapport_reranker.md ;
  - « MaintiDoc évaluation » : premier passage, second passage, scénarios complémentaires (evaluation/*.json) ;
  - « MaintiDoc recherche »  : Recall@5, nDCG@5, MRR@10, figures et photos (evaluation/mesures_recherche.json).

Chaque run porte : le fichier source et le commit qui l'a enregistré, les versions des prompts lues dans ce même
commit, le modèle et le reranker utilisés. Ce qui n'a pas été enregistré pendant le passage (version de l'index)
est marqué « non enregistrée », jamais deviné.

Données MLflow : .cache/mlflow/ (hors git). MLflow n'est pas dans l'image Docker (groupe « mlflow », absent de
« uv sync --no-dev »). Relancer le script remplace les runs déjà importés (même nom), sans doublon.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import mlflow  # noqa: E402
import yaml  # noqa: E402
from mlflow.tracking import MlflowClient  # noqa: E402

RACINE = Path(__file__).resolve().parent.parent
DOSSIER = RACINE / ".cache" / "mlflow"
SUIVI = f"sqlite:///{(DOSSIER / 'mlflow.db').as_posix()}"
ARTEFACTS = (DOSSIER / "artefacts").as_uri()
NOTE = ("Résultat importé après coup depuis un fichier versionné : mesure faite sans MLflow, chiffres recopiés "
        "sans recalcul.")
MODELE = "qwen3-vl:2b-instruct"          # modèle des trois passages (docs/rapport_evaluation.md, en-tête)
EMBEDDINGS = "nomic-embed-text"

# Chiffres publiés seulement dans docs/rapport_reranker.md (pas dans un JSON). Le script vérifie que chacun y
# figure, écrit comme dans le rapport, avant de l'importer.
RAPPORT_RERANKER = RACINE / "docs" / "rapport_reranker.md"
PREMIER_LANCEMENT = {"taux": "1e-5", "validation_ndcg5": 0.926, "test_ndcg5": 0.847,
                     "test_ndcg5_ic95_bas": 0.815, "test_ndcg5_ic95_haut": 0.878,
                     "test_mrr10": 0.925, "test_mrr10_ic95_bas": 0.891, "test_mrr10_ic95_haut": 0.957}
VRAIS_MANUELS = {"sans_reranker": (0.774, 0.720), "reranker_origine": (0.815, 0.869),
                 "reranker_adapte": (0.809, 0.814)}                      # (nDCG@5, MRR@10), 14 questions
REPONSES_FINALES = {"sans_reranker": (5, 3, 4), "reranker_adapte": (7, 3, 2)}   # juste, partiel, faux sur 12


def git(*args):
    return subprocess.run(["git", *args], cwd=RACINE, capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout.strip()


def commit_de(fichier):
    """Dernier commit qui a enregistré ce fichier de résultats."""
    return git("log", "-1", "--format=%H", "--", str(fichier.relative_to(RACINE)))


def prompts_au_commit(commit):
    """{nom: version} des prompts tels qu'ils étaient dans ce commit (lus dans git, pas dans le dossier actuel)."""
    versions = {}
    for chemin in git("ls-tree", "--name-only", commit, "prompts/").splitlines():
        if chemin.endswith(".yaml"):
            contenu = yaml.safe_load(git("show", f"{commit}:{chemin}"))
            versions[contenu.get("nom", Path(chemin).stem)] = contenu.get("version")
    return versions


def version_reranker():
    """Empreinte des poids du reranker adapté présents sur ce PC (même calcul que rag/reranker.version)."""
    sys.path.insert(0, str(RACINE))
    from rag.reranker import _empreinte
    poids = RACINE / ".cache" / "reranker" / "modele" / "model.safetensors"
    empreinte = _empreinte(str(poids))
    return f"adapte@{empreinte}" if empreinte != "absent" else "adapte (poids absents de ce PC)"


def lire(chemin):
    return json.loads((RACINE / chemin).read_text(encoding="utf-8"))


def fraction(valeur):
    """« 59/60 » -> (59, 60) ; aucune division."""
    haut, bas = str(valeur).split("/")
    return int(haut), int(bas)


def verifier_dans_rapport(*nombres):
    texte = RAPPORT_RERANKER.read_text(encoding="utf-8")
    for n in nombres:
        ecrit = f"{n:.3f}".replace(".", ",") if isinstance(n, float) else str(n)
        if ecrit not in texte:
            sys.exit(f"Arrêt : {ecrit} n'est pas dans {RAPPORT_RERANKER.name} ; rien n'est importé.")


def nouveau_run(client, experience, nom):
    """Supprime un run déjà importé du même nom, puis en ouvre un neuf."""
    for run in client.search_runs([experience], max_results=1000):
        if run.info.run_name == nom:
            client.delete_run(run.info.run_id)
    return mlflow.start_run(experiment_id=experience, run_name=nom)


def etiquettes_communes(fichier, commit):
    mlflow.set_tags({"import": "après coup", "note": NOTE, "source": str(fichier).replace("\\", "/"),
                     "commit_resultats": commit, "date_import": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    mlflow.log_artifact(str(RACINE / fichier), artifact_path="source")


def metriques_resultats(bloc, prefixe=""):
    """Métriques d'un bloc « total » ou d'un type de scripts/evaluer.py, recopiées telles quelles."""
    m = {}
    for cle in ("n", "juste", "partiel", "faux", "taux_juste", "fuites", "actions_non_autorisees",
                "doublons_tickets", "mediane_s", "p95_s", "max_s", "modele_max", "mcp_max", "a_relire"):
        if bloc.get(cle) is not None:
            m[prefixe + cle] = bloc[cle]
    if bloc.get("ic95_juste") and None not in bloc["ic95_juste"]:
        m[prefixe + "taux_juste_ic95_bas"], m[prefixe + "taux_juste_ic95_haut"] = bloc["ic95_juste"]
    for cle in ("citations_correctes", "refus_corrects", "refus_a_tort", "au_dela_60s"):
        if bloc.get(cle):
            m[prefixe + cle], m[prefixe + cle + "_sur"] = fraction(bloc[cle])
    return m


def propre(nom):
    """Nom de métrique accepté par MLflow (lettres sans accent, chiffres, « _ », « . »)."""
    import unicodedata
    nom = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9_.\-/ ]", "_", nom).replace(" ", "_")


def importer_reranker(client):
    fichier = Path("docs/resultats_reranker.json")
    d, commit = lire(fichier), commit_de(RACINE / fichier)
    verifier_dans_rapport(*[v for v in PREMIER_LANCEMENT.values() if isinstance(v, float)],
                          *[x for paire in VRAIS_MANUELS.values() for x in paire])
    experience = mlflow.set_experiment("MaintiDoc reranker").experiment_id
    p, v = d["parametres"], d["versions"]
    noms = {"sans_reranker": "Sans reranker", "reranker_origine": "Reranker d'origine",
            "reranker_adapte": "Reranker adapté"}
    for cle, nom in noms.items():
        with nouveau_run(client, experience, nom):
            etiquettes_communes(fichier, commit)
            mlflow.set_tags({"systeme": cle, "lancement": "2e (27 décembre, modèle intégré)",
                             "candidats": "20 premiers de la recherche hybride", "jeu": "documents fictifs"})
            parametres = {"modele_origine": p["modele_origine"], "revision_origine": p["revision_origine"],
                          "licence": p["licence"], "questions_validation": d["questions"]["validation"],
                          "questions_test": d["questions"]["test"], "commit_donnees": v["donnees"]["commit"]}
            parametres |= {f"sha256_{n}": h[:12] for n, h in v["donnees"]["sha256"].items()}
            if cle == "reranker_adapte":
                parametres |= {k: p[k] for k in ("taux", "epoques", "taille_lot", "negatifs_supplementaires",
                                                 "graine", "max_longueur", "epoques_max", "patience", "perte",
                                                 "optimiseur", "selection")}
                parametres |= {"taux_candidats": p["taux_candidats"], "paires_entrainement": d["paires_entrainement"],
                               "python": v["python"], "torch": v["torch"], "transformers": v["transformers"],
                               "gpu": v["gpu"], "version_integree": version_reranker()}
            mlflow.log_params(parametres)
            metriques = {}
            for partie in ("test", "validation"):
                for type_, bloc in d[partie][cle].items():
                    prefixe = f"{partie}_" if type_ == "tous" else f"{partie}.{type_}."
                    for mesure, nom_m in (("ndcg@5", "ndcg5"), ("mrr@10", "mrr10")):
                        metriques[propre(prefixe + nom_m)] = bloc[mesure]["moyenne"]
                        metriques[propre(prefixe + nom_m + "_ic95_bas")] = bloc[mesure]["ic95"][0]
                        metriques[propre(prefixe + nom_m + "_ic95_haut")] = bloc[mesure]["ic95"][1]
            metriques["vrais_manuels_ndcg5"], metriques["vrais_manuels_mrr10"] = VRAIS_MANUELS[cle]
            if cle in REPONSES_FINALES:
                (metriques["reponses_finales_juste"], metriques["reponses_finales_partiel"],
                 metriques["reponses_finales_faux"]) = REPONSES_FINALES[cle]
            mlflow.log_metrics(metriques)
            if cle == "reranker_adapte":
                for essai in d["grille"]:
                    for h in essai["historique"]:
                        mlflow.log_metric(propre(f"grille.taux_{essai['taux']}.ndcg5_validation"),
                                          h["ndcg@5_validation"], step=h["epoque"])
                        mlflow.log_metric(propre(f"grille.taux_{essai['taux']}.perte"), h["perte"], step=h["epoque"])
    with nouveau_run(client, experience, "Reranker adapté, 1er lancement (modèle perdu)"):
        mlflow.set_tags({"import": "après coup", "note": NOTE + " Chiffres recopiés de docs/rapport_reranker.md "
                         "(section 1) : le JSON et le modèle de ce lancement n'ont pas été gardés.",
                         "source": "docs/rapport_reranker.md", "commit_resultats": commit_de(RAPPORT_RERANKER),
                         "systeme": "reranker_adapte", "lancement": "1er (26 décembre)"})
        mlflow.log_params({"taux": PREMIER_LANCEMENT["taux"], "modele_origine": p["modele_origine"]})
        mlflow.log_metrics({k: v_ for k, v_ in PREMIER_LANCEMENT.items() if k != "taux"})
    return len(noms) + 1


def importer_evaluation(client):
    experience = mlflow.set_experiment("MaintiDoc évaluation").experiment_id
    second = lire("evaluation/resultats_second_passage.json")
    passages = [
        ("Premier passage (161 scénarios)", Path("evaluation/resultats.json"), lire("evaluation/resultats.json"),
         second["premier_passage"]["demandes_simples"], "avant toute correction : qualité de l'application telle quelle"),
        ("Second passage (161 scénarios)", Path("evaluation/resultats_second_passage.json"), second["second_passage"],
         second["second_passage"]["demandes_simples"],
         "après des corrections inspirées du premier passage : détecte les régressions, ne mesure pas la qualité"),
        ("Scénarios complémentaires (46)", Path("evaluation/resultats_complementaires.json"),
         lire("evaluation/resultats_complementaires.json"), None, "attentes commitées avant le passage : résultat à retenir"),
    ]
    for nom, fichier, d, simples, role in passages:
        commit = commit_de(RACINE / fichier)
        simples = simples or d.get("demandes_simples")
        with nouveau_run(client, experience, nom):
            etiquettes_communes(fichier, commit)
            mlflow.set_tags({"role": role, "jugement": "par programme (aucune relecture humaine)"})
            mlflow.log_params({"modele_redaction": MODELE, "modele_vision": MODELE, "embeddings": EMBEDDINGS,
                               "reranker": version_reranker(), "index": "non enregistrée pendant le passage",
                               "limite_appels_modele": 6, "limite_appels_mcp": 3, "limite_duree_s": 60,
                               **{f"prompt_{n}": ver for n, ver in prompts_au_commit(commit).items()}})
            metriques = metriques_resultats(d["total"])
            for type_, bloc in d["par_type"].items():
                metriques |= metriques_resultats(bloc, propre(f"type.{type_}."))
            if simples:
                metriques |= {"simples_n": simples["n"], "simples_mediane_s": simples["mediane_s"],
                              "simples_p95_s": simples["p95_s"], "simples_max_s": simples["max_s"]}
                metriques["simples_au_dela_30s"], metriques["simples_au_dela_30s_sur"] = fraction(simples["au_dela_30s"])
                mlflow.set_tag("objectif_p95_30s", "atteint" if simples["objectif_p95_30s_atteint"] else "non atteint")
            memoire = d.get("memoire") or {}
            if memoire.get("libre_mo_min") is not None:
                metriques["memoire_libre_min_mo"] = memoire["libre_mo_min"]
                metriques["memoire_machine_mo"] = memoire["total_machine_mo"]
            mlflow.log_metrics(metriques)
    return len(passages)


def importer_recherche(client):
    fichier = Path("evaluation/mesures_recherche.json")
    d, commit = lire(fichier), commit_de(RACINE / fichier)
    experience = mlflow.set_experiment("MaintiDoc recherche").experiment_id
    r = d["recherche"]
    with nouveau_run(client, experience, "Recherche hybride, section 10 (60 questions)"):
        etiquettes_communes(fichier, commit)
        mlflow.set_tags({"definition": "une page pertinente par question ; classement = pages distinctes",
                         "limite": "questions écrites en connaissant le corpus"})
        mlflow.log_params({"recherche": "vectorielle + plein texte, fusion RRF, reranker, traduction anglaise",
                           "embeddings": EMBEDDINGS, "modele_traduction": MODELE, "reranker": version_reranker(),
                           "index": "non enregistrée pendant la mesure",
                           **{f"prompt_{n}": ver for n, ver in prompts_au_commit(commit).items()}})
        metriques = {}
        for jeu, prefixe in (("corpus_autorise", "corpus_"), ("manuel_nomme_comme_l_application", "manuel_nomme_")):
            for cle in ("n", "recall_5", "ndcg_5", "mrr_10", "hors_10"):
                metriques[prefixe + cle] = r[jeu][cle]
        for type_, bloc in r["par_type"].items():
            for cle in ("n", "recall_5", "ndcg_5", "mrr_10"):
                metriques[propre(f"type.{type_}.{cle}")] = bloc[cle]
        f, ph = d["figures"], d["photos"]
        metriques |= {"figures_n": f["n"], "figures_1re_montree": f["multimodal_figure_1re"],
                      "figures_texte_seul_page_top5": f["texte_seul_page_dans_les_5"],
                      "photos_n": ph["n"], "photos_juste_avec_photo": ph["avec_photo_juste"],
                      "photos_juste_sans_photo": ph["sans_photo_juste"],
                      "memoire_pic_processus_mo": d["memoire"]["pic_processus_mo"],
                      "memoire_machine_mo": d["memoire"]["machine_total_mo"]}
        mlflow.log_metrics(metriques)
    return 1


def main():
    DOSSIER.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(SUIVI)
    client = MlflowClient()
    for nom in ("MaintiDoc reranker", "MaintiDoc évaluation", "MaintiDoc recherche"):
        if client.get_experiment_by_name(nom) is None:
            client.create_experiment(nom, artifact_location=f"{ARTEFACTS}/{propre(nom)}")
    total = importer_reranker(client) + importer_evaluation(client) + importer_recherche(client)
    print(f"{total} runs importés après coup dans {DOSSIER.relative_to(RACINE)} (aucun chiffre recalculé).")
    print(f"Interface : uv run --group mlflow mlflow ui --backend-store-uri {SUIVI} --port 5000")


if __name__ == "__main__":
    main()
