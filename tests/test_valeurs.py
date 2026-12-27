"""Valeur d'un paramètre lue directement dans un tableau du manuel nommé (rag/valeurs.py), et extrait affiché qui
doit contenir la valeur citée (rag/affichage.py), dans Streamlit comme dans Telegram.

Aucun modèle n'est appelé : la base PGVector suffit. Les manuels MTR/PMP sont fictifs ; pour les manuels réels,
seuls des cas sans réponse sont testés (aucun texte de manuel réel dans le dépôt)."""
import re

import pytest

from rag import modeles as _modeles

LLM_REEL = _modeles.llm


@pytest.fixture(autouse=True)
def aucun_modele(monkeypatch):
    """La ligne de tableau est écrite par le code : tout appel à un modèle échoue."""
    from rag import modeles

    def interdit(*a, **k):
        raise AssertionError("aucun modèle ne doit être appelé pour une valeur lue dans un tableau")
    for nom_fonction in ("llm", "llm_vision", "embeddings_texte", "clip", "embedding_requete"):
        monkeypatch.setattr(modeles, nom_fonction, interdit)


def lire(question, profil):
    from rag.agent import manuel_nomme
    from rag.valeurs import valeur_de_tableau
    source = manuel_nomme(question, profil)
    return source and valeur_de_tableau(question, source, profil)


# ---------- Une seule ligne, une seule valeur : réponse directe ----------
@pytest.mark.parametrize("question, profil, etiquette, valeur, cite", [
    ("Quelle est la pression maximale de la pompe PMP301 ?", "technicien_pompes",
     "Maximum operating pressure", "10 bar", "[PMP301, p. 1]"),
    ("Quelle est la température maximale du fluide de la pompe PMP301 ?", "technicien_pompes",
     "Maximum fluid temperature", "90 °C", "[PMP301, p. 1]"),
    ("Quelle est la température maximale du fluide de la pompe PMP303 ?", "technicien_pompes",
     "Maximum fluid temperature", "110 °C", "[PMP303, p. 1]"),
    ("Quelle est la pression maximale de la pompe PMP305 ?", "technicien_pompes",
     "Maximum operating pressure", "16 bar", "[PMP305, p. 1]"),
    ("Quel est le débit nominal de la pompe PMP302 ?", "technicien_pompes", "Nominal flow", "10 m3/h", "[PMP302, p. 1]"),
    ("Quel est le NPSH requis de la pompe PMP304 ?", "technicien_pompes", "NPSH required", "2.4 m", "[PMP304, p. 1]"),
    ("Quelle est la vitesse nominale du moteur MTR202 ?", "technicien_moteurs", "Rated speed", "1440 rpm",
     "[MTR202, p. 1]"),
    ("Quelle est la puissance nominale du moteur MTR204 ?", "technicien_moteurs", "Rated power", "4.0 kW",
     "[MTR204, p. 1]"),
    ("Quelle est la quantité de graisse par roulement du moteur MTR201 ?", "technicien_moteurs",
     "Grease quantity per bearing", "5 g", "[MTR201, p. 1]"),
    ("Quelle est la pression maximale de la pompe PMP301 ?", "responsable",
     "Maximum operating pressure", "10 bar", "[PMP301, p. 1]"),
])
def test_ligne_unique(question, profil, etiquette, valeur, cite):
    r = lire(question, profil)
    assert r, question
    assert f"« {etiquette} »" in r["reponse"] and f"**{valeur}**" in r["reponse"] and r["reponse"].endswith(cite)


