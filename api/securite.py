"""Connexion et jetons JWT.

- Mots de passe : comparés à leur empreinte bcrypt (un identifiant inconnu coûte le même calcul).
- Jeton : HS256, durée limitée, émetteur « maintidoc », identifiant unique (jti) ; l'algorithme est imposé
  au décodage (un jeton « alg: none » ou signé autrement est refusé).
- Le profil vient seulement du jeton vérifié, et il doit encore être celui du compte.
- Déconnexion : le jti est révoqué jusqu'à l'expiration du jeton, en mémoire et dans PostgreSQL
  (api/revocations.py) : le serveur MCP, autre processus, refuse aussi un jeton révoqué.
"""
import threading
import time
import uuid
from dataclasses import dataclass

import bcrypt
import jwt

ALGORITHME = "HS256"
EMETTEUR = "maintidoc"
_EMPREINTE_FACTICE = bcrypt.hashpw(b"identifiant-inconnu", bcrypt.gensalt(rounds=12))


class AuthentificationRefusee(Exception):
    """Jeton absent, expiré, modifié ou révoqué ; identifiants faux."""


class TropDEssais(Exception):
    pass


@dataclass(frozen=True)
class Utilisateur:
    identifiant: str
    profil: str
    jti: str
    expiration: int


class Authentification:
    def __init__(self, reglages):
        self.reglages = reglages
        self._revoques = {}                    # jti → expiration
        self._echecs = {}                      # identifiant → [instants des échecs]
        self._verrou = threading.Lock()
        schema = getattr(reglages, "schema_revocations", None)
        if schema:
            from api.revocations import Revocations
            self._base = Revocations(schema)
        else:
            self._base = None

    # ----- connexion -----
    def _trop_d_essais(self, identifiant):
        limite = time.time() - self.reglages.fenetre_essais_s
        with self._verrou:
            recents = [t for t in self._echecs.get(identifiant, []) if t > limite]
            self._echecs[identifiant] = recents
            return len(recents) >= self.reglages.essais_connexion

    def _echec(self, identifiant):
        with self._verrou:
            self._echecs.setdefault(identifiant, []).append(time.time())

    def connecter(self, identifiant, mot_de_passe):
        """Compte si l'identifiant et le mot de passe sont justes ; sinon AuthentificationRefusee."""
        if self._trop_d_essais(identifiant):
            raise TropDEssais()
        compte = self.reglages.comptes.get(identifiant)
        mot = mot_de_passe.encode()
        juste = len(mot) <= 72 and bcrypt.checkpw(mot, compte.empreinte if compte else _EMPREINTE_FACTICE)
        if not (compte and juste):
            self._echec(identifiant)
            raise AuthentificationRefusee()
        with self._verrou:
            self._echecs.pop(identifiant, None)
        return compte

    # ----- jetons -----
    def emettre(self, compte, duree_s=None):
        maintenant = int(time.time())
        expiration = maintenant + int(duree_s or 60 * self.reglages.duree_jeton_min)
        charge = {"sub": compte.identifiant, "profil": compte.profil, "iat": maintenant, "exp": expiration,
                  "iss": EMETTEUR, "jti": uuid.uuid4().hex}
        return jwt.encode(charge, self.reglages.secret_jwt, algorithm=ALGORITHME), expiration - maintenant

    def verifier(self, jeton):
        """Utilisateur du jeton vérifié (signature, expiration, émetteur, compte, profil, révocation)."""
        try:
            charge = jwt.decode(jeton, self.reglages.secret_jwt, algorithms=[ALGORITHME], issuer=EMETTEUR,
                                options={"require": ["sub", "profil", "exp", "iat", "jti", "iss"]})
        except jwt.PyJWTError:
            raise AuthentificationRefusee() from None
        compte = self.reglages.comptes.get(charge["sub"])
        if compte is None or compte.profil != charge["profil"]:
            raise AuthentificationRefusee()
        with self._verrou:
            if charge["jti"] in self._revoques:
                raise AuthentificationRefusee()
        if self._base is not None:
            try:
                revoque = self._base.est_revoque(str(charge["jti"]))
            except Exception:                  # base injoignable : on ne peut pas prouver qu'il est valide
                raise AuthentificationRefusee() from None
            if revoque:
                raise AuthentificationRefusee()
        return Utilisateur(compte.identifiant, compte.profil, charge["jti"], int(charge["exp"]))

    def revoquer(self, utilisateur):
        maintenant = time.time()
        with self._verrou:
            self._revoques = {j: e for j, e in self._revoques.items() if e > maintenant}
            self._revoques[utilisateur.jti] = utilisateur.expiration
        if self._base is not None:
            self._base.revoquer(utilisateur.jti, utilisateur.expiration)
