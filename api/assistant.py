"""Accès de l'API au RAG : agent, RAG classique, recherche par photo (CLIP) et indexation.

L'API ne parle qu'à cet objet. Les tests rapides le remplacent par un faux (tests/test_api.py) qui garde la
vraie recherche filtrée par profil mais ne fait appel à aucun modèle de rédaction.
"""
from sqlalchemy import text

from rag import config


class Assistant:
    def __init__(self):
        self._agent = None
        self._workflow = None

    def agent(self):
        if self._agent is None:
            from rag.agent import AgentMaintiDoc
            self._agent = AgentMaintiDoc()
        return self._agent

    def workflow(self):
        """Graphe LangGraph (rag/graphe.py) avec son état durable dans PostgreSQL (schéma « graphe »)."""
        if self._workflow is None:
            from rag.graphe import Workflow, checkpointer_postgres
            self._workflow = Workflow(checkpointer_postgres())
        return self._workflow

    def demander(self, question, fil, source, profil, mode, photo=None, auteur=None, jeton=None):
        """Mode « agent » et photos : le graphe (rag/graphe.py), qui appelle l'agent et l'analyse de photo
        existants, puis MCP avec le jeton de l'utilisateur si la demande le nécessite. Mode « rag » sans photo :
        le RAG classique, inchangé."""
        photo_en_cours = photo is not None or (self._agent is not None and self._agent.photo_en_attente(fil, profil))
        if auteur is not None and (mode != "rag" or photo_en_cours):
            conversation = fil.split(":", 1)[1]
            return self.workflow().demander(question, auteur, profil, conversation, self.agent(), jeton=jeton,
                                            chemin_photo=photo, source=source)
        if photo_en_cours:
            return self.agent().demander(question, fil, chemin_photo=photo, source=source, profil=profil)
        if mode == "rag":
            from rag.agent import repondre_rag
            return repondre_rag(question, source=source, profil=profil)
        return self.agent().demander(question, fil, source=source, profil=profil)

    def brouillons(self, auteur):
        """Brouillons de ticket en attente de validation de cet auteur seulement."""
        return self.workflow().brouillons_en_attente(auteur)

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
    def prechauffer():
        """Modèle de rédaction, embeddings et reranker chargés en arrière-plan au démarrage de l'API
        (MAINTIDOC_PRECHAUFFER=0 pour s'en passer, par exemple sur un PC où la mémoire manque)."""
        import os
        if os.getenv("MAINTIDOC_PRECHAUFFER", "1") == "0":
            return {}
        from rag import modeles
        return modeles.prechauffer()

    @staticmethod
    def modeles():
        return {"redaction": config.LLM_TEXTE, "vision": config.LLM, "embeddings": config.EMBED,
                "traduction": "opus-mt-en-fr", "base": "PGVector"}
