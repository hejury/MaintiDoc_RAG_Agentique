"""Recherche sémantique dans PGVector : passages, tableaux, figures (texte ou photo)."""
from functools import lru_cache

from llama_index.core import VectorStoreIndex
from llama_index.core.vector_stores import MetadataFilter, MetadataFilters, VectorStoreQuery

from rag import config, modeles
from rag.indexation import store


@lru_cache
def _index():
    return VectorStoreIndex.from_vector_store(store(config.TABLE_CHUNKS, config.EMBED_DIM),
                                              embed_model=modeles.embeddings_texte())


def rechercher(question, k=4, type_=None):
    """Les k éléments les plus proches de la question. type_ : 'texte', 'tableau' ou 'image'."""
    filtres = MetadataFilters(filters=[MetadataFilter(key="type", value=type_)]) if type_ else None
    resultats = _index().as_retriever(similarity_top_k=k, filters=filtres).retrieve(question)
    return [{"texte": r.node.get_content(), "score": round(r.score or 0, 3), **r.node.metadata} for r in resultats]


def _requete_clip(vecteur, k):
    reponse = store(config.TABLE_CLIP, config.CLIP_DIM).query(
        VectorStoreQuery(query_embedding=vecteur, similarity_top_k=k))
    return [{"score": round(s, 3), **n.metadata} for n, s in zip(reponse.nodes, reponse.similarities)]


def figures_par_texte(question, k=2):
    """Figures dont l'image (CLIP) correspond le mieux à une question en texte."""
    return _requete_clip(modeles.clip_texte(question), k)


def figures_par_photo(chemin_photo, k=2):
    """Figures du document les plus ressemblantes à une photo envoyée par l'utilisateur."""
    return _requete_clip(modeles.clip_image(chemin_photo), k)
