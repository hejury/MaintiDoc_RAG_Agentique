"""Métadonnées, droits et contexte sur les lignes déjà indexées, sans refaire l'extraction, l'OCR ni les
descriptions d'images.

Lancer :  uv run python scripts/metadonnees.py        (sauvegarder la base avant : voir README)

Pour chaque ligne des tables data_chunks et data_images_clip :
- métadonnées du document lues dans data/corpus/documents.json (rag/documents.py) : document_id, titre,
  version, famille, modele, allowed_groups, plus element_id (stable) ;
- passages et tableaux : ligne de contexte « Reference | Version | Equipment | Section » en tête du texte, puis
  nouvel embedding (nomic-embed-text, même composition qu'à l'indexation : rag.indexation.preparer_noeud).
Les figures, le dépannage et CLIP gardent leur texte et leur vecteur. Le script peut être relancé : le texte du
manuel est relu sans l'ancienne ligne de contexte, et un embedding n'est recalculé que si le texte change.
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from llama_index.core.schema import MetadataMode, TextNode           # noqa: E402
from sqlalchemy import text                                          # noqa: E402

from rag import config, modeles                                      # noqa: E402
from rag.documents import CLES_HORS_EMBEDDING, avec_contexte, fiche, metadonnees, sans_contexte, section  # noqa: E402
from rag.indexation import _moteur                                   # noqa: E402

INTERNES = ("_node_content", "_node_type", "document_id", "doc_id", "ref_doc_id")


def texte_embedding(texte, meta):
    """Texte donné au modèle d'embedding : métadonnées hors CLES_HORS_EMBEDDING (type, page, légende) + texte."""
    noeud = TextNode(text=texte, metadata=meta, excluded_embed_metadata_keys=list(CLES_HORS_EMBEDDING))
    return noeud.get_content(metadata_mode=MetadataMode.EMBED)


def nouvelle_ligne(texte, meta, table):
    """(texte, métadonnées) d'une ligne, avec le document, l'element_id et le contexte."""
    propres = {c: v for c, v in meta.items() if c not in INTERNES}
    source = propres.get("source")
    original = sans_contexte(texte)
    if table == "chunks" and propres.get("type") in ("texte", "tableau"):
        propres["section"] = section(source, propres.get("page"), original, propres["type"])
        texte = avec_contexte(original, source, propres["section"])
    propres = metadonnees(source, propres, original, "clip" if table == "clip" else "chunks")
    noeud = json.loads(meta.get("_node_content") or "{}")
    document_id = fiche(source)["document_id"]
    if noeud:
        noeud["metadata"] = propres
        noeud["excluded_embed_metadata_keys"] = list(CLES_HORS_EMBEDDING)
        noeud["excluded_llm_metadata_keys"] = list(CLES_HORS_EMBEDDING)
    return texte, {**propres, "_node_content": json.dumps(noeud), "_node_type": meta.get("_node_type", "TextNode"),
                   "document_id": document_id, "doc_id": document_id, "ref_doc_id": document_id}


def main():
    debut = time.time()
    with _moteur().connect() as connexion:
        lignes = {table: connexion.execute(text(f"SELECT id, text, metadata_ FROM data_{nom} ORDER BY id")).all()
                  for table, nom in (("chunks", config.TABLE_CHUNKS), ("clip", config.TABLE_CLIP))}
    mises_a_jour, a_vectoriser = [], []
    for table, rangees in lignes.items():
        vus = Counter()
        for identifiant, texte, meta in rangees:
            nouveau_texte, nouvelle_meta = nouvelle_ligne(texte, meta, table)
            vus[nouvelle_meta["element_id"]] += 1                  # même contenu deux fois sur une page : -2, -3…
            if vus[nouvelle_meta["element_id"]] > 1:
                nouvelle_meta["element_id"] += f"-{vus[nouvelle_meta['element_id']]}"
            mises_a_jour.append((table, identifiant, nouveau_texte, nouvelle_meta))
            if nouveau_texte != texte:
                a_vectoriser.append(len(mises_a_jour) - 1)
    print(f"{sum(map(len, lignes.values()))} lignes ; {len(a_vectoriser)} passages et tableaux à revectoriser", flush=True)

    debut_vecteurs = time.time()
    textes = [texte_embedding(mises_a_jour[i][2], {c: v for c, v in mises_a_jour[i][3].items() if c not in INTERNES})
              for i in a_vectoriser]
    vecteurs = modeles.embeddings_texte().get_text_embedding_batch(textes, show_progress=False) if textes else []
    nouveaux = dict(zip(a_vectoriser, vecteurs))
    duree_vecteurs = time.time() - debut_vecteurs

    with _moteur().begin() as connexion:                      # une seule transaction : tout ou rien
        for i, (table, identifiant, texte, meta) in enumerate(mises_a_jour):
            nom = config.TABLE_CHUNKS if table == "chunks" else config.TABLE_CLIP
            if i in nouveaux:
                connexion.execute(text(f"UPDATE data_{nom} SET text = :t, metadata_ = CAST(:m AS json), "
                                       f"embedding = CAST(:v AS vector) WHERE id = :id"),
                                  {"t": texte, "m": json.dumps(meta, ensure_ascii=False), "id": identifiant,
                                   "v": "[" + ",".join(f"{x:.8g}" for x in nouveaux[i]) + "]"})
            else:
                connexion.execute(text(f"UPDATE data_{nom} SET metadata_ = CAST(:m AS json) WHERE id = :id"),
                                  {"m": json.dumps(meta, ensure_ascii=False), "id": identifiant})
    types = Counter((t, m.get("type")) for t, _, _, m in mises_a_jour)
    print(f"Lignes mises à jour : {dict(types)}")
    print(f"Embeddings recalculés : {len(nouveaux)} en {duree_vecteurs:.1f} s ; total {time.time() - debut:.1f} s")


if __name__ == "__main__":
    main()
