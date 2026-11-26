"""Étape 3 — Embeddings et indexation dans PGVector.

Table « chunks » (768 dimensions, nomic-embed-text) :
    passages de texte découpés, tableaux en Markdown, descriptions des images.
Table « images_clip » (512 dimensions, CLIP) :
    une ligne par image, pour chercher une figure avec du texte ou avec une photo.
Chaque ligne garde ses métadonnées : type, source, page, légende, chemin de l'image.
"""
from llama_index.core import StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.schema import TextNode
from llama_index.vector_stores.postgres import PGVectorStore
from sqlalchemy import create_engine, text

from rag import config, modeles
from rag.extraction import extraire_tout


def store(table, dimension):
    return PGVectorStore.from_params(
        host=config.PG_HOST, port=config.PG_PORT, user=config.PG_USER, password=config.PG_PASSWORD,
        database=config.PG_DB, table_name=table, embed_dim=dimension,
    )


def vider_index():
    """Supprimer les tables (LlamaIndex les préfixe par « data_ »)."""
    url = f"postgresql://{config.PG_USER}:{config.PG_PASSWORD}@{config.PG_HOST}:{config.PG_PORT}/{config.PG_DB}"
    with create_engine(url).begin() as connexion:
        for table in (config.TABLE_CHUNKS, config.TABLE_CLIP):
            connexion.execute(text(f"DROP TABLE IF EXISTS data_{table}"))


def indexer_pdf(chemin_pdf, decrire=True, progression=print):
    """Extraire, vectoriser et stocker un PDF. Renvoie le nombre d'éléments par type."""
    progression("Extraction du texte, des tableaux et des images…")
    contenu = extraire_tout(chemin_pdf)

    # 1. Texte découpé en chunks (avec chevauchement pour ne pas couper une idée)
    splitter = SentenceSplitter(chunk_size=512, chunk_overlap=64)
    noeuds = splitter.get_nodes_from_documents(contenu["texte"])

    # 2. Tableaux : un nœud par tableau, non découpé, pour garder sa structure
    noeuds += [TextNode(text=d.text, metadata=d.metadata) for d in contenu["tableaux"]]

    # 3. Images : description par le modèle vision → texte indexé + vecteur CLIP
    noeuds_clip = []
    for i, image in enumerate(contenu["images"], start=1):
        meta = image.metadata
        description = ""
        if decrire:
            progression(f"Description de l'image {i}/{len(contenu['images'])} (page {meta['page']})…")
            description = modeles.decrire_image(meta["chemin_image"], meta["legende"])
        meta = {**meta, "description": description}
        noeuds.append(TextNode(text=f"{meta['legende']}\nDescription de la figure : {description}", metadata=meta))
        noeuds_clip.append(TextNode(text=meta["legende"], metadata=meta,
                                    embedding=modeles.clip_image(meta["chemin_image"])))

    # Les chemins et descriptions ne doivent pas entrer dans le calcul de l'embedding
    for n in noeuds:
        n.excluded_embed_metadata_keys = ["chemin_image", "description", "source"]
        n.excluded_llm_metadata_keys = ["chemin_image", "description"]

    progression(f"Calcul des embeddings et stockage de {len(noeuds)} éléments dans PGVector…")
    vider_index()
    VectorStoreIndex(
        noeuds,
        storage_context=StorageContext.from_defaults(vector_store=store(config.TABLE_CHUNKS, config.EMBED_DIM)),
        embed_model=modeles.embeddings_texte(),
        show_progress=False,
    )
    store(config.TABLE_CLIP, config.CLIP_DIM).add(noeuds_clip)

    compte = {"passages": sum(n.metadata["type"] == "texte" for n in noeuds),
              "tableaux": len(contenu["tableaux"]), "images": len(contenu["images"])}
    progression(f"Indexation terminée : {compte}")
    return compte


def statistiques():
    """Nombre d'éléments indexés par type (pour l'interface)."""
    url = f"postgresql://{config.PG_USER}:{config.PG_PASSWORD}@{config.PG_HOST}:{config.PG_PORT}/{config.PG_DB}"
    try:
        with create_engine(url).connect() as connexion:
            lignes = connexion.execute(text(
                f"SELECT metadata_->>'type', count(*) FROM data_{config.TABLE_CHUNKS} GROUP BY 1")).all()
        return {type_: n for type_, n in lignes}
    except Exception:
        return {}
