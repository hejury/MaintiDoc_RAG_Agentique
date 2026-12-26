"""Étape 3 — Embeddings et indexation dans PGVector, pour plusieurs manuels.

Table « chunks » (768 dimensions, nomic-embed-text) :
    passages de texte découpés, tableaux en Markdown, descriptions des images.
Table « images_clip » (512 dimensions, CLIP) :
    une ligne par image, pour chercher une figure avec du texte ou avec une photo.
Chaque ligne garde ses métadonnées : type, source (nom du PDF), page, légende, chemin de l'image, et celles
de son document (data/corpus/documents.json, rag/documents.py) : document_id, titre, version, famille, modele,
allowed_groups, plus un element_id stable. Le texte indexé des passages et des tableaux commence par une ligne
de contexte (référence, version, équipement, titre de section).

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
from llama_index.core.schema import MetadataMode, NodeRelationship, RelatedNodeInfo, TextNode
from llama_index.vector_stores.postgres import PGVectorStore
from sqlalchemy import create_engine, text

from rag import config, modeles
from rag.documents import CLES_HORS_EMBEDDING, avec_contexte, fiche, metadonnees, section
from rag.extraction import extraire_tout

FICHIER_DESCRIPTIONS = config.RACINE / "data" / "descriptions.json"
TABLES = ((config.TABLE_CHUNKS, config.EMBED_DIM), (config.TABLE_CLIP, config.CLIP_DIM))
# Délai maximal : une requête SQL de plus de 60 s est annulée par PostgreSQL (au lieu de bloquer le test),
# et une connexion impossible échoue après 10 s.
OPTIONS_CONNEXION = {"connect_args": {"options": "-c statement_timeout=60000", "connect_timeout": 10}}


def store(table, dimension):
    return PGVectorStore.from_params(
        host=config.PG_HOST, port=config.PG_PORT, user=config.PG_USER, password=config.PG_PASSWORD,
        database=config.PG_DB, table_name=table, embed_dim=dimension, create_engine_kwargs=OPTIONS_CONNEXION,
    )


@lru_cache
def _moteur():
    url = f"postgresql://{config.PG_USER}:{config.PG_PASSWORD}@{config.PG_HOST}:{config.PG_PORT}/{config.PG_DB}"
    return create_engine(url, **OPTIONS_CONNEXION)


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


# ---------- Texte des images lu par OCR (cache sur disque, non versionné : c'est le texte des manuels) ----------
FICHIER_OCR = config.CACHE / "ocr.json"
MOTS_MIN_OCR = 40          # au-dessous, l'image est un schéma avec quelques repères : l'OCR n'apporte rien


def _charger_ocr():
    return json.loads(FICHIER_OCR.read_text(encoding="utf-8")) if FICHIER_OCR.exists() else {}


def _lire_ocr(meta, textes_ocr):
    """Lignes lues par l'OCR : reprises du cache si l'image n'a pas changé."""
    cle = f"{Path(meta['chemin_image']).name}#{_empreinte(meta['chemin_image'])}"
    if cle in textes_ocr:
        return textes_ocr[cle], "en cache"
    textes_ocr[cle] = modeles.lire_texte_image(meta["chemin_image"])
    temporaire = FICHIER_OCR.with_suffix(".json.tmp")
    temporaire.write_text(json.dumps(textes_ocr, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporaire, FICHIER_OCR)
    return textes_ocr[cle], "lu"


def _beaucoup_de_texte(lignes):
    """Une image « contient un tableau ou beaucoup de texte » si l'OCR y lit au moins MOTS_MIN_OCR mots."""
    return sum(len(ligne.split()) for ligne in lignes) >= MOTS_MIN_OCR


def creer_index_plein_texte():
    """Index GIN de la recherche plein texte (même expression que dans rag.recherche)."""
    with _moteur().begin() as connexion:
        if f"data_{config.TABLE_CHUNKS}" in _tables_existantes(connexion):
            connexion.execute(text(f"CREATE INDEX IF NOT EXISTS data_{config.TABLE_CHUNKS}_fts ON "
                                   f"data_{config.TABLE_CHUNKS} USING gin (to_tsvector('english', text))"))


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

    # 3. Images : description par le modèle vision, puis (modèles Ollama déchargés) texte lu par l'OCR
    #    et vecteur CLIP. Indexés : légende + description, et le texte OCR si l'image contient beaucoup de texte.
    descriptions, textes_ocr = _charger_descriptions(), _charger_ocr()
    noeuds_clip, durees = [], []
    images = contenu["images"]
    decrites = []
    for i, image in enumerate(images, start=1):
        debut_image = time.time()
        description, etat = _decrire(image.metadata, descriptions, decrire)
        decrites.append((image.metadata, description, etat, time.time() - debut_image))
        if etat == "décrite":
            progression(f"Image {i}/{len(images)} (p. {image.metadata['page']}) : décrite")
    modeles.decharger_ollama()                     # 8 Go de RAM : libérer le LLM avant l'OCR et CLIP
    decoupe_ocr = SentenceSplitter(chunk_size=200, chunk_overlap=20, paragraph_separator="\n")
    for i, (meta, description, etat, duree_description) in enumerate(decrites, start=1):
        debut_image = time.time()
        lignes_ocr, etat_ocr = _lire_ocr(meta, textes_ocr)
        texte_ocr = "\n".join(lignes_ocr) if _beaucoup_de_texte(lignes_ocr) else ""
        meta = {**meta, "description": description}
        noeuds.append(TextNode(text=f"{meta['legende']}\nDescription de la figure : {description}", metadata=meta))
        # Texte lu par l'OCR : en petits morceaux (un tableau entier dépasserait l'extrait donné au LLM),
        # chacun rattaché à sa figure (type image, même page, même chemin) pour pouvoir l'afficher.
        for morceau in decoupe_ocr.split_text(texte_ocr) if texte_ocr else []:
            noeuds.append(TextNode(text=f"{meta['legende']}, texte lu par OCR :\n{morceau}",
                                   metadata={**meta, "ocr": True}))
        noeuds_clip.append(TextNode(text=meta["legende"], metadata=meta,
                                    embedding=modeles.clip_image(meta["chemin_image"])))
        duree = round(duree_description + time.time() - debut_image, 1)
        durees.append({"page": meta["page"], "image": Path(meta["chemin_image"]).name, "etat": etat,
                       "ocr": len(texte_ocr.split()), "duree": duree})
        progression(f"Image {i}/{len(images)} (p. {meta['page']}) : {etat}, OCR {etat_ocr}"
                    f"{f' ({len(texte_ocr.split())} mots gardés)' if texte_ocr else ''}, {duree} s")

    # Métadonnées du document, contexte en tête des passages et des tableaux (rag/documents.py)
    for n in noeuds:
        preparer_noeud(n)
    for n in noeuds_clip:
        preparer_noeud(n, table="clip")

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
    creer_index_plein_texte()
    from rag.depannage import indexer_depannage      # tableaux de dépannage : lignes structurées et traduites
    symptomes = indexer_depannage(source, progression)

    compte = {"passages": sum(n.metadata["type"] == "texte" for n in noeuds),
              "tableaux": len(contenu["tableaux"]), "images": len(images),
              "morceaux_ocr": sum(bool(n.metadata.get("ocr")) for n in noeuds), "depannage": len(symptomes),
              "remplacees": anciennes, "duree": round(time.time() - debut, 1), "durees_images": durees}
    progression(f"{source} indexé en {compte['duree']} s : {compte['passages']} passages, "
                f"{compte['tableaux']} tableaux, {compte['images']} images, {compte['morceaux_ocr']} morceaux OCR"
                + (f" ({anciennes} anciennes lignes remplacées)" if anciennes else ""))
    return compte


def preparer_noeud(noeud, table="chunks"):
    """Ajoute à un nœud les métadonnées de son document et son element_id ; met la ligne de contexte en tête
    du texte d'un passage ou d'un tableau. Les nouvelles clés restent hors de l'embedding, qui voit le texte
    (avec son contexte) et les mêmes métadonnées qu'avant (type, page, légende)."""
    meta, source = noeud.metadata, noeud.metadata.get("source")
    if table != "clip" and meta.get("type") in ("texte", "tableau"):
        meta["section"] = section(source, meta.get("page"), noeud.text, meta["type"])
        texte = avec_contexte(noeud.text, source, meta["section"])
    else:
        texte = noeud.text
    noeud.metadata = metadonnees(source, meta, noeud.text, table)
    noeud.text = texte
    # LlamaIndex écrit « document_id » d'après le document parent : on le relie au document de documents.json
    noeud.relationships[NodeRelationship.SOURCE] = RelatedNodeInfo(node_id=fiche(source)["document_id"])
    noeud.excluded_embed_metadata_keys = list(CLES_HORS_EMBEDDING)
    noeud.excluded_llm_metadata_keys = list(CLES_HORS_EMBEDDING)
    return noeud


# ---------- Statistiques ----------
def manuels_indexes(profil=None):
    """{nom du PDF: {"texte": n, "tableau": n, "image": n, "ocr": n, "clip": n}} pour chaque manuel indexé que
    le profil peut voir (condition d'accès dans la requête SQL). Sans profil : {}."""
    from rag.acces import clause
    condition, parametres = clause(profil)
    if condition == "FALSE":
        return {}
    try:
        with _moteur().connect() as connexion:
            existantes = _tables_existantes(connexion)
            resultat = {}
            if f"data_{config.TABLE_CHUNKS}" in existantes:
                for source, type_, n in connexion.execute(text(
                        f"SELECT metadata_->>'source', CASE WHEN metadata_->>'ocr' = 'true' THEN 'ocr' "
                        f"ELSE metadata_->>'type' END, count(*) "
                        f"FROM data_{config.TABLE_CHUNKS} WHERE {condition} GROUP BY 1, 2"), parametres):
                    resultat.setdefault(source, {})[type_] = n
            if f"data_{config.TABLE_CLIP}" in existantes:
                for source, n in connexion.execute(text(
                        f"SELECT metadata_->>'source', count(*) FROM data_{config.TABLE_CLIP} WHERE {condition} "
                        f"GROUP BY 1"), parametres):
                    resultat.setdefault(source, {})["clip"] = n
        return dict(sorted(resultat.items()))
    except Exception:
        return {}


def statistiques(source=None, profil=None):
    """Nombre d'éléments indexés par type, pour un manuel ou pour tous (pour l'interface)."""
    total = {}
    for nom, compte in manuels_indexes(profil).items():
        if source in (None, nom):
            for type_, n in compte.items():
                total[type_] = total.get(type_, 0) + n
    return total
