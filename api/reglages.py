"""Réglages de l'API, lus dans les variables d'environnement (le fichier .env est chargé par rag.config).

Variables :
  MAINTIDOC_JWT_SECRET         secret de signature des jetons (obligatoire, 32 caractères au moins)
  MAINTIDOC_JWT_MINUTES        durée de validité d'un jeton (60 par défaut, 1 à 720)
  MAINTIDOC_MDP_MOTEURS        mot de passe du compte de démonstration « tech.moteurs »
  MAINTIDOC_MDP_POMPES         mot de passe du compte de démonstration « tech.pompes »
  MAINTIDOC_MDP_RESPONSABLE    mot de passe du compte de démonstration « responsable »
Un compte sans mot de passe est désactivé. Les mots de passe sont hachés (bcrypt) au démarrage ; seule
l'empreinte est gardée en mémoire. Sans secret, le démarrage échoue.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

import bcrypt

from rag import config

# identifiant : (profil de rag/acces.py, variable qui contient son mot de passe)
COMPTES = {
    "tech.moteurs": ("technicien_moteurs", "MAINTIDOC_MDP_MOTEURS"),
    "tech.pompes": ("technicien_pompes", "MAINTIDOC_MDP_POMPES"),
    "responsable": ("responsable", "MAINTIDOC_MDP_RESPONSABLE"),
}
SECRET_MIN = 32
MOT_DE_PASSE_MIN = 8
MOT_DE_PASSE_MAX = 72           # limite de bcrypt, en octets


class ConfigurationInvalide(RuntimeError):
    """Réglage manquant ou invalide : l'API ne démarre pas."""


@dataclass(frozen=True)
class Compte:
    identifiant: str
    profil: str
    empreinte: bytes = field(repr=False)


@dataclass(frozen=True)
class Reglages:
    secret_jwt: str = field(repr=False)
    comptes: dict = field(repr=False)                  # identifiant → Compte
    duree_jeton_min: int = 60
    question_max: int = 1000                           # caractères
    photo_max_octets: int = 5 * 1024 * 1024
    pdf_max_octets: int = 30 * 1024 * 1024
    pixels_max: int = 40_000_000                       # image plus grande : refusée (bombe de décompression)
    delai_generation_s: float = 300.0                  # délai maximal d'une réponse ou d'une recherche par image
    attente_generation_s: float = 2.0                  # attente du tour avant « une génération est en cours »
    essais_connexion: int = 5                          # échecs tolérés par identifiant…
    fenetre_essais_s: float = 300.0                    # … sur cette durée
    dossier_pdf: Path = config.DOSSIER_PDF
    dossier_images: Path = config.DOSSIER_IMAGES
    dossier_temp: Path = config.CACHE / "tmp"


def hacher(mot_de_passe):
    return bcrypt.hashpw(mot_de_passe.encode(), bcrypt.gensalt(rounds=12))


def charger_reglages(env=None, **autres):
    """Réglages depuis l'environnement ; ConfigurationInvalide si le secret manque ou est trop court."""
    env = os.environ if env is None else env
    secret = (env.get("MAINTIDOC_JWT_SECRET") or "").strip()
    if not secret:
        raise ConfigurationInvalide("MAINTIDOC_JWT_SECRET manque : ajoutez-le dans .env (voir .env.example).")
    if len(secret) < SECRET_MIN:
        raise ConfigurationInvalide(f"MAINTIDOC_JWT_SECRET doit contenir au moins {SECRET_MIN} caractères.")
    try:
        duree = int(env.get("MAINTIDOC_JWT_MINUTES") or 60)
    except ValueError:
        raise ConfigurationInvalide("MAINTIDOC_JWT_MINUTES doit être un nombre de minutes.") from None
    if not 1 <= duree <= 720:
        raise ConfigurationInvalide("MAINTIDOC_JWT_MINUTES doit être compris entre 1 et 720.")
    comptes = {}
    for identifiant, (profil, variable) in COMPTES.items():
        mot_de_passe = env.get(variable) or ""
        if not mot_de_passe:
            continue                                      # compte désactivé
        if not MOT_DE_PASSE_MIN <= len(mot_de_passe.encode()) <= MOT_DE_PASSE_MAX:
            raise ConfigurationInvalide(f"{variable} doit contenir de {MOT_DE_PASSE_MIN} à {MOT_DE_PASSE_MAX} octets.")
        comptes[identifiant] = Compte(identifiant, profil, hacher(mot_de_passe))
    if not comptes:
        raise ConfigurationInvalide("Aucun compte : ajoutez au moins un mot de passe MAINTIDOC_MDP_* dans .env.")
    return Reglages(secret_jwt=secret, comptes=comptes, duree_jeton_min=duree, **autres)
