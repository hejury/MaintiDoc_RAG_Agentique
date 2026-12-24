"""Étape 3 — Embeddings et indexation dans PGVector, pour plusieurs manuels.

Table « chunks » (768 dimensions, nomic-embed-text) :
    passages de texte découpés, tableaux en Markdown, descriptions des images.
Table « images_clip » (512 dimensions, CLIP) :
    une ligne par image, pour chercher une figure avec du texte ou avec une photo.
Chaque ligne garde ses métadonnées : type, source (nom du PDF), page, légende, chemin de l'image.

Ajouter un PDF ne touche pas aux autres manuels : on ne remplace que les lignes de même « source ».
Les descriptions d'images sont gardées dans data/descriptions.json pour ne jamais les refaire.
"""
import hashlib
import json
import os
import time
from functools import lru_cache
from pathlib import Path

from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.schema import MetadataMode, TextNode
from llama_index.vector_stores.postgres import PGVectorStore
from sqlalchemy import create_engine, text

from rag import config, modeles
from rag.extraction import extraire_tout

FICHIER_DESCRIPTIONS = config.RACINE / "data" / "descriptions.json"
TABLES = ((config.TABLE_CHUNKS, config.EMBED_DIM), (config.TABLE_CLIP, config.CLIP_DIM))


def store(table, dimension):
    return PGVectorStore.from_params(
        host=config.PG_HOST, port=config.PG_PORT, user=config.PG_USER, password=config.PG_PASSWORD,
        database=config.PG_DB, table_name=table, embed_dim=dimension,
    )


@lru_cache
def _moteur():
    url = f"postgresql://{config.PG_USER}:{config.PG_PASSWORD}@{config.PG_HOST}:{config.PG_PORT}/{config.PG_DB}"
    return create_engine(url)


def _tables_existantes(connexion):
    """Tables LlamaIndex (préfixées par « data_ ») déjà créées dans la base."""
    noms = connexion.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars()
    return {nom for nom in noms if nom.startswith("data_")}


def vider_index():
    """Supprimer les tables de tous les manuels. N'est plus appelé automatiquement."""
    with _moteur().begin() as connexion:
        for table, _ in TABLES:
            connexion.execute(text(f"DROP TABLE IF EXISTS data_{table}"))


def supprimer_manuel(source):
    """Supprimer les lignes d'un seul manuel (metadata « source ») dans les deux tables."""
    supprimees = 0
    with _moteur().begin() as connexion:
        existantes = _tables_existantes(connexion)
        for table, _ in TABLES:
            if f"data_{table}" in existantes:
                supprimees += connexion.execute(
                    text(f"DELETE FROM data_{table} WHERE metadata_->>'source' = :source"),
                    {"source": source}).rowcount
    return supprimees


# ---------- Descriptions d'images (cache sur disque) ----------
def _empreinte(chemin):
    return hashlib.sha256(Path(chemin).read_bytes()).hexdigest()[:16]


def _charger_descriptions():
    if FICHIER_DESCRIPTIONS.exists():
        return json.loads(FICHIER_DESCRIPTIONS.read_text(encoding="utf-8"))
    return {}


