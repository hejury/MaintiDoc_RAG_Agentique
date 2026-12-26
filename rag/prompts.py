"""Prompts versionnés, rangés dans prompts/*.yaml.

Chaque fichier porte un nom et un numéro de version. Changer un texte impose d'augmenter la version : elle est
tracée dans chaque réponse de l'API (versions des modèles, des prompts et de l'index), pour savoir quel prompt a
produit quelle réponse.
"""
from functools import lru_cache

import yaml

from rag import config

DOSSIER = config.RACINE / "prompts"


@lru_cache
def charger(nom):
    donnees = yaml.safe_load((DOSSIER / f"{nom}.yaml").read_text(encoding="utf-8"))
    if donnees.get("nom") != nom or not isinstance(donnees.get("version"), int):
        raise ValueError(f"prompts/{nom}.yaml : « nom » et « version » (entier) sont obligatoires")
    return donnees


def texte(nom, cle="texte", **valeurs):
    """Texte du prompt ; les {variables} sont remplacées seulement si des valeurs sont données."""
    brut = charger(nom)[cle]
    return brut.format(**valeurs) if valeurs else brut


def version(nom):
    return charger(nom)["version"]


def versions(*noms):
    """{nom: version} des prompts donnés, ou de tous ceux du dossier."""
    noms = noms or tuple(sorted(p.stem for p in DOSSIER.glob("*.yaml")))
    return {nom: version(nom) for nom in noms}
