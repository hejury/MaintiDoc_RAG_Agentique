"""Lancer le bot :         uv run python -m bot_telegram
Vérifier la connexion :  uv run python -m bot_telegram --verifier   (getMe ; le jeton n'est jamais affiché)

Le bot fonctionne en long polling : il va chercher les messages chez Telegram, aucune adresse publique n'est
ouverte. L'API MaintiDoc doit tourner (uv run python -m api) avec le même MAINTIDOC_BOT_SECRET.
"""
import asyncio
import logging
import sys

from dotenv import load_dotenv

from bot_telegram.reglages import RACINE, ConfigurationInvalide, charger


def verifier(reglages):
    from telegram import Bot
    from bot_telegram.bot import installer_masque

    async def get_me():
        async with Bot(reglages.jeton) as bot:
            return await bot.get_me()
    installer_masque(reglages.jeton, reglages.secret_bot)
    try:
        moi = asyncio.run(get_me())
    except Exception as erreur:
        print(f"Connexion refusée par Telegram : {type(erreur).__name__}")
        return 1
    print(f"Connecté : @{moi.username} (id {moi.id}, bot : {moi.is_bot})")
    return 0


def main():
    load_dotenv(RACINE / ".env", override=False)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
    seulement_verifier = "--verifier" in sys.argv[1:]
    try:
        reglages = charger(secret_requis=not seulement_verifier)
    except ConfigurationInvalide as erreur:
        print(f"Configuration invalide : {erreur}", file=sys.stderr)
        return 2
    if seulement_verifier:
        return verifier(reglages)
    from bot_telegram.bot import installer_masque, lancer
    installer_masque(reglages.jeton, reglages.secret_bot)
    lancer(reglages)
    return 0


if __name__ == "__main__":
    sys.exit(main())
