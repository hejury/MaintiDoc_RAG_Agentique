"""Recherche sémantique dans PGVector : passages, tableaux, figures (texte ou photo).

Chaque fonction accepte un filtre optionnel « source » (nom du PDF) pour ne chercher que dans un manuel.
"""
from functools import lru_cache
from pathlib import Path

from llama_index.core import VectorStoreIndex
from llama_index.core.vector_stores import MetadataFilter, MetadataFilters, VectorStoreQuery

from rag import config, modeles
from rag.indexation import store


@lru_cache
def _index():
    return VectorStoreIndex.from_vector_store(store(config.TABLE_CHUNKS, config.EMBED_DIM),
                                              embed_model=modeles.embeddings_texte())


def nom_manuel(source):
    """Nom court du manuel affiché dans les citations : « MN403.pdf » → « MN403 »."""
    return Path(source or "document").stem


def citation(resultat):
    """Citation construite à partir des métadonnées : « [MN403, p. 9] »."""
    return f"[{nom_manuel(resultat.get('source'))}, p. {resultat.get('page')}]"


def citations(resultats):
    """Citations uniques, dans l'ordre d'apparition des sources."""
    return list(dict.fromkeys(citation(r) for r in resultats))


def _filtres(type_=None, source=None):
    filtres = [MetadataFilter(key=cle, value=valeur)
               for cle, valeur in (("type", type_), ("source", source)) if valeur]
    return MetadataFilters(filters=filtres) if filtres else None


def rechercher(question, k=4, type_=None, source=None):
    """Les k éléments les plus proches de la question. type_ : 'texte', 'tableau' ou 'image'."""
    retriever = _index().as_retriever(similarity_top_k=k, filters=_filtres(type_, source))
    return [{"texte": r.node.get_content(), "score": round(r.score or 0, 3), **r.node.metadata}
            for r in retriever.retrieve(question)]


def _requete_clip(vecteur, k, source=None):
    reponse = store(config.TABLE_CLIP, config.CLIP_DIM).query(
        VectorStoreQuery(query_embedding=vecteur, similarity_top_k=k, filters=_filtres(source=source)))
    return [{"score": round(s, 3), **n.metadata} for n, s in zip(reponse.nodes, reponse.similarities)]


def figures_par_texte(question, k=2, source=None):
    """Figures dont l'image (CLIP) correspond le mieux à une question en texte."""
    return _requete_clip(modeles.clip_texte(question), k, source)


def figures_par_photo(chemin_photo, k=2, source=None):
    """Figures des manuels les plus ressemblantes à une photo envoyée par l'utilisateur."""
    return _requete_clip(modeles.clip_image(chemin_photo), k, source)
