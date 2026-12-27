"""Accès à la base : schéma « maintenance » (données fictives) dans la base PostgreSQL du projet.

Toutes les requêtes sont paramétrées ; le nom du schéma, validé au démarrage (reglages.SCHEMA_VALIDE), est le seul
élément inséré dans le texte SQL. Chaque requête a un délai maximal (statement_timeout).
L'accès par profil est une condition de la requête (groupe de l'équipement), comme pour les manuels (rag/acces.py) :
un équipement interdit n'est jamais lu, et la réponse est celle d'un équipement inexistant.
"""
from functools import lru_cache

from sqlalchemy import create_engine, text

from rag import config
from rag.acces import PROFILS

STATUTS_OUVERTS = ("ouvert", "en_cours")


@lru_cache
def moteur():
    url = f"postgresql+psycopg2://{config.PG_USER}:{config.PG_PASSWORD}@{config.PG_HOST}:{config.PG_PORT}/{config.PG_DB}"
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10,
                         connect_args={"connect_timeout": 5})


def groupes(profil):
    """Groupes visibles par le profil ; None = tous ; [] = aucun (profil inconnu)."""
    p = PROFILS.get(profil or "")
    return [] if p is None else p["groupes"]


class _Transaction:
    def __init__(self, delai_sql_ms):
        self.delai_sql_ms = delai_sql_ms

    def __enter__(self):
        self._contexte = moteur().begin()
        connexion = self._contexte.__enter__()
        connexion.execute(text(f"SET LOCAL statement_timeout = {int(self.delai_sql_ms)}"))
        return connexion

    def __exit__(self, *erreur):
        return self._contexte.__exit__(*erreur)


class Base:
    def __init__(self, schema, delai_sql_ms=5000):
        self.schema, self.delai_sql_ms = schema, int(delai_sql_ms)

    def _connexion(self):
        """Une transaction par appel ; délai maximal de chaque requête (SET LOCAL : seulement cette transaction)."""
        return _Transaction(self.delai_sql_ms)

    def _clause(self, profil):
        g = groupes(profil)
        if g is None:
            return "TRUE", {}
        return "e.groupe = ANY(:groupes)", {"groupes": list(g)}

    def equipement(self, connexion, equipment_id, profil):
        condition, parametres = self._clause(profil)
        return connexion.execute(text(
            f"SELECT e.equipment_id, e.designation, e.modele, e.document_id, e.famille, e.site, e.mise_en_service "
            f"FROM {self.schema}.equipements e WHERE e.equipment_id = :id AND {condition}"),
            {"id": equipment_id, **parametres}).mappings().first()

    def annuaire(self, profil, equipment_id=None, modele=None):
        """Équipements visibles par le profil (identifiant, modèle, manuel), filtrés par identifiant ou modèle.
        Lecture seule, utilisée par le graphe pour relier « POMPE-001 » à son manuel ; pas un outil MCP."""
        condition, parametres = self._clause(profil)
        with self._connexion() as c:
            lignes = c.execute(text(
                f"SELECT e.equipment_id, e.modele, e.document_id, e.famille, e.site FROM {self.schema}.equipements e "
                f"WHERE {condition} AND (CAST(:id AS text) IS NULL OR e.equipment_id = :id) "
                f"AND (CAST(:modele AS text) IS NULL OR e.modele = :modele) ORDER BY e.equipment_id"),
                {"id": equipment_id, "modele": modele, **parametres}).mappings().all()
        return [dict(l) for l in lignes]

    def historique(self, equipment_id, profil):
        with self._connexion() as c:
            e = self.equipement(c, equipment_id, profil)
            if e is None:
                return None, []
            lignes = c.execute(text(
                f"SELECT date_intervention, type, resume, intervenant, duree_h FROM {self.schema}.interventions "
                f"WHERE equipment_id = :id ORDER BY date_intervention DESC, id DESC"), {"id": equipment_id}).mappings().all()
            return dict(e), [dict(l) for l in lignes]

    def tickets_ouverts(self, equipment_id, profil):
        with self._connexion() as c:
            e = self.equipement(c, equipment_id, profil)
            if e is None:
                return None, []
            lignes = c.execute(text(
                f"SELECT ticket_id, titre, statut, auteur, cree_le FROM {self.schema}.tickets "
                f"WHERE equipment_id = :id AND statut = ANY(:statuts) ORDER BY cree_le DESC, ticket_id DESC"),
                {"id": equipment_id, "statuts": list(STATUTS_OUVERTS)}).mappings().all()
            return dict(e), [dict(l) for l in lignes]

    def creer_ticket(self, equipment_id, profil, auteur, titre, description, approval_id):
        """(ticket, créé) ; ticket None si l'équipement n'est pas visible. Idempotent : la contrainte unique sur
        approval_id fait qu'un même jeton, envoyé deux fois ou en même temps, ne crée qu'un ticket."""
        with self._connexion() as c:
            if self.equipement(c, equipment_id, profil) is None:
                return None, False
            # un envoi simultané du même jeton attend la fin de l'autre insertion, puis ne fait rien
            cree = c.execute(text(
                f"INSERT INTO {self.schema}.tickets (equipment_id, titre, description, statut, auteur, "
                f"approval_id) VALUES (:e, :t, :d, 'ouvert', :a, :ap) "
                f"ON CONFLICT (approval_id) DO NOTHING RETURNING ticket_id, statut, cree_le"),
                {"e": equipment_id, "t": titre, "d": description, "a": auteur, "ap": approval_id}).mappings().first()
            if cree is not None:
                return dict(cree), True
            existant = c.execute(text(
                f"SELECT ticket_id, statut, cree_le, equipment_id, auteur FROM {self.schema}.tickets "
                f"WHERE approval_id = :ap"), {"ap": approval_id}).mappings().first()
            if existant is None or existant["equipment_id"] != equipment_id or existant["auteur"] != auteur:
                raise RuntimeError("approbation déjà utilisée autrement")      # impossible avec un jeton lié
            return {k: existant[k] for k in ("ticket_id", "statut", "cree_le")}, False


