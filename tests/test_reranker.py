"""Contrôles automatiques du jeu de données du reranker (data/reranker/, livrable L2.3), sans base ni modèle.

Les passages sont relus dans data/reranker/passages.jsonl, copie des passages fictifs de la base écrite par
scripts/jeu_reranker.py (le même contrôle contre la base : uv run python scripts/jeu_reranker.py --controles).
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "scripts"))
import jeu_reranker as jeu  # noqa: E402

DOSSIER = RACINE / "data" / "reranker"
pytestmark = pytest.mark.skipif(not (DOSSIER / "entrainement.jsonl").exists(),
                                reason="jeu de données non généré")


@pytest.fixture(scope="module")
def jeu_donnees():
    exemples = [e for p in jeu.PARTIES for e in jeu.lire_jsonl(DOSSIER / f"{p}.jsonl")]
    tous = {}
    for p in jeu.lire_jsonl(DOSSIER / "passages.jsonl"):
        tous[p["element_id"]] = {**p, "norm": jeu.norm(p["texte"])}
    candidats = [c for p in ("validation", "test") for c in jeu.lire_jsonl(DOSSIER / f"candidats_{p}.jsonl")]
    return exemples, tous, jeu.separer(jeu.fiches()), candidats


def test_controles_sans_probleme(jeu_donnees):
    problemes, _ = jeu.controles(*jeu_donnees)
    assert problemes == []


def test_champs_demandes(jeu_donnees):
    for e in jeu_donnees[0]:
        for champ in ("id", "question", "passage_pertinent", "passage_negatif", "element_id", "document_id",
                      "famille", "type"):
            assert e[champ], (e["id"], champ)
        assert e["type"] in jeu.MODELES and e["famille"] in ("moteur", "pompe")


def test_passages_uniquement_fictifs(jeu_donnees):
    _, tous, _, _ = jeu_donnees
    assert len(tous) == 359
    assert all(jeu.FICTIF.match(p["source"]) for p in tous.values())


def test_chaque_passage_commence_par_sa_reference(jeu_donnees):
    exemples, tous, _, _ = jeu_donnees
    assert all(p["texte"].startswith(f"Reference: {p['reference']} | Version: ") for p in tous.values())
    for e in exemples:
        assert e["passage_pertinent"].startswith(f"Reference: {tous[e['element_id']]['reference']} | ")
        assert e["passage_negatif"].startswith(f"Reference: {tous[e['element_id_negatif']]['reference']} | ")
    depannage = [p for p in tous.values() if p["type"] == "depannage"]
    assert depannage and all(p["texte"].count("Reference: ") == 1 for p in tous.values())


def test_mtr205_v1_et_v2_dans_la_meme_partie(jeu_donnees):
    exemples = jeu_donnees[0]
    parties = {e["partie"] for e in exemples if e["document_id"].startswith("MTR205")}
    assert len(parties) == 1


def test_questions_protegees_hors_entrainement(jeu_donnees):
    protegees = jeu.questions_protegees()
    assert len(protegees) > 30
    for e in jeu_donnees[0]:
        if e["partie"] == "entrainement":
            assert not any(jeu.proche(e["question"], q) for q in protegees), e["question"]


def test_negatif_ne_contient_pas_la_reponse(jeu_donnees):
    exemples, tous, _, _ = jeu_donnees
    for e in exemples:
        fait = {"cle": e["cle"], "valeurs": e["valeurs"]}
        assert jeu.repond(tous[e["element_id"]], fait)
        assert not jeu.repond(tous[e["element_id_negatif"]], fait), e["id"]


def test_question_sans_equipement_tous_les_pertinents(jeu_donnees):
    exemples, tous, _, _ = jeu_donnees
    generales = [e for e in exemples if not e["nomme_equipement"]]
    assert generales
    for e in generales:
        attendus = {i for i, p in tous.items() if jeu.repond(p, {"cle": e["cle"], "valeurs": e["valeurs"]})
                    and p["famille"] == e["famille"]}
        assert attendus <= set(e["pertinents"]), e["id"]
        assert len({tous[i]["document_id"] for i in e["pertinents"]}) >= 2


def test_candidats_et_mesures(jeu_donnees):
    exemples, _, _, candidats = jeu_donnees
    assert all(len(c["candidats"]) == jeu.N_CANDIDATS for c in candidats)
    stats = json.loads((DOSSIER / "statistiques.json").read_text(encoding="utf-8"))
    for partie in ("validation", "test"):
        liste = [c for c in candidats if c["id"].startswith(partie[:3])]
        assert stats["classement_actuel"][partie] == jeu.mesures(liste)


def test_a_verifier_lisible_dans_excel():
    brut = (DOSSIER / "a_verifier.csv").read_bytes()
    assert brut.startswith(b"\xef\xbb\xbf")                         # BOM : Excel lit les accents
    lignes = list(csv.DictReader(brut.decode("utf-8-sig").splitlines(), delimiter=";"))
    assert len(lignes) == 100
    assert Counter(l["ok"] for l in lignes) == {"oui": 20, "": 80}
    types =Counter(l["type"] for l in lignes)
    assert len(types) == 7 and max(types.values()) - min(types.values()) <= 1
    assert {l["partie"] for l in lignes} == set(jeu.PARTIES)
    assert any("é" in l["question"] for l in lignes)


def test_passage_complet_une_seule_ligne_de_contexte():
    from rag.documents import passage_complet
    meta = {"source": "PMP304_v1.pdf", "reference": "PMP304", "version": 1, "famille": "pompe", "type": "depannage"}
    texte = passage_complet("Troubleshooting – symptom: Insufficient flow or pressure", meta)
    assert texte.startswith("Reference: PMP304 | Version: 1 | Equipment: pump PMP304 | Section: Troubleshooting\n")
    assert passage_complet(texte, meta) == texte
    figure = passage_complet("Figure 4-1 …", {**meta, "type": "image", "legende": "Figure 4-1 Control Panel"})
    assert figure.startswith("Reference: PMP304 | Version: 1 | Equipment: pump PMP304 | Section: Figure 4-1 Control Panel\n")


# ---------- Vérification des données (docs/jeu_de_donnees.md, « Vérification » et « Défaut connu ») ----------
CAS_VANNE = {"ent-0385", "ent-0386", "ent-0394", "ent-0395", "ent-0398", "ent-0417", "ent-0422", "ent-0424",
             "ent-0428", "val-0072", "val-0074", "tes-0071", "tes-0082"}
ETAPE_VANNE = "open the discharge valve slowly"


def test_defaut_connu_vanne_de_refoulement(jeu_donnees):
    """13 exemples sur 1 101 : le passage marqué pertinent contient la valeur du débit, mais pas l'étape demandée
    (pertinent par la règle « toutes les valeurs »). Le jeu n'est pas modifié : ce test fixe le défaut connu."""
    exemples = jeu_donnees[0]
    assert len(exemples) == 1101
    defaut = {e["id"] for e in exemples
              if e["type"] == "procédure" and ETAPE_VANNE in e["cle"]
              and not jeu.contient(jeu.norm(e["passage_pertinent"]), e["cle"])
              and e["valeurs"] and all(jeu.contient(jeu.norm(e["passage_pertinent"]), v) for v in e["valeurs"])}
    assert defaut == CAS_VANNE
    assert round(100 * len(defaut) / len(exemples), 1) == 1.2


