"""Recherche dans PGVector : passages, tableaux, figures (texte ou photo).

Recherche hybride pour le texte : recherche vectorielle (nomic-embed-text) + recherche plein texte de
PostgreSQL (mots exacts : références, tailles de carcasse, termes techniques), fusionnées par
Reciprocal Rank Fusion (RRF). Les termes anglais du glossaire sont ajoutés à la requête.

Chaque fonction accepte un filtre optionnel « source » (nom du PDF) pour ne chercher que dans un manuel.
"""
import re
from functools import lru_cache
from pathlib import Path

from llama_index.core import VectorStoreIndex
from llama_index.core.vector_stores import MetadataFilter, MetadataFilters, VectorStoreQuery
from sqlalchemy import text

from rag import config, modeles
from rag.glossaire import enrichir
from rag.indexation import _moteur, store

RRF_K = 60                 # constante usuelle de Reciprocal Rank Fusion : score = somme de 1 / (60 + rang)
PROFONDEUR = 30            # nombre de candidats pris dans chaque classement avant la fusion
LANGUE_FTS = "english"     # les manuels sont en anglais


@lru_cache
def _index():
    return VectorStoreIndex.from_vector_store(store(config.TABLE_CHUNKS, config.EMBED_DIM),
                                              embed_model=modeles.embeddings_texte())


def nom_manuel(source):
    """Nom court du manuel affiché dans les citations : la référence en tête du nom du fichier
    (« MN414_0224.pdf » → « MN414 », « f00637-frame-mounted….pdf » → « f00637 ») ; à défaut, le premier mot
    (« attention_is_all_you_need.pdf » → « Attention »)."""
    nom = Path(source or "document").stem
    if reference := re.match(r"[A-Za-z]{1,4}\d{3,}", nom):
        return reference.group(0)
    return re.split(r"[_\-\s]+", nom)[0].capitalize()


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


def _vectorielle(requete, k, type_=None, source=None):
    retriever = _index().as_retriever(similarity_top_k=k, filters=_filtres(type_, source))
    return [(r.node.node_id, {"texte": r.node.get_content(), **r.node.metadata})
            for r in retriever.retrieve(requete)]


def _plein_texte(requete, k, type_=None, source=None):
    """Recherche plein texte PostgreSQL.
    - Les mots vides français (« de », « un », « pour »…) sont retirés : la configuration anglaise les
      garde, et ils retrouveraient les descriptions de figures, écrites en français.
    - Les mots restants sont reliés par OU (et non ET) : une question en langage naturel contient des
      mots absents du bon passage.
    - ts_rank normalisé par le logarithme de la longueur (option 1) : un long passage qui répète un mot
      courant (« motor ») ne passe pas devant un tableau court qui contient les mots exacts."""
    sql = f"""
        WITH mots AS (SELECT string_agg(m, ' ') AS t
                      FROM unnest(regexp_split_to_array(:requete, '[^[:alnum:]\\-\\.]+')) AS m
                      WHERE to_tsvector('french', m) <> ''::tsvector),
             q AS (SELECT NULLIF(replace(plainto_tsquery(:langue, mots.t)::text, '&', '|'), '')::tsquery AS q
                   FROM mots)
        SELECT node_id, text, metadata_
        FROM data_{config.TABLE_CHUNKS}, q
        WHERE q.q IS NOT NULL AND to_tsvector(:langue, text) @@ q.q
          AND (CAST(:type_ AS text) IS NULL OR metadata_->>'type' = :type_)
          AND (CAST(:source AS text) IS NULL OR metadata_->>'source' = :source)
        ORDER BY ts_rank(to_tsvector(:langue, text), q.q, 1) DESC
        LIMIT :k"""
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(sql), {"langue": LANGUE_FTS, "requete": requete, "type_": type_,
                                               "source": source, "k": k}).all()
    return [(node_id, {"texte": texte, **(meta or {})}) for node_id, texte, meta in lignes]


def fusion_rrf(*classements, k_rrf=RRF_K):
    """Reciprocal Rank Fusion : chaque élément reçoit la somme de 1 / (k_rrf + rang) sur les classements."""
    scores, elements = {}, {}
    for classement in classements:
        for rang, (cle, element) in enumerate(classement, start=1):
            scores[cle] = scores.get(cle, 0) + 1 / (k_rrf + rang)
            elements.setdefault(cle, element)
    ordre = sorted(scores, key=scores.get, reverse=True)
    return [{**elements[cle], "score": round(scores[cle], 4)} for cle in ordre]


def rechercher(question, k=4, type_=None, source=None, autres=()):
    """Les k éléments les plus pertinents (recherche hybride). type_ : 'texte', 'tableau' ou 'image'.

    autres : autres formulations de la même question (traduction anglaise, requête écrite par l'agent).
    Chaque formulation donne un classement vectoriel et un classement plein texte ; tous sont fusionnés
    par RRF, si bien qu'un extrait bien classé par une seule formulation n'est pas perdu."""
    requetes = list(dict.fromkeys(r.strip() for r in (question, *autres) if r and r.strip()))
    profondeur = max(PROFONDEUR, k)
    classements = []
    for requete in map(enrichir, requetes):
        classements += [_vectorielle(requete, profondeur, type_, source),
                        _plein_texte(requete, profondeur, type_, source)]
    return fusion_rrf(*classements)[:k]


def similarite_max(requetes, source=None, k=3):
    """Similarité cosinus la plus haute entre une des formulations et les extraits indexés (hors dépannage),
    pour juger si la question porte sur les manuels."""
    meilleure = 0.0
    for requete in requetes:
        if requete and requete.strip():
            retriever = _index().as_retriever(similarity_top_k=k, filters=_filtres(None, source))
            meilleure = max([meilleure] + [r.score or 0.0 for r in retriever.retrieve(enrichir(requete))])
    return meilleure


@lru_cache
def _vocabulaire_corpus():
    """Mots (racines anglaises) des textes et tableaux des manuels (les descriptions de figures, en français,
    sont exclues)."""
    with _moteur().connect() as connexion:
        return {mot for (mot,) in connexion.execute(text(
            f"SELECT word FROM ts_stat('SELECT to_tsvector(''english'', text) FROM data_{config.TABLE_CHUNKS} "
            f"WHERE metadata_->>''type'' IN (''texte'', ''tableau'')')"))}


def mots_du_corpus(question):
    """Mots de la question (3 lettres ou plus) qui existent dans les manuels, par ex. « seal carrier »
    laissé en anglais dans une question en français."""
    mots = set()
    with _moteur().connect() as connexion:
        for mot in set(re.findall(r"[A-Za-z]{3,}", question.lower())):
            racine = connexion.execute(text("SELECT to_tsvector('english', :m)::text"), {"m": mot}).scalar()
            racine = re.findall(r"'([^']+)'", racine or "")
            if racine and racine[0] in _vocabulaire_corpus() and connexion.execute(
                    text("SELECT to_tsvector('french', :m) <> ''::tsvector"), {"m": mot}).scalar():
                mots.add(mot)
    return mots


def manuels_avec_termes(termes):
    """Manuels dont au moins un extrait contient TOUS les termes (recherche plein texte en ET)."""
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(
            f"SELECT metadata_->>'source', count(*) FROM data_{config.TABLE_CHUNKS} "
            f"WHERE to_tsvector(:langue, text) @@ plainto_tsquery(:langue, :t) "
            f"AND metadata_->>'type' <> 'depannage' GROUP BY 1 ORDER BY 2 DESC"),
            {"langue": LANGUE_FTS, "t": " ".join(sorted(termes))}).all()
    return [source for source, _ in lignes]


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
