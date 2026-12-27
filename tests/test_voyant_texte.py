"""Voyant ou code d'alarme demandé par écrit, sans photo (rag/photo.py, repondre_texte ; rag/agent.py).

Bug corrigé : « voyant orange clignotant » sur PMP310, posé en texte, répondait « Je ne trouve pas cette
information » alors que le tableau 4-1 donne la réponse. La question écrite suit maintenant la même recherche
exacte que la photo : ligne du manuel, traduction relue, source ; sans équipement nommé, le modèle est demandé.

Les attendus viennent de data/corpus/fiches.json (le contenu dont les PDF fictifs sont générés), pas des
réponses : chaque voyant et chaque code des 27 documents est demandé. Aucun modèle n'est appelé.
"""
import json
import re
from pathlib import Path

import pytest

from rag import modeles as _modeles

LLM_REEL = _modeles.llm
FICHES = json.loads((Path(__file__).parent.parent / "data" / "corpus" / "fiches.json").read_text(encoding="utf-8"))
DOCUMENTS = FICHES["documents"]
COULEUR_FR = {"Green": "vert", "Orange": "orange", "Red": "rouge"}
ETAT_FR = {"Steady": "fixe", "Flashing": "clignotant"}
GROUPE = {"moteur": "technicien_moteurs", "pompe": "technicien_pompes"}
AUTRE = {"moteur": "technicien_pompes", "pompe": "technicien_moteurs"}


def nom(fiche):
    """« MTR205 v2 » si la référence existe en plusieurs versions, sinon « PMP310 »."""
    plusieurs = sum(d["reference"] == fiche["reference"] for d in DOCUMENTS) > 1
    return f"{fiche['reference']} v{fiche['version']}" if plusieurs else fiche["reference"]


def document_id(fiche):
    return f"{fiche['reference']}_v{fiche['version']}"


def cites(r):
    return {s.get("source").rsplit(".", 1)[0] for s, _ in r["photo"]["citations"]}


@pytest.fixture(autouse=True)
def aucun_modele(monkeypatch):
    """Le sens d'un voyant n'est jamais rédigé par un modèle : tout appel échoue."""
    from rag import modeles

    def interdit(*a, **k):
        raise AssertionError("aucun modèle ne doit être appelé pour un voyant ou un code écrit")
    for nom_fonction in ("llm", "llm_vision", "embeddings_texte", "clip"):
        monkeypatch.setattr(modeles, nom_fonction, interdit)


@pytest.mark.parametrize("fiche", DOCUMENTS, ids=document_id)
def test_tous_les_voyants_et_codes_des_documents_fictifs(fiche):
    from rag.photo import repondre_texte, traduction_relue
    profil = GROUPE[fiche["famille"]]
    for v in fiche["voyants"]:
        question = f"Que signifie le voyant {COULEUR_FR[v['voyant']]} {ETAT_FR[v['etat']]} sur le {nom(fiche)} ?"
        r = repondre_texte(question, profil)
        assert r["photo"]["status"] == "answered", (question, r["reponse"])
        assert cites(r) == {document_id(fiche)}
        assert f"« {v['signification']} »" in r["reponse"] and traduction_relue(v["signification"]) in r["reponse"]
        assert f"[{nom(fiche)}, p. " in r["reponse"]                    # « [MTR205 v2, p. 2] »
        assert not any("décrit un voyant" in u for u in r["photo"]["uncertainties"])     # état conforme
    for a in fiche["alarmes"]:
        question = f"Le {nom(fiche)} affiche le code {a['code']}, que faire ?"
        r = repondre_texte(question, profil)
        assert r["photo"]["status"] == "answered", (question, r["reponse"])
        assert cites(r) == {document_id(fiche)}
        texte = " ".join(r["reponse"].split())
        assert " ".join(a["description"].split()) in texte and " ".join(a["action"].split()) in texte
        assert traduction_relue(a["description"]) in texte


@pytest.mark.parametrize("fiche", DOCUMENTS, ids=document_id)
def test_profil_sans_acces(fiche):
    """Manuel de l'autre groupe : la même réponse que pour un manuel qui n'existe pas, sans le nommer."""
    from rag.photo import PHRASE_VIDE, repondre_texte
    v = fiche["voyants"][1]
    r = repondre_texte(f"voyant {COULEUR_FR[v['voyant']]} {ETAT_FR[v['etat']]} sur {nom(fiche)}", AUTRE[fiche["famille"]])
    assert r["photo"]["status"] == "not_found" and r["reponse"] == PHRASE_VIDE and not r["sources"]
    assert fiche["reference"] not in " ".join([r["reponse"], *r["photo"]["observations"], *r["photo"]["uncertainties"]])


