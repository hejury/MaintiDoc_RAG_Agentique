"""Données FICTIVES de maintenance : schéma PostgreSQL séparé, reproductible.

Lancer :  uv run python -m mcp_maintenance.donnees            (recrée le schéma « maintenance » : les tickets créés
                                                               depuis le dernier lancement sont effacés)
          uv run python -m mcp_maintenance.donnees --schema autre_nom

12 équipements (MOTEUR-001 à 006, POMPE-001 à 006), chacun relié à un modèle MTR ou PMP du corpus fictif et à son
groupe d'accès ; deux modèles ont deux équipements (MTR201 : MOTEUR-001 et 006 ; PMP310 : POMPE-005 et 006), pour
que « le PMP310 » seul reste ambigu (data/corpus/documents.json) ; 42 interventions passées tirées des manuels fictifs
(data/corpus/fiches.json : plan d'entretien, dépannage, codes d'alarme) ; 12 tickets, dont 8 ouverts.
Graine fixe et date de référence fixe : deux lancements donnent les mêmes lignes. Aucun nom de personne : les
intervenants sont des codes (« Équipe M1 »), les auteurs des tickets des comptes de démonstration.
"""
import argparse
import json
import random
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import text

from mcp_maintenance.base import creer_schema, moteur
from mcp_maintenance.reglages import SCHEMA_VALIDE
from rag import config

MENTION = "Données fictives de démonstration (MaintiDoc) : équipements, interventions et tickets inventés."
GRAINE = 2026
REFERENCE = date(2026, 12, 1)            # « aujourd'hui » des données : aucune date après
EQUIPEMENTS = [  # identifiant, document du corpus, site
    ("MOTEUR-001", "MTR201_v1", "Atelier A, ligne 1"), ("MOTEUR-002", "MTR203_v1", "Atelier A, ligne 2"),
    ("MOTEUR-003", "MTR205_v2", "Atelier B, convoyeur"), ("MOTEUR-004", "MTR207_v1", "Atelier B, ventilation"),
    ("MOTEUR-005", "MTR210_v1", "Atelier C, broyeur"), ("MOTEUR-006", "MTR201_v1", "Atelier C, compresseur"),
    ("POMPE-001", "PMP301_v1", "Station 1, eau brute"), ("POMPE-002", "PMP304_v1", "Station 1, refoulement"),
    ("POMPE-003", "PMP306_v1", "Station 2, circuit de refroidissement"), ("POMPE-004", "PMP308_v1", "Station 2, appoint"),
    ("POMPE-005", "PMP310_v1", "Station 3, transfert"), ("POMPE-006", "PMP310_v1", "Station 3, relevage"),
]
INTERVENTIONS_PAR_EQUIPEMENT = (4, 3, 4, 3, 4, 3, 4, 3, 4, 3, 4, 3)        # 42 au total
EQUIPES = {"moteur": ("Équipe M1", "Équipe M2"), "pompe": ("Équipe P1", "Équipe P2")}
TICKETS = [  # équipement, titre, statut, auteur, jours avant la date de référence
    ("MOTEUR-001", "Bruit anormal côté accouplement", "ouvert", "tech.moteurs", 3),
    ("MOTEUR-003", "Alarme de température des roulements répétée", "en_cours", "tech.moteurs", 9),
    ("MOTEUR-005", "Voyant orange fixe au démarrage", "ouvert", "tech.moteurs", 14),
    ("MOTEUR-006", "Graissage à planifier (intervalle atteint)", "ouvert", "responsable", 21),
    ("POMPE-001", "Débit insuffisant en fin de poste", "ouvert", "tech.pompes", 2),
    ("POMPE-002", "Fuite légère à la garniture mécanique", "en_cours", "tech.pompes", 6),
    ("POMPE-005", "Voyant orange clignotant", "ouvert", "tech.pompes", 11),
    ("POMPE-006", "Vibrations après remise en service", "ouvert", "responsable", 17),
    ("MOTEUR-002", "Nettoyage des ailettes de refroidissement", "clos", "tech.moteurs", 40),
    ("MOTEUR-004", "Mesure d'isolement annuelle", "clos", "responsable", 55),
    ("POMPE-003", "Nettoyage de la crépine d'aspiration", "clos", "tech.pompes", 33),
    ("POMPE-004", "Remplacement de l'huile du palier", "clos", "tech.pompes", 70),
]


def _corpus():
    fiches = json.loads((config.RACINE / "data" / "corpus" / "fiches.json").read_text(encoding="utf-8"))["documents"]
    documents = json.loads((config.RACINE / "data" / "corpus" / "documents.json").read_text(encoding="utf-8"))["documents"]
    return ({f"{f['reference']}_v{f['version']}": f for f in fiches},
            {d["document_id"]: d for d in documents})


