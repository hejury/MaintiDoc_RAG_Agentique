"""Réponse qui recopie le manuel au lieu de répondre (capture 13) : blocs recopiés et séparateur de page retirés
par le code, sans toucher aux consignes du modèle ; les procédures en plusieurs étapes ne sont jamais coupées.

Les réponses viennent de vrais appels à l'agent (tests/donnees/reponses_reelles.json) ; leurs extraits sont relus
dans la base par leur element_id. Aucun appel au modèle ici.
"""
import json
import re
from pathlib import Path

import pytest
from sqlalchemy import text

from rag import config
from rag.affichage import reponse_html
from rag.agent import controler, mots_requete, sans_recopie
from rag.indexation import _moteur
from rag.recherche import _resultat

DONNEES = json.loads((Path(__file__).parent / "donnees" / "reponses_reelles.json").read_text(encoding="utf-8"))
ETAPE = re.compile(r"(?m)^\s*\d+[.)]\s")


def extraits(element_ids):
    with _moteur().connect() as connexion:
        lignes = {m["element_id"]: _resultat(t, m) for t, m in connexion.execute(text(
            f"SELECT text, metadata_ FROM data_{config.TABLE_CHUNKS} WHERE metadata_->>'element_id' = ANY(:e)"),
            {"e": element_ids})}
    assert set(lignes) == set(element_ids), "extrait absent de la base"
    return [lignes[e] for e in element_ids]


@pytest.mark.manuels_reels
def test_cas_reel_tableau_et_page_recopies():
    """Le modèle recopie la Table 2-1 de MN414 puis la page autour : il ne reste rien d'utile, la réponse devient
    la ligne 210TY du tableau, écrite par le code, avec sa source."""
    cas = DONNEES["recopie"]
    sources = extraits(cas["extraits"])
    reste, recopies = sans_recopie(cas["reponse"], sources)
    assert recopies and "Lubrication" not in reste and "|" not in reste
    reponse, direct, douteuses = controler(cas["reponse"], sources, mots_requete("oil quantity frame 210TY",
                                                                                 cas["question"]), cas["question"])
    assert reponse.startswith("D'après le tableau du manuel") and "[MN414, p. 11]" in reponse
    assert "**210TY**" in reponse and "**2.0**" in reponse and "**2.5**" in reponse
    assert not direct and not douteuses and "Baldor" not in reponse and len(reponse) < 200
    page = reponse_html({"question": cas["question"], "reponse": reponse, "sources": sources, "type": "valeur"})
    assert "Extrait du manuel" in page and "<td>210TY</td>" in page and "Lubrication" not in page


@pytest.mark.manuels_reels
@pytest.mark.parametrize("cas", DONNEES["procedures"], ids=lambda c: c["question"][:30])
def test_procedures_reelles_non_coupees(cas):
    sources = extraits(cas["extraits"])
    reste, recopies = sans_recopie(cas["reponse"], sources)
    assert reste == cas["reponse"].strip() and not recopies
    reponse = controler(cas["reponse"], sources, mots_requete(cas["question"]), cas["question"])[0]
    assert len(ETAPE.findall(reponse)) == len(ETAPE.findall(cas["reponse"])) >= 3


def test_procedure_recopiee_du_manuel_gardee():
    """Des étapes recopiées telles quelles restent : une procédure n'est pas une page recopiée."""
    source = {"source": "MTR207_v1.pdf", "page": 2, "type": "texte",
              "texte": "Installation\n1. Disconnect the power supply.\n2. Remove the terminal box cover.\n"
                       "3. Connect the cables as shown.\n4. Refit the cover and tighten the screws."}
    reponse = ("Voici les étapes [MTR207, p. 2] :\n1. Disconnect the power supply.\n2. Remove the terminal box cover.\n"
               "3. Connect the cables as shown.\n4. Refit the cover and tighten the screws.")
    assert sans_recopie(reponse, [source]) == (reponse, [])


def test_separateur_de_page():
    source = {"source": "MN403.pdf", "page": 13, "type": "texte", "texte": "AC Immersible Type"}
    for separateur in ("—", "---", "* * *", "\f"):
        reponse = f"La quantité d'huile est de 2,0 à 2,5 quarts [MN414, p. 11].\n{separateur}\nAC Immersible Type\n22 (6.1)"
        assert sans_recopie(reponse, [source])[0] == "La quantité d'huile est de 2,0 à 2,5 quarts [MN414, p. 11]."
    liste = "Vérifiez :\n- les fusibles ;\n- les câbles."                 # une liste à tirets n'est pas un séparateur
    assert sans_recopie(liste, [source])[0] == liste
    tableau = "Valeurs :\n|A|B|\n|---|---|\n|1|2|"                       # ni la séparation d'en-tête d'un tableau
    assert sans_recopie(tableau, [source])[0] == tableau


@pytest.mark.manuels_reels
def test_page_recopiee_sans_tableau_donne_l_extrait():
    sources = extraits([DONNEES["recopie"]["extraits"][0]])               # passage en texte de MN414, p. 11
    lignes = [l for l in sources[0]["texte"].split("\n") if len(l) > 30][:4]
    reponse, direct, _ = controler("\n".join(lignes), sources, {"lubricant"}, "Quel lubrifiant ?")
    assert direct and reponse.startswith("Extrait du manuel [MN414, p. 11]")


@pytest.mark.manuels_reels
def test_deux_lignes_recopiees_restent():
    """Moins de 3 lignes recopiées : une citation courte du manuel reste dans la réponse."""
    sources = extraits([DONNEES["recopie"]["extraits"][0]])
    lignes = [l for l in sources[0]["texte"].split("\n") if len(l) > 30][:2]
    reponse = "Le manuel indique :\n" + "\n".join(lignes)
    assert sans_recopie(reponse, sources) == (reponse, [])