def test_le_bug_pmp310_voyant_orange_clignotant():
    from rag.photo import repondre_texte
    r = repondre_texte("voyant orange clignotant sur PMP310", "technicien_pompes")
    assert r["photo"]["status"] == "answered" and cites(r) == {"PMP310_v1"}
    assert "« Service interval reached: inspect seal and bearings »" in r["reponse"]
    assert "[PMP310, p. 2]" in r["reponse"] and "Je ne trouve pas" not in r["reponse"]


@pytest.mark.parametrize("question", ["voyant orange clignotant", "Que veut dire le voyant rouge fixe ?",
                                      "Que signifie le code P11 ?", "Le voyant vert est allumé"])
def test_sans_equipement_le_modele_est_demande(question):
    from rag.photo import MODELE, repondre_texte
    r = repondre_texte(question, "responsable")
    assert r["photo"]["status"] == "needs_clarification" and r["photo"]["clarification_question"] == MODELE
    assert not r["photo"]["citations"]


def test_etat_different_du_manuel_signale():
    from rag.photo import repondre_texte
    r = repondre_texte("voyant orange clignotant sur le MTR210", "technicien_moteurs")
    assert r["photo"]["status"] == "answered"
    assert any("le manuel MTR210 décrit un voyant orange fixe" in u for u in r["photo"]["uncertainties"])


@pytest.mark.parametrize("question", ["Quel est l'intervalle de graissage du MTR201 ?", "Comment aligner le moteur ?",
                                      "Quelle est la couleur du carter de la PMP301 ?"])
def test_autres_questions_laissees_a_l_agent(question):
    from rag.photo import repondre_texte
    assert repondre_texte(question, "responsable") is None


def test_tableau_des_codes_choisi_par_son_titre():
    """« Alarm Codes » est aussi dans la section du tableau 4-1 : seul « Table 4-2 Alarm Codes » est retenu."""
    from rag.photo import TITRE_CODES, TITRE_VOYANTS, tableaux
    codes, voyants = tableaux("responsable", TITRE_CODES), tableaux("responsable", TITRE_VOYANTS)
    assert len(codes) == len(voyants) == len(DOCUMENTS)
    assert not {c["element_id"] for c in codes} & {v["element_id"] for v in voyants}


# ---------- Par l'agent : avant tout modèle, puis précision dans la même conversation ----------
@pytest.fixture
def agent(monkeypatch):
    """L'agent crée son modèle (ChatOllama, sans l'appeler) ; le choix « code : voyant écrit » prouve qu'il n'a
    pas servi."""
    from rag import modeles
    from rag.agent import AgentMaintiDoc
    interdit = modeles.llm
    monkeypatch.setattr(modeles, "llm", LLM_REEL)
    a = AgentMaintiDoc()
    monkeypatch.setattr(modeles, "llm", interdit)
    return a


def test_agent_repond_sans_modele_et_reprend_la_precision(agent):
    from rag.sortie import structurer
    r = agent.demander("voyant orange clignotant sur PMP310", "v1", profil="technicien_pompes")
    assert r["type"] == "voyant" and r["choix"] == "code : voyant écrit (answered)"
    sortie = structurer(r)
    assert sortie.status == "answered" and [c.document_id for c in sortie.citations] == ["PMP310_v1"]
    assert sortie.versions.modeles == {}                           # aucun modèle
    r = agent.demander("Le voyant orange clignote, ça veut dire quoi ?", "v2", profil="technicien_pompes")
    assert r["photo"]["status"] == "needs_clarification" and agent.photo_en_attente("v2", "technicien_pompes")
    r = agent.demander("PMP303", "v2", profil="technicien_pompes")
    assert r["photo"]["status"] == "answered" and cites(r) == {"PMP303_v1"}
    assert re.search("Suction strainer clogged", r["reponse"])
    assert r["choix"] == "code : voyant écrit (answered) après précision"


def test_agent_profil_sans_acces(agent):
    r = agent.demander("voyant orange clignotant sur PMP310", "v3", profil="technicien_moteurs")
    assert r["photo"]["status"] == "not_found" and not r["sources"] and "PMP310" not in r["reponse"]


def test_affichage_ce_que_vous_indiquez(agent):
    from rag.affichage import reponse_html
    from rag.sortie import structurer
    r = agent.demander("Le MTR201 affiche E30, que faire ?", "v4", profil="technicien_moteurs")
    html = reponse_html({"question": "Le MTR201 affiche E30, que faire ?", **r, "sortie": structurer(r).model_dump()})
    assert "Ce que vous indiquez" in html and "Ce que je vois" not in html and "Insulation resistance" in html
