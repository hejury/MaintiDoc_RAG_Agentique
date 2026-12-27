"""Vérification du jeton d'approbation (créé par l'API, api/approbation.py). Ce module ne crée aucun jeton.

Le jeton est accepté seulement si : signature (secret MAINTIDOC_APPROVAL_SECRET), émetteur, destinataire et durée
sont valides ; il a été créé pour l'utilisateur authentifié par l'en-tête, pour cet équipement, et pour ce titre et
cette description exacts. Sinon : ApprobationRefusee, sans dire quel point a échoué.
"""
import hashlib
import hmac
import json

import jwt

ALGORITHME = "HS256"
EMETTEUR = "maintidoc-api"
DESTINATAIRE = "maintidoc-mcp:create_ticket"
JETON_MAX = 2048


class ApprobationRefusee(Exception):
    pass


def _empreinte(titre, description):
    return hashlib.sha256(json.dumps([titre, description], ensure_ascii=False).encode("utf-8")).hexdigest()


def verifier(jeton, secret, identifiant, equipment_id, titre, description):
    """Identifiant unique de l'approbation (jti) si le jeton est valide pour exactement ce ticket."""
    if not isinstance(jeton, str) or not 0 < len(jeton) <= JETON_MAX:
        raise ApprobationRefusee()
    try:
        charge = jwt.decode(jeton, secret, algorithms=[ALGORITHME], issuer=EMETTEUR, audience=DESTINATAIRE,
                            options={"require": ["sub", "equipment_id", "contenu", "jti", "iat", "exp", "iss", "aud"]})
    except jwt.PyJWTError:
        raise ApprobationRefusee() from None
    lie = (hmac.compare_digest(str(charge["sub"]), identifiant)
           and hmac.compare_digest(str(charge["equipment_id"]), equipment_id)
           and hmac.compare_digest(str(charge["contenu"]), _empreinte(titre, description)))
    jti = str(charge["jti"])
    if not lie or not 8 <= len(jti) <= 64:
        raise ApprobationRefusee()
    return jti