def creer_schema(connexion, schema):
    """Tables du schéma (vides). La contrainte UNIQUE sur approval_id rend la création de ticket idempotente."""
    connexion.execute(text(f"CREATE SCHEMA {schema}"))
    connexion.execute(text(f"""
        CREATE TABLE {schema}.equipements (
            equipment_id    text PRIMARY KEY CHECK (equipment_id ~ '^(MOTEUR|POMPE)-[0-9]{{3}}$'),
            designation     text NOT NULL,
            modele          text NOT NULL,
            document_id     text NOT NULL,
            famille         text NOT NULL CHECK (famille IN ('moteur', 'pompe')),
            groupe          text NOT NULL,
            site            text NOT NULL,
            numero_serie    text NOT NULL,
            mise_en_service date NOT NULL)"""))
    connexion.execute(text(f"""
        CREATE TABLE {schema}.interventions (
            id                serial PRIMARY KEY,
            equipment_id      text NOT NULL REFERENCES {schema}.equipements,
            date_intervention date NOT NULL,
            type              text NOT NULL CHECK (type IN ('préventive', 'corrective', 'alarme')),
            resume            text NOT NULL,
            intervenant       text NOT NULL,
            duree_h           numeric(4, 1) NOT NULL CHECK (duree_h > 0))"""))
    connexion.execute(text(f"CREATE SEQUENCE {schema}.numero_ticket START 1001"))
    connexion.execute(text(f"""
        CREATE TABLE {schema}.tickets (
            ticket_id    text PRIMARY KEY DEFAULT 'TCK-' || nextval('{schema}.numero_ticket'),
            equipment_id text NOT NULL REFERENCES {schema}.equipements,
            titre        text NOT NULL,
            description  text NOT NULL,
            statut       text NOT NULL CHECK (statut IN ('ouvert', 'en_cours', 'clos')),
            auteur       text NOT NULL,
            cree_le      timestamptz NOT NULL DEFAULT now(),
            approval_id  text UNIQUE)"""))
    connexion.execute(text(f"CREATE INDEX ON {schema}.interventions (equipment_id, date_intervention)"))
    connexion.execute(text(f"CREATE INDEX ON {schema}.tickets (equipment_id, statut)"))
