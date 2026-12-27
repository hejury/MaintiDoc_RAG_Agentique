"""Jetons révoqués par /auth/logout, enregistrés dans PostgreSQL (schéma « securite », MAINTIDOC_REVOCATIONS_SCHEMA).

L'API et le serveur MCP sont deux processus : la liste en mémoire de l'API ne suffit pas. Chaque vérification de
jeton (api/securite.py) consulte aussi cette table ; un jeton révoqué est donc refusé par les deux, et le reste
après un redémarrage. Seuls l'identifiant unique du jeton (jti) et son expiration sont enregistrés, jamais le jeton.
Base injoignable : le jeton est refusé (on ne peut pas prouver qu'il n'est pas révoqué).
"""
import re
import threading
from datetime import datetime, timezone

from sqlalchemy import create_engine, text

from rag import config

SCHEMA_VALIDE = re.compile(r"[a-z_][a-z0-9_]{0,40}")
_moteurs, _verrou = {}, threading.Lock()


def _moteur():
    url = f"postgresql+psycopg2://{config.PG_USER}:{config.PG_PASSWORD}@{config.PG_HOST}:{config.PG_PORT}/{config.PG_DB}"
    with _verrou:
        if url not in _moteurs:
            _moteurs[url] = create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=5,
                                          connect_args={"connect_timeout": 5})
        return _moteurs[url]


class Revocations:
    def __init__(self, schema):
        if not SCHEMA_VALIDE.fullmatch(schema):
            raise ValueError("nom de schéma refusé")
        self.schema, self._pret = schema, False

    def _preparer(self, c):
        if not self._pret:
            c.execute(text(f"CREATE SCHEMA IF NOT EXISTS {self.schema}"))
            c.execute(text(f"CREATE TABLE IF NOT EXISTS {self.schema}.revocations ("
                           "jti text PRIMARY KEY CHECK (length(jti) BETWEEN 8 AND 64), "
                           "expiration timestamptz NOT NULL)"))
            self._pret = True

    def revoquer(self, jti, expiration):
        with _moteur().begin() as c:
            self._preparer(c)
            c.execute(text(f"DELETE FROM {self.schema}.revocations WHERE expiration < now()"))
            c.execute(text(f"INSERT INTO {self.schema}.revocations (jti, expiration) VALUES (:j, :e) "
                           "ON CONFLICT (jti) DO NOTHING"),
                      {"j": jti, "e": datetime.fromtimestamp(int(expiration), timezone.utc)})

    def est_revoque(self, jti):
        with _moteur().begin() as c:
            self._preparer(c)
            return c.execute(text(f"SELECT 1 FROM {self.schema}.revocations WHERE jti = :j"),
                             {"j": jti}).first() is not None