@pytest.mark.parametrize("question, profil, attendu", [
    ("Quelle est la température maximale du fluide de la pompe PMP301 ?", "technicien_pompes",
     "Température maximale du fluide : **90 °C** (manuel : « Maximum fluid temperature ») [PMP301, p. 1]"),
    ("Quelle est la vitesse nominale du moteur MTR202 ?", "technicien_moteurs",
     "Vitesse nominale : **1440 rpm** (manuel : « Rated speed ») [MTR202, p. 1]"),
    # « operating » n'est pas dans la question : pas de traduction sûre, le terme du manuel est gardé
    ("Quelle est la pression maximale de la pompe PMP301 ?", "technicien_pompes",
     "« Maximum operating pressure » (terme du manuel) : **10 bar** [PMP301, p. 1]"),
])
def test_phrase_en_francais(question, profil, attendu):
    assert lire(question, profil)["reponse"] == attendu


# ---------- Plusieurs lignes ou conditions, mot inconnu, paramètre absent : pas de choix par le code ----------
@pytest.mark.parametrize("question, profil", [
    ("Quel est le débit de la pompe PMP302 ?", "technicien_pompes"),                 # nominal ou minimal
    ("Quelle est la tension nominale du moteur MTR201 ?", "technicien_moteurs"),      # 230 V triangle / 400 V étoile
    ("Quelle est la pression d'essai de la pompe PMP301 ?", "technicien_pompes"),     # « essai » inconnu
    ("Quel est le rendement de la pompe PMP301 ?", "technicien_pompes"),             # absent du tableau
    ("Quelle est la température maximale du moteur MN408 ?", "responsable"),          # manuel réel : aucune ligne
    ("Quel est le poids du moteur MN408 ?", "responsable"),
    ("Quelle est la puissance nominale du moteur MTR205 ?", "technicien_moteurs"),    # deux versions : laquelle ?
])
def test_pas_de_reponse_directe(question, profil):
    assert not lire(question, profil)


def test_plusieurs_lignes_ne_sont_pas_departagees():
    from rag.valeurs import candidates
    lignes = candidates("Quel est le débit de la pompe PMP302 ?", "PMP302_v1.pdf", "technicien_pompes")
    assert {l[0] for _, _, l in lignes} == {"Nominal flow", "Minimum continuous flow"}


def test_acces_filtre_en_sql():
    """Le manuel d'un autre groupe n'est ni nommé ni lu : la condition d'accès est dans la requête."""
    from rag.valeurs import candidates, tableaux
    question = "Quelle est la pression maximale de la pompe PMP301 ?"
    assert not lire(question, "technicien_moteurs") and not lire(question, None)
    assert tableaux("PMP301_v1.pdf", "technicien_moteurs") == [] and tableaux("PMP301_v1.pdf", None) == []
    assert candidates(question, "PMP301_v1.pdf", "technicien_moteurs") == []


def test_mots_du_parametre():
    from rag.glossaire import mots_du_parametre
    assert mots_du_parametre("Quelle est la pression maximale de la pompe PMP301 ?")
    assert mots_du_parametre("Quelle est la pression d'essai de la pompe PMP301 ?") == []
    assert mots_du_parametre("Comment remplacer la garniture de la pompe PMP301 ?") == []


# ---------- Par l'agent : avant tout modèle, sortie structurée sans modèle ----------
@pytest.fixture
def agent(monkeypatch):
    from rag import modeles
    from rag.agent import AgentMaintiDoc
    interdit = modeles.llm
    monkeypatch.setattr(modeles, "llm", LLM_REEL)
    a = AgentMaintiDoc()
    monkeypatch.setattr(modeles, "llm", interdit)
    return a


def test_agent_repond_par_la_ligne_sans_modele(agent):
    from rag.affichage import reponse_html
    from rag.sortie import structurer
    from bot_telegram.formatage import depuis_html
    question = "Quelle est la température maximale du fluide de la pompe PMP301 ?"
    r = agent.demander(question, "t1", profil="technicien_pompes")
    assert r["choix"] == "code : ligne de tableau" and r["sans_modele"] and r["duree_redaction"] == 0.0
    sortie = structurer(r)
    assert sortie.status == "answered" and [c.document_id for c in sortie.citations] == ["PMP301_v1"]
    assert sortie.versions.modeles == {}
    html = reponse_html({"question": question, **r, "sortie": sortie.model_dump()})
    extrait = html.split("Extrait du manuel", 1)[1]
    assert "Table 2-1 Technical Data" in extrait and "Maximum fluid temperature" in extrait and "90 °C" in extrait
    assert "Maximum operating pressure" not in extrait                        # seulement la ligne utile
    assert "pas vérifiée" not in html
    telegram = depuis_html(html)                                              # même contenu dans Telegram
    assert "90 °C" in telegram and "Maximum fluid temperature" in telegram


