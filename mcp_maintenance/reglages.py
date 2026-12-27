"""Réglages du serveur MCP, lus dans l'environnement (.env chargé par rag.config).

  MAINTIDOC_MCP_PORT              port d'écoute sur 127.0.0.1 (8765 par défaut)
  MAINTIDOC_MCP_SCHEMA            schéma PostgreSQL des données (maintenance par défaut ; les tests en utilisent un autre)
  MAINTIDOC_APPROVAL_SECRET       secret des jetons d'approbation (32 caractères au moins, différent du secret JWT)
  MAINTIDOC_APPROVAL_SECONDS      durée de validité d'un jeton d'approbation (300 s par défaut, 30 à 900)
L'identité vient du jeton JWT de l'API (MAINTIDOC_JWT_SECRET et comptes MAINTIDOC_MDP_*, voir api/reglages.py).
"""
import os
import re
from dataclasses import dataclass, field

from api.reglages import ConfigurationInvalide, charger_reglages
from rag import config  # noqa: F401  (charge .env)

# Adresse d'écoute : 127.0.0.1, jamais exposé au réseau. Dans Docker Compose seulement, 0.0.0.0 sur le réseau
# interne des conteneurs (port non publié) ; l'en-tête Host reste contrôlé (MAINTIDOC_MCP_HOTES_AUTORISES).
HOTE = os.getenv("MAINTIDOC_MCP_HOTE", "127.0.0.1")
HOTES_AUTORISES = [h.strip() for h in os.getenv("MAINTIDOC_MCP_HOTES_AUTORISES", "").split(",") if h.strip()]
SCHEMA_VALIDE = re.compile(r"[a-z_][a-z0-9_]{0,40}")
SECRET_MIN = 32


@dataclass(frozen=True)
class ReglagesMCP:
    port: int
    schema: str
    secret_approbation: str = field(repr=False)
    duree_approbation_s: int
    api: object = field(repr=False)            # api.reglages.Reglages : secret JWT et comptes
    delai_s: float = 10.0                      # délai maximal d'un appel d'outil
    delai_sql_ms: int = 5000                   # délai maximal d'une requête SQL


def charger(env=None):
    env = os.environ if env is None else env
    api = charger_reglages(env)
    try:
        port = int(env.get("MAINTIDOC_MCP_PORT") or 8765)
        duree = int(env.get("MAINTIDOC_APPROVAL_SECONDS") or 300)
    except ValueError:
        raise ConfigurationInvalide("MAINTIDOC_MCP_PORT et MAINTIDOC_APPROVAL_SECONDS doivent être des nombres.") from None
    if not 1024 <= port <= 65535:
        raise ConfigurationInvalide("MAINTIDOC_MCP_PORT doit être compris entre 1024 et 65535.")
    if not 30 <= duree <= 900:
        raise ConfigurationInvalide("MAINTIDOC_APPROVAL_SECONDS doit être compris entre 30 et 900.")
    schema = (env.get("MAINTIDOC_MCP_SCHEMA") or "maintenance").strip()
    if not SCHEMA_VALIDE.fullmatch(schema):
        raise ConfigurationInvalide("MAINTIDOC_MCP_SCHEMA : lettres minuscules, chiffres et « _ » seulement.")
    secret = (env.get("MAINTIDOC_APPROVAL_SECRET") or "").strip()
    if len(secret) < SECRET_MIN:
        raise ConfigurationInvalide(f"MAINTIDOC_APPROVAL_SECRET manque ou fait moins de {SECRET_MIN} caractères.")
    if secret == api.secret_jwt:
        raise ConfigurationInvalide("MAINTIDOC_APPROVAL_SECRET doit être différent de MAINTIDOC_JWT_SECRET.")
    return ReglagesMCP(port=port, schema=schema, secret_approbation=secret, duree_approbation_s=duree, api=api)