# Les 20 exemples contrôlés à la main : colonne « ok » = « oui », saisie à la main (jamais par le code).
CONTROLES_A_LA_MAIN = {"ent-0083", "ent-0103", "ent-0365", "ent-0393", "ent-0414", "ent-0485", "ent-0540",
                       "ent-0558", "ent-0583", "ent-0725", "tes-0032", "tes-0043", "tes-0052", "tes-0132",
                       "tes-0145", "tes-0152", "val-0020", "val-0035", "val-0062", "val-0128"}


def test_echantillon_relu():
    """a_verifier.csv : 100 exemples sur les 7 types, dont ent-0422 (incorrect, un des 13 cas) et val-0062
    (douteux) ; aucun autre des 13 cas. 20 lignes « oui » (les 20 contrôlés à la main), 80 vides."""
    with open(DOSSIER / "a_verifier.csv", encoding="utf-8-sig", newline="") as f:
        lignes = list(csv.DictReader(f, delimiter=";"))
    ids = {l["id"] for l in lignes}
    assert len(lignes) == 100 and len({l["type"] for l in lignes}) == 7
    assert {"ent-0422", "val-0062"} <= ids
    assert ids & CAS_VANNE == {"ent-0422"}
    oui = [l for l in lignes if l["ok"].strip()]
    assert {l["id"] for l in oui} == CONTROLES_A_LA_MAIN and all(l["ok"] == "oui" for l in oui)
    assert len({l["type"] for l in oui}) == 7                     # répartis sur les 7 types
    assert "ent-0422" not in CONTROLES_A_LA_MAIN
    assert "val-0062" in CONTROLES_A_LA_MAIN                      # le douteux est compté parmi les 20 « oui »
