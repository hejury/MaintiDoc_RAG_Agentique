"""Accès de l'API au RAG : agent, RAG classique, recherche par photo (CLIP) et indexation.

L'API ne parle qu'à cet objet. Les tests rapides le remplacent par un faux (tests/test_api.py) qui garde la
vraie recherche filtrée par profil mais ne fait appel à aucun modèle de rédaction.
"""
from sqlalchemy import text

from rag import config


class Assistant:
    def __init__(self):
        self._agent = None

    def agent(self):
        if self._agent is None:
            from rag.agent import AgentMaintiDoc
            self._agent = AgentMaintiDoc()
        return self._agent

    def demander(self, question, fil, source, profil, mode, photo=None):
        """Résultat de l'agent (mode « agent ») ou du RAG classique, pour ce profil et cette conversation. Une
        photo jointe, ou la précision attendue pour la photo précédente, passe par l'analyse de photo de l'agent
        (rag/photo.py) dans les deux modes."""
        if photo is not None or (self._agent is not None and self._agent.photo_en_attente(fil, profil)):
            return self.agent().demander(question, fil, chemin_photo=photo, source=source, profil=profil)
        if mode == "rag":
            from rag.agent import repondre_rag
            return repondre_rag(question, source=source, profil=profil)
        return self.agent().demander(question, fil, source=source, profil=profil)

    def oublier(self, fil, profil):
        """Efface la mémoire de l'agent pour cette conversation (si l'agent a été chargé)."""
        if self._agent is not None:
            self._agent.oublier(fil, profil)

    def figures_par_photo(self, chemin, source, profil, k=3):
        from rag import modeles
        from rag.recherche import figures_par_photo
        modeles.decharger_ollama()                  # 8 Go de RAM : libérer Ollama avant CLIP
        return figures_par_photo(chemin, k=k, source=source, profil=profil)

    def indexer(self, chemin, decrire, progression):
        from rag import figures, recherche
        from rag.indexation import indexer_pdf
        compte = indexer_pdf(chemin, decrire=decrire, progression=progression)
        for module in (recherche, figures):         # vocabulaire, figures et version de l'index : relus
            for objet in vars(module).values():
                if hasattr(objet, "cache_clear") and getattr(objet, "__module__", "") == module.__name__:
                    objet.cache_clear()
        return compte

    def base_disponible(self):
        from rag.indexation import _moteur
        try:
            with _moteur().connect() as connexion:
                connexion.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    @staticmethod
    def modeles():
        return {"redaction": config.LLM_TEXTE, "vision": config.LLM, "embeddings": config.EMBED,
                "traduction": "opus-mt-en-fr", "base": "PGVector"}
