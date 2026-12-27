"""Réglages du bot, lus dans l'environnement (fichier .env chargé par __main__.py).

  MAINTIDOC_TELEGRAM_TOKEN   jeton du bot donné par BotFather (obligatoire ; jamais affiché ni journalisé)
  MAINTIDOC_BOT_SECRET       secret partagé avec l'API (obligatoire, 32 caractères au moins)
  MAINTIDOC_API_URL          adresse de l'API (http://127.0.0.1:8000 par défaut)
  MAINTIDOC_BOT_ETAT         fichier d'état local (.cache/bot_telegram/etat.json par défaut)
"""
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
JETON = re.compile(r"\d{5,12}:[A-Za-z0-9_-]{35}")


class ConfigurationInvalide(RuntimeError):
    pass


@dataclass(frozen=True)
class Reglages:
    jeton: str = field(repr=False)
    secret_bot: str = field(repr=False)
    url_api: str = "http://127.0.0.1:8000"
    fichier_etat: Path = RACINE / ".cache" / "bot_telegram" / "etat.json"
    texte_max: int = 1000                       # caractères (comme les questions de l'API)
    photo_max_octets: int = 5 * 1024 * 1024
    messages_par_minute: int = 8
    age_max_s: int = 600                        # message plus ancien (bot arrêté) : non traité
    delai_api_s: float = 330.0                  # un peu plus que le délai maximal d'une génération (300 s)
    url_telegram: str | None = None             # tests : faux Telegram


def charger(env=None, secret_requis=True, **autres):
    """secret_requis=False : vérification getMe seulement (le secret du bot ne sert qu'à appeler l'API)."""
    env = os.environ if env is None else env
    jeton = (env.get("MAINTIDOC_TELEGRAM_TOKEN") or "").strip()
    if not JETON.fullmatch(jeton):
        raise ConfigurationInvalide("MAINTIDOC_TELEGRAM_TOKEN manque ou n'a pas la forme d'un jeton BotFather "
                                    "(chiffres, « : », puis 35 lettres, chiffres, « _ » ou « - ») : vérifiez le "
                                    "copier-coller.")
    secret = (env.get("MAINTIDOC_BOT_SECRET") or "").strip()
    if secret_requis and len(secret) < 32:
        raise ConfigurationInvalide("MAINTIDOC_BOT_SECRET manque (32 caractères au moins, le même que pour l'API).")
    url = (env.get("MAINTIDOC_API_URL") or "http://127.0.0.1:8000").rstrip("/")
    etat = env.get("MAINTIDOC_BOT_ETAT")
    return Reglages(jeton=jeton, secret_bot=secret, url_api=url,
                    **({"fichier_etat": Path(etat)} if etat else {}), **autres)