def generer():
    """(équipements, interventions, tickets) : listes de dictionnaires, toujours les mêmes."""
    fiches, documents = _corpus()
    aleas = random.Random(GRAINE)
    equipements, interventions, tickets = [], [], []
    for (identifiant, document_id, site), nombre in zip(EQUIPEMENTS, INTERVENTIONS_PAR_EQUIPEMENT):
        fiche, doc = fiches[document_id], documents[document_id]
        mise_en_service = date(2021 + aleas.randrange(3), 1 + aleas.randrange(12), 1 + aleas.randrange(28))
        equipements.append({
            "equipment_id": identifiant, "designation": fiche["titre"].split(" - ")[0], "modele": fiche["reference"],
            "document_id": document_id, "famille": fiche["famille"], "groupe": doc["allowed_groups"][0], "site": site,
            "numero_serie": f"SN-{fiche['reference']}-{aleas.randrange(10000, 99999)}",
            "mise_en_service": mise_en_service})
        debut, duree = mise_en_service + timedelta(days=30), (REFERENCE - mise_en_service).days - 31
        jours = sorted(aleas.sample(range(duree), nombre))
        for n, jour in enumerate(jours):
            genre = ("préventive", "corrective", "alarme")[n % 3] if n else "préventive"
            if genre == "préventive":
                e = aleas.choice(fiche["entretien"])
                resume = f"Entretien « {e['intervalle']} » du manuel : {e['tache']}"
            elif genre == "corrective":
                panne = aleas.choice(fiche["depannage"])
                cause = aleas.choice(panne["causes"])
                resume = f"Symptôme « {panne['symptome']} » ; cause retenue : {cause['cause']} ; action : {cause['solution']}"
            else:
                a = aleas.choice(fiche["alarmes"])
                resume = f"Alarme {a['code']} ({a['description']}) ; action du manuel : {a['action']}"
            interventions.append({"equipment_id": identifiant, "date_intervention": debut + timedelta(days=jour),
                                  "type": genre, "resume": resume, "intervenant": aleas.choice(EQUIPES[fiche["famille"]]),
                                  "duree_h": round(aleas.choice((0.5, 1.0, 1.5, 2.0, 3.0, 4.0)), 1)})
    for equipement, titre, statut, auteur, jours in TICKETS:
        cree_le = datetime.combine(REFERENCE - timedelta(days=jours), time(8 + jours % 9, 15), tzinfo=timezone.utc)
        tickets.append({"equipment_id": equipement, "titre": titre, "statut": statut, "auteur": auteur,
                        "cree_le": cree_le, "description": f"{titre}. Ticket de démonstration ({MENTION})"})
    return equipements, interventions, tickets


def recreer(schema="maintenance"):
    """Supprime puis recrée le schéma et ses données fictives ; renvoie le nombre de lignes par table."""
    if not SCHEMA_VALIDE.fullmatch(schema) or schema in ("public", "pg_catalog", "information_schema"):
        raise ValueError("nom de schéma refusé")
    equipements, interventions, tickets = generer()
    with moteur().begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        creer_schema(c, schema)
        c.execute(text(f"COMMENT ON SCHEMA {schema} IS :m"), {"m": MENTION})
        c.execute(text(f"INSERT INTO {schema}.equipements VALUES (:equipment_id, :designation, :modele, :document_id, "
                       ":famille, :groupe, :site, :numero_serie, :mise_en_service)"), equipements)
        c.execute(text(f"INSERT INTO {schema}.interventions (equipment_id, date_intervention, type, resume, "
                       "intervenant, duree_h) VALUES (:equipment_id, :date_intervention, :type, :resume, "
                       ":intervenant, :duree_h)"), interventions)
        c.execute(text(f"INSERT INTO {schema}.tickets (equipment_id, titre, description, statut, auteur, cree_le) "
                       "VALUES (:equipment_id, :titre, :description, :statut, :auteur, :cree_le)"), tickets)
    return {"equipements": len(equipements), "interventions": len(interventions), "tickets": len(tickets),
            "tickets_ouverts": sum(t["statut"] != "clos" for t in tickets)}


def supprimer(schema):
    if not SCHEMA_VALIDE.fullmatch(schema) or schema == "maintenance":
        raise ValueError("seul un schéma de test peut être supprimé ainsi")
    with moteur().begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))


if __name__ == "__main__":
    parametres = argparse.ArgumentParser(description=MENTION)
    parametres.add_argument("--schema", default="maintenance")
    nombres = recreer(parametres.parse_args().schema)
    print(f"{MENTION}\nSchéma recréé : {nombres}")
