"""Règles générales sur les valeurs (rag/regles.py, rag/agent.py, rag/graphe.py), ajoutées après le premier passage
d'évaluation (docs/rapport_evaluation.md). Aucun appel au modèle : les extraits sont écrits ici, la base sert à la
racinisation (to_tsvector) et à la liste des manuels.
"""
from rag.agent import PHRASE_VIDE, controler, regle_modele_nomme
from rag.graphe import annoncer_historique
from rag.regles import (extrait_pertinent, modele_a_preciser, parametre_demande, references_nommees,
                        valeurs_sans_parametre)

TABLEAU = {"source": "PMP313_v1.pdf", "page": 1, "type": "tableau", "texte":
           "Table 2-1 Technical Data\n\n|Parameter|Value|\n|---|---|\n|Nominal flow|125 m3/h|\n|Speed|1470 rpm|\n"
           "|Motor power|22 kW|\n|Maximum operating pressure|16 bar|\n|Impeller diameter|275 mm|\n"
           "|Bearing oil change interval|3000 operating hours|\n|Bearing housing oil volume|1.5 L|"}
AUTRE = {"source": "PMP303_v1.pdf", "page": 1, "type": "tableau",
         "texte": "|Parameter|Value|\n|---|---|\n|Motor power|3.0 kW|"}
BRIDE = "Quel est le diamètre de la bride d'aspiration de la pompe PMP313 ?"


# ---------- Règle 1 : la valeur et le paramètre demandé dans la même ligne ----------
def test_valeur_d_un_autre_parametre_refusee():
    assert valeurs_sans_parametre("Le diamètre est de 275 mm [PMP313, p. 1]", [TABLEAU], BRIDE) == ["275 mm"]
    reponse, direct, _ = controler("Le diamètre de la bride d'aspiration est de **275 mm**. [PMP313, p. 1]",
                                   [TABLEAU], ["diameter", "flange", "suction"], BRIDE)
    assert reponse == PHRASE_VIDE and not direct


def test_bonnes_valeurs_gardees():
    cas = [("Quel est le diamètre de roue de la pompe PMP313 ?", "275 mm"),
           ("Quelle est la pression maximale de service de la pompe PMP313 ?", "16 bar"),
           ("Quelle est la vitesse de la pompe PMP313 ?", "1470 tr/min"),
           ("Quel est l'intervalle de vidange d'huile des paliers de PMP313 ?", "3000 heures"),
           ("Quel est le volume d'huile du palier de PMP313 ?", "1,5 L")]
    for question, valeur in cas:
        assert valeurs_sans_parametre(f"{valeur} [PMP313, p. 1]", [TABLEAU], question) == [], question
        reponse, _, _ = controler(f"La valeur est {valeur} [PMP313, p. 1].", [TABLEAU], [], question)
        assert reponse != PHRASE_VIDE, question


def test_une_bonne_valeur_suffit():
    """Une valeur voisine du même tableau (vérifiée par le garde-fou) ne fait pas refuser la bonne réponse."""
    assert valeurs_sans_parametre("16 bar à 1470 tr/min [PMP313, p. 1]", [TABLEAU],
                                  "Quelle est la pression maximale de la pompe PMP313 ?") == []


def test_sans_parametre_connu_regle_non_appliquee():
    assert parametre_demande("Que faut-il savoir sur la PMP313 ?") == []
    assert valeurs_sans_parametre("275 mm", [TABLEAU], "Que faut-il savoir sur la PMP313 ?") == []


def test_extrait_de_repli_hors_parametre_remplace():
    """Le passage du manuel montré à la place d'une rédaction non vérifiée doit lui aussi parler du paramètre."""
    entete = "MTR209 Three-Phase Induction Motor - Installation and Maintenance. Version 1, 2024."
    assert not extrait_pertinent(entete, "Quel est le rendement du moteur MTR209 à 50 % de charge ?")
    assert extrait_pertinent(TABLEAU["texte"], "Quelle est la vitesse de la pompe PMP313 ?")


