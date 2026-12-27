"""État local du bot (fichier JSON dans .cache/bot_telegram/) : rien d'autre n'est gardé.

- Mises à jour Telegram déjà traitées (update_id) : après un redémarrage, Telegram peut renvoyer une mise à jour
  non confirmée ; elle est ignorée. L'identifiant est enregistré AVANT le traitement : une action (approbation)
  n'est jamais rejouée deux fois.
- Par utilisateur Telegram : conversation en cours (identifiant donné par l'API), dernier brouillon affiché
  (demande_id, empreinte, message), modification en attente de texte. Aucun message, aucune photo, aucun jeton.
Le compte MaintiDoc relié n'est PAS ici : il est dans la base, lu par l'API à chaque demande.
"""
import json
import os
import threading
import time
from collections import deque
from pathlib import Path

GARDES = 2000                     # identifiants de mises à jour gardés


class Etat:
    def __init__(self, fichier):
        self.fichier = Path(fichier)
        self._verrou = threading.Lock()
        try:
            donnees = json.loads(self.fichier.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            donnees = {}
        self.traitees = deque(donnees.get("traitees", []), maxlen=GARDES)
        self._ensemble = set(self.traitees)
        self.utilisateurs = {int(k): v for k, v in (donnees.get("utilisateurs") or {}).items()}

    def sauver(self):
        with self._verrou:
            self.fichier.parent.mkdir(parents=True, exist_ok=True)
            provisoire = self.fichier.with_suffix(".tmp")
            provisoire.write_text(json.dumps({"traitees": list(self.traitees), "utilisateurs": {
                str(k): v for k, v in self.utilisateurs.items()}}, ensure_ascii=False), encoding="utf-8")
            os.replace(provisoire, self.fichier)

    def deja_traitee(self, update_id):
        """Vrai si cette mise à jour a déjà été vue ; sinon elle est notée (et enregistrée) tout de suite."""
        with self._verrou:
            if update_id in self._ensemble or (self.traitees and update_id < min(self.traitees)):
                return True
            if len(self.traitees) == self.traitees.maxlen:
                self._ensemble.discard(self.traitees[0])
            self.traitees.append(update_id)
            self._ensemble.add(update_id)
        self.sauver()
        return False

    def utilisateur(self, telegram_id):
        return self.utilisateurs.setdefault(int(telegram_id), {})

    def modifier(self, telegram_id, **valeurs):
        u = self.utilisateur(telegram_id)
        for cle, valeur in valeurs.items():
            if valeur is None:
                u.pop(cle, None)
            else:
                u[cle] = valeur
        self.sauver()

    def oublier(self, telegram_id):
        self.utilisateurs.pop(int(telegram_id), None)
        self.sauver()


class Frequence:
    """Au plus « nombre » messages par « fenetre_s » secondes et par utilisateur."""

    def __init__(self, nombre, fenetre_s=60.0):
        self.nombre, self.fenetre_s, self._instants = nombre, fenetre_s, {}

    def accepter(self, telegram_id):
        maintenant = time.monotonic()
        recents = [t for t in self._instants.get(telegram_id, []) if t > maintenant - self.fenetre_s]
        if len(recents) >= self.nombre:
            self._instants[telegram_id] = recents
            return False
        recents.append(maintenant)
        self._instants[telegram_id] = recents
        return True