# ---------- Extrait affiché : il contient la valeur citée, sinon elle n'est pas présentée comme vérifiée ----------
def _sources_pmp301():
    from rag.valeurs import tableaux
    tableau = next(s for s in tableaux("PMP301_v1.pdf", "technicien_pompes") if "Technical Data" in s["texte"])
    debut = ("Section 1 General. This manual covers installation, operation and maintenance of the pump. "
             "Read all safety instructions before any work. ") * 6
    texte = {**tableau, "type": "texte", "texte": debut + "Do not exceed the maximum fluid temperature of 90 °C."}
    return texte, tableau


def test_extrait_texte_contient_la_valeur():
    from rag.affichage import reponse_html
    texte, _ = _sources_pmp301()
    question = "Quelle est la température maximale du fluide de la pompe PMP301 ?"
    html = reponse_html({"question": question, "reponse": "La température maximale du fluide est 90 °C. "
                         "[PMP301, p. 1]", "sources": [texte], "type": "valeur"})
    extrait = html.split("Extrait du manuel", 1)[1]
    assert "<mark>90</mark> °C" in extrait and "pas vérifiée" not in html


def test_extrait_pris_dans_un_autre_passage_qui_montre_la_valeur():
    from rag.affichage import reponse_html
    texte, tableau = _sources_pmp301()
    texte = {**texte, "texte": texte["texte"].replace("90 °C", "the value of Table 2-1")}
    question = "Quelle est la température maximale du fluide de la pompe PMP301 ?"
    html = reponse_html({"question": question, "reponse": "La température maximale du fluide est 90 °C. "
                         "[PMP301, p. 1]", "sources": [texte, tableau], "type": "valeur"})
    extrait = html.split("Extrait du manuel", 1)[1].split("Autres passages", 1)[0]
    assert "Maximum fluid temperature" in extrait and "90 °C" in extrait and "Nominal head" not in extrait
    assert "pas vérifiée" not in html


def test_valeur_absente_de_l_extrait_non_verifiee():
    from rag.affichage import reponse_html
    from bot_telegram.formatage import depuis_html
    texte, _ = _sources_pmp301()
    texte = {**texte, "texte": texte["texte"].replace("90 °C", "the rated value")}
    html = reponse_html({"question": "Quelle est la température maximale du fluide de la pompe PMP301 ?",
                         "reponse": "La température maximale du fluide est 95 °C. [PMP301, p. 1]",
                         "sources": [texte], "type": "valeur"})
    assert "n'est pas vérifiée" in html and "vérifiez la valeur" not in html
    assert "n'est pas vérifiée" in depuis_html(html)


def test_titre_de_tableau_retire_de_la_reponse():
    from rag.affichage import sans_titre_final
    from rag.agent import controler
    _, tableau = _sources_pmp301()
    reponse = "La pression maximale de la pompe PMP301 est 10 bar. [PMP301, p. 1] Table 2-1 Technical Data"
    assert sans_titre_final(reponse) == "La pression maximale de la pompe PMP301 est 10 bar. [PMP301, p. 1]"
    assert sans_titre_final("10 bar.\nFigure 3 Pump view") == "10 bar."
    assert sans_titre_final("Voir Table 2-1 pour le détail. [PMP301, p. 1]").endswith("[PMP301, p. 1]")
    texte, *_ = controler(reponse, [tableau], ["pressure"], "Quelle est la pression maximale de la pompe PMP301 ?")
    assert "10 bar" in texte and not re.search(r"Table 2-1\s*$", texte)
