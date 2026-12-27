"""Limite du nombre d'appels au modèle par demande, appliquée par le code (graphe, livrable L3.1).

Un gestionnaire de rappels LangChain est attaché à tous les modèles de chat appelés dans le contexte de la demande
(register_configure_hook : variable de contexte, donc aussi dans l'agent et l'analyse de photo, sans les modifier).
Chaque appel au modèle de rédaction ou de vision est compté ; au-delà de la limite, l'appel est refusé avant
d'atteindre Ollama (LimiteModele). Les embeddings ne sont pas des appels au modèle de chat.
"""
from contextlib import contextmanager
from contextvars import ContextVar

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.tracers.context import register_configure_hook

LIMITE_MODELE = 6


class LimiteModele(Exception):
    pass


class Compteur(BaseCallbackHandler):
    raise_error = True                     # l'exception arrête l'appel au lieu d'être seulement journalisée

    def __init__(self, limite):
        self.limite, self.appels = limite, 0

    def _compter(self):
        self.appels += 1
        if self.appels > self.limite:
            raise LimiteModele(f"limite de {self.limite} appels au modèle atteinte")

    def on_chat_model_start(self, serialized, messages, **kwargs):
        self._compter()

    def on_llm_start(self, serialized, prompts, **kwargs):
        self._compter()


_compteur = ContextVar("maintidoc_compteur_modele", default=None)
register_configure_hook(_compteur, inheritable=True)


@contextmanager
def compter_appels(limite=LIMITE_MODELE):
    """Compte (et limite) les appels au modèle faits dans ce bloc ; renvoie le compteur."""
    compteur = Compteur(limite)
    jeton = _compteur.set(compteur)
    try:
        yield compteur
    finally:
        _compteur.reset(jeton)