def _sauver_descriptions(descriptions):
    """Écriture dans un fichier temporaire puis remplacement : le fichier n'est jamais à moitié écrit."""
    FICHIER_DESCRIPTIONS.parent.mkdir(parents=True, exist_ok=True)
    temporaire = FICHIER_DESCRIPTIONS.with_suffix(".json.tmp")
    temporaire.write_text(json.dumps(descriptions, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporaire, FICHIER_DESCRIPTIONS)


def _decrire(meta, descriptions, decrire):
    """Description de l'image : reprise du cache si l'image n'a pas changé, sinon modèle vision."""
    if not decrire:
        return "", "non décrite"
    cle = f"{Path(meta['chemin_image']).name}#{_empreinte(meta['chemin_image'])}"
    if cle in descriptions:
        return descriptions[cle]["description"], "déjà décrite"
    description = modeles.decrire_image(meta["chemin_image"], meta["legende"])
    descriptions[cle] = {"description": description, "legende": meta["legende"], "source": meta["source"]}
    _sauver_descriptions(descriptions)             # tout de suite : une interruption ne perd rien
    return description, "décrite"


# ---------- Indexation ----------
def indexer_pdf(chemin_pdf, decrire=True, progression=print):
    """Extraire, vectoriser et stocker un PDF, en remplaçant seulement ses propres lignes.

    Renvoie le nombre d'éléments par type et la durée de chaque image.
    """
    debut = time.time()
    source = Path(chemin_pdf).name
    progression(f"{source} : extraction du texte, des tableaux et des images…")
    contenu = extraire_tout(chemin_pdf)

    # 1. Texte découpé en chunks (avec chevauchement pour ne pas couper une idée)
    splitter = SentenceSplitter(chunk_size=512, chunk_overlap=64)
    noeuds = splitter.get_nodes_from_documents(contenu["texte"])

    # 2. Tableaux : un nœud par tableau, non découpé, pour garder sa structure
    noeuds += [TextNode(text=d.text, metadata=d.metadata) for d in contenu["tableaux"]]

    # 3. Images : description par le modèle vision → texte indexé + vecteur CLIP
    descriptions = _charger_descriptions()
    noeuds_clip, durees = [], []
    images = contenu["images"]
    for i, image in enumerate(images, start=1):
        debut_image = time.time()
        meta = image.metadata
        description, etat = _decrire(meta, descriptions, decrire)
        meta = {**meta, "description": description}
        noeuds.append(TextNode(text=f"{meta['legende']}\nDescription de la figure : {description}", metadata=meta))
        noeuds_clip.append(TextNode(text=meta["legende"], metadata=meta,
                                    embedding=modeles.clip_image(meta["chemin_image"])))
        duree = round(time.time() - debut_image, 1)
        durees.append({"page": meta["page"], "image": Path(meta["chemin_image"]).name, "etat": etat, "duree": duree})
        progression(f"Image {i}/{len(images)} (p. {meta['page']}) : {etat}, {duree} s")

    # Les chemins et descriptions ne doivent pas entrer dans le calcul de l'embedding
    for n in noeuds:
        n.excluded_embed_metadata_keys = ["chemin_image", "description", "source"]
        n.excluded_llm_metadata_keys = ["chemin_image", "description"]

    # 4. Embeddings calculés AVANT de toucher à la base : en cas d'erreur, l'ancien index reste intact
    progression(f"Calcul des embeddings de {len(noeuds)} éléments…")
    vecteurs = modeles.embeddings_texte().get_text_embedding_batch(
        [n.get_content(metadata_mode=MetadataMode.EMBED) for n in noeuds])
    for n, vecteur in zip(noeuds, vecteurs):
        n.embedding = vecteur

    # 5. Remplacer seulement les lignes de ce manuel, puis ajouter les nouvelles
    anciennes = supprimer_manuel(source)
    store(config.TABLE_CHUNKS, config.EMBED_DIM).add(noeuds)
    store(config.TABLE_CLIP, config.CLIP_DIM).add(noeuds_clip)

    compte = {"passages": sum(n.metadata["type"] == "texte" for n in noeuds),
              "tableaux": len(contenu["tableaux"]), "images": len(images),
              "remplacees": anciennes, "duree": round(time.time() - debut, 1), "durees_images": durees}
    progression(f"{source} indexé en {compte['duree']} s : {compte['passages']} passages, "
                f"{compte['tableaux']} tableaux, {compte['images']} images"
                + (f" ({anciennes} anciennes lignes remplacées)" if anciennes else ""))
    return compte


# ---------- Statistiques ----------
def manuels_indexes():
    """{nom du PDF: {"texte": n, "tableau": n, "image": n, "clip": n}} pour chaque manuel indexé."""
    try:
        with _moteur().connect() as connexion:
            existantes = _tables_existantes(connexion)
            resultat = {}
            if f"data_{config.TABLE_CHUNKS}" in existantes:
                for source, type_, n in connexion.execute(text(
                        f"SELECT metadata_->>'source', metadata_->>'type', count(*) "
                        f"FROM data_{config.TABLE_CHUNKS} GROUP BY 1, 2")):
                    resultat.setdefault(source, {})[type_] = n
            if f"data_{config.TABLE_CLIP}" in existantes:
                for source, n in connexion.execute(text(
                        f"SELECT metadata_->>'source', count(*) FROM data_{config.TABLE_CLIP} GROUP BY 1")):
                    resultat.setdefault(source, {})["clip"] = n
        return dict(sorted(resultat.items()))
    except Exception:
        return {}


def statistiques(source=None):
    """Nombre d'éléments indexés par type, pour un manuel ou pour tous (pour l'interface)."""
    total = {}
    for nom, compte in manuels_indexes().items():
        if source in (None, nom):
            for type_, n in compte.items():
                total[type_] = total.get(type_, 0) + n
    return total
