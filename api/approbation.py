"""Jeton d'approbation d'un ticket : créé ici, côté API seulement, après la validation humaine (étape 3).

Le serveur MCP (mcp_maintenance/approbation.py) ne fait que le vérifier : aucun outil MCP ne le crée, et le modèle
ne reçoit jamais ce jeton ni le secret. Contenu (JWT HS256, secret MAINTIDOC_APPROVAL_SECRET, distinct du secret
des jetons de connexion) :
  sub          utilisateur qui approuve (identifiant du compte)
  equipment_id équipement
  contenu      SHA-256 du titre et de la description EXACTS (un caractère changé : jeton refusé)
  jti          identifiant unique de l'approbation (contrainte unique en base : un seul ticket par jeton)
  iat, exp     durée courte (MAINTIDOC_APPROVAL_SECONDS, 300 s par défaut)
  iss, aud     « maintidoc-api » → « maintidoc-mcp:create_ticket »
"""
import hashlib
import json
import time
import uuid

import jwt

ALGORITHME = "HS256"
EMETTEUR = "maintidoc-api"
DESTINATAIRE = "maintidoc-mcp:create_ticket"


def empreinte_contenu(titre, description):
    """SHA-256 du titre et de la description tels quels (aucune normalisation)."""
    return hashlib.sha256(json.dumps([titre, description], ensure_ascii=False).encode("utf-8")).hexdigest()


def creer_jeton_approbation(secret, identifiant, equipment_id, titre, description, duree_s=300, maintenant=None,
                            jti=None):
    """Jeton d'approbation pour CE ticket de CET utilisateur. maintenant : pour les tests (jeton expiré).
    jti : clé de l'approbation, gardée par le graphe pour un même contenu ; un nouvel essai (serveur arrêté, réponse
    perdue) renvoie la même clé et le serveur rend le ticket déjà créé au lieu d'en créer un second."""
    debut = int(time.time() if maintenant is None else maintenant)
    charge = {"sub": identifiant, "equipment_id": equipment_id, "contenu": empreinte_contenu(titre, description),
              "jti": jti or uuid.uuid4().hex, "iat": debut, "exp": debut + int(duree_s), "iss": EMETTEUR, "aud": DESTINATAIRE}
    return jwt.encode(charge, secret, algorithm=ALGORITHME)