# ---------- Règle 2 : seules les sources du modèle nommé justifient la réponse ----------
def test_references_reconnues():
    assert references_nommees("moteur mtr203, MN403, f00637 et MTR999") == {"MTR203", "MN403", "F00637", "MTR999"}
    assert references_nommees("roulement NU210, carcasse 210TY, POMPE-003, IP55") == set()


def test_valeur_d_un_autre_modele_refusee():
    r = {"reponse": "La puissance nominale du moteur MTR203 est de 3,0 kW [PMP303, p. 1].", "sources": [AUTRE],
         "type": "valeur"}
    nouveau, choix = regle_modele_nomme("Quelle est la puissance nominale du moteur MTR203 ?", r, "agent")
    assert nouveau["reponse"] == PHRASE_VIDE and nouveau["sources"] == [] and "modèle nommé" in choix


def test_source_du_modele_nomme_gardee():
    r = {"reponse": "La puissance du moteur est 22 kW [PMP313, p. 1].", "sources": [TABLEAU], "type": "valeur"}
    assert regle_modele_nomme("Quelle est la puissance du moteur de la pompe PMP313 ?", r)[0] is r
    assert regle_modele_nomme("Quelle est la puissance du moteur de la pompe ?", r)[0] is r     # aucun modèle nommé


# ---------- Règle 3 : caractéristique propre au modèle, demandée sans modèle ----------
def test_puissance_sans_modele_demande_le_modele():
    assert len(modele_a_preciser("Quelle est la puissance nominale du moteur ?", None, "technicien_moteurs")) >= 2
    assert len(modele_a_preciser("Quel est le débit de la pompe ?", None, "technicien_pompes")) >= 2


def test_modele_ou_manuel_donne_pas_de_question():
    assert modele_a_preciser("Quelle est la puissance nominale du moteur MTR203 ?", None, "technicien_moteurs") == []
    assert modele_a_preciser("Quelle tension pour le moteur 210TY ?", None, "technicien_moteurs") == []
    assert modele_a_preciser("Quelle est la puissance nominale ?", "MTR203_v1.pdf", "technicien_moteurs") == []
    assert modele_a_preciser("Quel est l'intervalle de regraissage ?", None, "technicien_moteurs") == []


# ---------- Règle 4 : historique ou ticket obtenu, réponse qui ne commence pas par « Je ne trouve pas » ----------
def _final(question_doc, **h):
    historique = {"equipment_id": "MOTEUR-005", "statut": "ok", "interventions": [{"date_intervention": "2026-11-02"}],
                  "tickets_ouverts": None, **h}
    return {"historique": historique, "demande": {"veut_historique": True, "veut_ticket": False,
                                                  "question_documentaire": question_doc}}


def test_historique_annonce_en_premier():
    r = annoncer_historique({"reponse": PHRASE_VIDE, "choix": "code : hors sujet"},
                            _final("Montre-moi l'historique de MOTEUR-005."), None)
    assert r["reponse"].startswith("Historique de MOTEUR-005 : 1 dernières interventions")
    assert "ne trouve pas" not in r["reponse"] and r["type"] == "historique"


def test_ticket_et_partie_documentaire_sans_resultat():
    final = _final("POMPE-004 fait un bruit anormal et vibre.", tickets_ouverts=[])
    final["demande"]["veut_ticket"] = True
    r = annoncer_historique({"reponse": PHRASE_VIDE}, final, {"title": "…"})
    assert r["reponse"].startswith("Brouillon de ticket préparé pour MOTEUR-005")
    assert "Partie documentaire : aucun extrait" in r["reponse"]


def test_reponse_des_manuels_inchangee():
    r = {"reponse": "Le voyant orange indique une surchauffe [MTR203, p. 2]."}
    assert annoncer_historique(r, _final("Que signifie le voyant orange ?"), None) is r


def test_serveur_indisponible_explique():
    r = annoncer_historique({"reponse": PHRASE_VIDE}, _final("Historique de MOTEUR-005.", statut="indisponible",
                                                             message="Historique indisponible : serveur arrêté."), None)
    assert r["reponse"].startswith("Historique indisponible")
