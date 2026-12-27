"""Liaison d'un compte Telegram à un compte MaintiDoc (schéma « securite », comme les révocations).

- Code de liaison : affiché dans Streamlit après connexion, à usage unique, valable quelques minutes. Seule son
  empreinte SHA-256 est enregistrée ; un nouveau code annule le précédent ; il est consommé par une seule
  requête UPDATE … RETURNING (deux essais simultanés : un seul réussit).
- Liaison : identifiant Telegram (nombre) → identifiant MaintiDoc. Un compte MaintiDoc n'a qu'un compte
  Telegram relié (relier un autre téléphone remplace le premier). Aucun nom, numéro ni message n'est gardé.
- Révocable depuis Streamlit (DELETE /telegram/liaison) et depuis le bot (/logout).
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from api.revocations import SCHEMA_VALIDE, _moteur

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"        # sans 0/O, 1/I/L : lisible sur un téléphone
LONGUEUR_CODE = 8


def _empreinte(code):
    return hashlib.sha256(code.strip().upper().encode()).hexdigest()


class Liaisons:
    def __init__(self, schema):
        if not SCHEMA_VALIDE.fullmatch(schema):
            raise ValueError("nom de schéma refusé")
        self.schema, self._pret = schema, False

    def _preparer(self, c):
        if not self._pret:
            c.execute(text(f"CREATE SCHEMA IF NOT EXISTS {self.schema}"))
            c.execute(text(f"CREATE TABLE IF NOT EXISTS {self.schema}.codes_telegram ("
                           "empreinte text PRIMARY KEY, identifiant text NOT NULL, "
                           "expiration timestamptz NOT NULL, utilise_le timestamptz)"))
            c.execute(text(f"CREATE TABLE IF NOT EXISTS {self.schema}.liaisons_telegram ("
                           "telegram_id bigint PRIMARY KEY, identifiant text NOT NULL UNIQUE, "
                           "cree_le timestamptz NOT NULL DEFAULT now())"))
            self._pret = True

    def nouveau_code(self, identifiant, duree_s):
        """Code en clair (montré une seule fois) ; les codes précédents de ce compte sont annulés."""
        code = "".join(secrets.choice(ALPHABET) for _ in range(LONGUEUR_CODE))
        with _moteur().begin() as c:
            self._preparer(c)
            c.execute(text(f"DELETE FROM {self.schema}.codes_telegram WHERE identifiant = :i OR expiration < now()"),
                      {"i": identifiant})
            c.execute(text(f"INSERT INTO {self.schema}.codes_telegram (empreinte, identifiant, expiration) "
                           "VALUES (:e, :i, :x)"),
                      {"e": _empreinte(code), "i": identifiant,
                       "x": datetime.now(timezone.utc) + timedelta(seconds=duree_s)})
        return code

    def lier(self, code, telegram_id):
        """Identifiant MaintiDoc si le code est valable (non expiré, jamais utilisé) ; sinon None. Le code est
        consommé dans la même transaction que la liaison."""
        with _moteur().begin() as c:
            self._preparer(c)
            identifiant = c.execute(text(
                f"UPDATE {self.schema}.codes_telegram SET utilise_le = now() "
                "WHERE empreinte = :e AND utilise_le IS NULL AND expiration > now() RETURNING identifiant"),
                {"e": _empreinte(code)}).scalar()
            if identifiant is None:
                return None
            c.execute(text(f"DELETE FROM {self.schema}.liaisons_telegram WHERE identifiant = :i OR telegram_id = :t"),
                      {"i": identifiant, "t": telegram_id})
            c.execute(text(f"INSERT INTO {self.schema}.liaisons_telegram (telegram_id, identifiant) VALUES (:t, :i)"),
                      {"t": telegram_id, "i": identifiant})
            return identifiant

    def compte(self, telegram_id):
        """Identifiant MaintiDoc relié à ce compte Telegram, ou None."""
        with _moteur().begin() as c:
            self._preparer(c)
            return c.execute(text(f"SELECT identifiant FROM {self.schema}.liaisons_telegram WHERE telegram_id = :t"),
                             {"t": telegram_id}).scalar()

    def liaison(self, identifiant):
        """Date de liaison du compte Telegram relié à ce compte MaintiDoc, ou None."""
        with _moteur().begin() as c:
            self._preparer(c)
            return c.execute(text(f"SELECT cree_le FROM {self.schema}.liaisons_telegram WHERE identifiant = :i"),
                             {"i": identifiant}).scalar()

    def delier_compte(self, identifiant):
        with _moteur().begin() as c:
            self._preparer(c)
            return c.execute(text(f"DELETE FROM {self.schema}.liaisons_telegram WHERE identifiant = :i"),
                             {"i": identifiant}).rowcount > 0

    def delier_telegram(self, telegram_id):
        with _moteur().begin() as c:
            self._preparer(c)
            return c.execute(text(f"DELETE FROM {self.schema}.liaisons_telegram WHERE telegram_id = :t"),
                             {"t": telegram_id}).rowcount > 0
