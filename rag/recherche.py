"""Recherche dans PGVector : passages, tableaux, figures (texte ou photo).

Recherche hybride pour le texte : recherche vectorielle (nomic-embed-text) + recherche plein texte de
PostgreSQL (mots exacts : références, tailles de carcasse, termes techniques), fusionnées par
Reciprocal Rank Fusion (RRF). Les termes anglais du glossaire sont ajoutés à la requête.

Chaque fonction accepte un filtre optionnel « source » (nom du PDF) pour ne chercher que dans un manuel.

Droits d'accès (rag/acces.py) : chaque fonction prend le profil de l'utilisateur. Sa condition est placée dans
le WHERE de chaque requête SQL, vectorielle (ORDER BY distance) comme plein texte (ORDER BY ts_rank) : le
classement ne voit que les lignes autorisées. Sans profil, aucun résultat.
"""
import re
from functools import lru_cache

from sqlalchemy import text

from rag.injection import neutraliser
from rag import config, modeles, reranker
from rag.acces import clause
from rag.documents import libelle, nom_court, sans_contexte
from rag.glossaire import enrichir
from rag.indexation import _moteur

RRF_K = 60                 # constante usuelle de Reciprocal Rank Fusion : score = somme de 1 / (60 + rang)
PROFONDEUR = 30            # nombre de candidats pris dans chaque classement avant la fusion
LANGUE_FTS = "english"     # les manuels sont en anglais


def nom_manuel(source):
    """Nom court du manuel : la référence (« MN414_0224.pdf » → « MN414 », « f00637-frame-….pdf » → « f00637 ») ;
    à défaut, le premier mot (« attention_is_all_you_need.pdf » → « Attention »). Voir rag/documents.py."""
    return nom_court(source)


def citation(resultat):
    """Citation construite à partir des métadonnées : « [MN403, p. 9] », « [MTR205 v2, p. 2] » quand la référence
    existe en plusieurs versions (comme dans la liste des documents)."""
    return f"[{libelle(resultat.get('source'))}, p. {resultat.get('page')}]"


def resoudre_citation(nom, page, sources):
    """Extrait cité par « [nom, p. N] » parmi les sources, ou None. « MTR205 v2 » désigne cette version ; un nom
    sans version (« MTR205 ») ne vaut que s'il ne désigne qu'un seul document à cette page ; un nom long
    (« MN414_0224 ») est ramené à la référence."""
    nom = " ".join(nom.split()).lower()
    page = int(page)
    a_la_page = [s for s in sources if int(s.get("page") or 0) == page]
    exacts = [s for s in a_la_page if libelle(s.get("source")).lower() == nom]
    if exacts:
        return exacts[0]
    court = nom_court(nom + ".pdf").lower()
    meme_reference = [s for s in a_la_page if nom_court(s.get("source")).lower() == court]
    return meme_reference[0] if len({s.get("source") for s in meme_reference}) == 1 else None


def citations(resultats):
    """Citations uniques, dans l'ordre d'apparition des sources."""
    return list(dict.fromkeys(citation(r) for r in resultats))


CLES_INTERNES = {"_node_content", "_node_type", "doc_id", "ref_doc_id"}       # métadonnées de LlamaIndex


def _resultat(texte, meta):
    """Ligne de la base → résultat : texte du manuel (sans la ligne de contexte) et métadonnées. Une phrase qui
    s'adresse à l'assistant (consigne cachée dans un document) est retirée : rag/injection.py."""
    return {"texte": neutraliser(sans_contexte(texte)), **{c: v for c, v in (meta or {}).items() if c not in CLES_INTERNES}}


def _vecteur_sql(vecteur):
    return "[" + ",".join(f"{x:.8g}" for x in vecteur) + "]"


def _proches(table, vecteur, k, profil, type_=None, source=None):
    """[(node_id, texte, métadonnées, similarité cosinus)] : les k lignes les plus proches PARMI celles que le
    profil peut voir (la condition d'accès est dans le WHERE, avant le ORDER BY)."""
    condition, parametres = clause(profil)
    if condition == "FALSE":
        return []
    sql = f"""
        SELECT node_id, text, metadata_, 1 - (embedding <=> CAST(:v AS vector)) AS similarite
        FROM data_{table}
        WHERE {condition}
          AND (CAST(:type_ AS text) IS NULL OR metadata_->>'type' = :type_)
          AND (CAST(:source AS text) IS NULL OR metadata_->>'source' = :source)
        ORDER BY embedding <=> CAST(:v AS vector)
        LIMIT :k"""
    with _moteur().connect() as connexion:
        return connexion.execute(text(sql), {"v": _vecteur_sql(vecteur), "type_": type_, "source": source,
                                             "k": k, **parametres}).all()


def _vectorielle(requete, k, type_=None, source=None, profil=None):
    vecteur = modeles.embedding_requete(requete)
    return [(node_id, _resultat(texte, meta))
            for node_id, texte, meta, _ in _proches(config.TABLE_CHUNKS, vecteur, k, profil, type_, source)]


def _plein_texte(requete, k, type_=None, source=None, profil=None):
    """Recherche plein texte PostgreSQL.
    - Les mots vides français (« de », « un », « pour »…) sont retirés : la configuration anglaise les
      garde, et ils retrouveraient les descriptions de figures, écrites en français.
    - Les mots restants sont reliés par OU (et non ET) : une question en langage naturel contient des
      mots absents du bon passage.
    - ts_rank normalisé par le logarithme de la longueur (option 1) : un long passage qui répète un mot
      courant (« motor ») ne passe pas devant un tableau court qui contient les mots exacts."""
    condition, parametres = clause(profil)
    if condition == "FALSE":
        return []
    sql = f"""
        WITH mots AS (SELECT string_agg(m, ' ') AS t
                      FROM unnest(regexp_split_to_array(:requete, '[^[:alnum:]\\-\\.]+')) AS m
                      WHERE to_tsvector('french', m) <> ''::tsvector),
             q AS (SELECT NULLIF(replace(plainto_tsquery(:langue, mots.t)::text, '&', '|'), '')::tsquery AS q
                   FROM mots)
        SELECT node_id, text, metadata_
        FROM data_{config.TABLE_CHUNKS}, q
        WHERE q.q IS NOT NULL AND to_tsvector(:langue, text) @@ q.q AND {condition}
          AND (CAST(:type_ AS text) IS NULL OR metadata_->>'type' = :type_)
          AND (CAST(:source AS text) IS NULL OR metadata_->>'source' = :source)
        ORDER BY ts_rank(to_tsvector(:langue, text), q.q, 1) DESC
        LIMIT :k"""
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(sql), {"langue": LANGUE_FTS, "requete": requete, "type_": type_,
                                               "source": source, "k": k, **parametres}).all()
    return [(node_id, _resultat(texte, meta)) for node_id, texte, meta in lignes]


def fusion_rrf(*classements, k_rrf=RRF_K):
    """Reciprocal Rank Fusion : chaque élément reçoit la somme de 1 / (k_rrf + rang) sur les classements."""
    scores, elements = {}, {}
    for classement in classements:
        for rang, (cle, element) in enumerate(classement, start=1):
            scores[cle] = scores.get(cle, 0) + 1 / (k_rrf + rang)
            elements.setdefault(cle, element)
    ordre = sorted(scores, key=scores.get, reverse=True)
    return [{**elements[cle], "score": round(scores[cle], 4)} for cle in ordre]


def rechercher(question, k=4, type_=None, source=None, autres=(), profil=None, reclasser=True):
    """Les k éléments les plus pertinents (recherche hybride). type_ : 'texte', 'tableau' ou 'image'.

    autres : autres formulations de la même question (traduction anglaise, requête écrite par l'agent).
    Chaque formulation donne un classement vectoriel et un classement plein texte ; tous sont fusionnés
    par RRF, si bien qu'un extrait bien classé par une seule formulation n'est pas perdu.

    Reranker (rag/reranker.py, réglage MAINTIDOC_RERANKER) : les 20 premiers candidats de la fusion, déjà filtrés
    par les droits d'accès, sont reclassés avec la question de l'utilisateur (la première des « autres »
    formulations, sinon la question). reclasser=False garde l'ordre hybride."""
    requetes = list(dict.fromkeys(r.strip() for r in (question, *autres) if r and r.strip()))
    profondeur = max(PROFONDEUR, k)
    classements = []
    for requete in map(enrichir, requetes):
        classements += [_vectorielle(requete, profondeur, type_, source, profil),
                        _plein_texte(requete, profondeur, type_, source, profil)]
    resultats = fusion_rrf(*classements)
    if reclasser and reranker.reglage() != "aucun":
        resultats = reranker.reclasser(next((a for a in autres if a and a.strip()), question), resultats)
    return resultats[:k]


def similarite_max(requetes, source=None, k=3, profil=None):
    """Similarité cosinus la plus haute entre une des formulations et les extraits visibles par le profil,
    pour juger si la question porte sur les manuels."""
    meilleure = 0.0
    for requete in requetes:
        if requete and requete.strip():
            vecteur = modeles.embedding_requete(enrichir(requete))
            meilleure = max([meilleure] + [float(s or 0.0) for *_, s in
                                           _proches(config.TABLE_CHUNKS, vecteur, k, profil, source=source)])
    return meilleure


def vocabulaire(profil, types=None):
    """Racines anglaises des lignes visibles par le profil (types : liste de types, ou tous). Mise en cache par
    profil : un profil ne profite jamais du vocabulaire des documents d'un autre."""
    return _vocabulaire(profil, tuple(types) if types else None)


@lru_cache
def _vocabulaire(profil, types):
    condition, parametres = clause(profil)
    if condition == "FALSE":
        return frozenset()
    filtre_types = " AND metadata_->>'type' IN (" + ", ".join(f"'{t}'" for t in types) + ")" if types else ""
    with _moteur().connect() as connexion:
        # ts_stat prend une requête en texte : les groupes du profil y sont écrits en littéral par quote_literal
        for nom, valeur in parametres.items():
            litteral = connexion.execute(text("SELECT quote_literal(CAST(:x AS text[]))"), {"x": valeur}).scalar()
            condition = condition.replace(f"CAST(:{nom} AS text[])", f"CAST({litteral} AS text[])")
        sql = f"SELECT to_tsvector('english', text) FROM data_{config.TABLE_CHUNKS} WHERE {condition}{filtre_types}"
        return frozenset(m for (m,) in connexion.execute(text("SELECT word FROM ts_stat(:sql)"), {"sql": sql}))


def _vocabulaire_corpus(profil=None):
    """Mots (racines anglaises) des textes et tableaux des manuels visibles (les descriptions de figures, en
    français, sont exclues)."""
    return vocabulaire(profil, ("texte", "tableau"))


def mots_du_corpus(question, profil=None):
    """Mots de la question (3 lettres ou plus) qui existent dans les manuels, par ex. « seal carrier »
    laissé en anglais dans une question en français."""
    mots = set()
    with _moteur().connect() as connexion:
        for mot in set(re.findall(r"[A-Za-z]{3,}", question.lower())):
            racine = connexion.execute(text("SELECT to_tsvector('english', :m)::text"), {"m": mot}).scalar()
            racine = re.findall(r"'([^']+)'", racine or "")
            if racine and racine[0] in _vocabulaire_corpus(profil) and connexion.execute(
                    text("SELECT to_tsvector('french', :m) <> ''::tsvector"), {"m": mot}).scalar():
                mots.add(mot)
    return mots


def manuels_avec_termes(termes, profil=None):
    """Manuels visibles par le profil dont au moins un extrait contient TOUS les termes (plein texte en ET)."""
    condition, parametres = clause(profil)
    if condition == "FALSE":
        return []
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(
            f"SELECT metadata_->>'source', count(*) FROM data_{config.TABLE_CHUNKS} "
            f"WHERE to_tsvector(:langue, text) @@ plainto_tsquery(:langue, :t) AND {condition} "
            f"AND metadata_->>'type' <> 'depannage' GROUP BY 1 ORDER BY 2 DESC"),
            {"langue": LANGUE_FTS, "t": " ".join(sorted(termes)), **parametres}).all()
    return [source for source, _ in lignes]


@lru_cache
def version_index():
    """Version de l'index tracée dans chaque réponse : empreinte md5 (12 caractères) des element_id des deux
    tables. Elle change dès qu'un élément est ajouté, retiré ou modifié (l'element_id contient l'empreinte du
    contenu). Mise en cache : vidée après chaque indexation (api/assistant.py)."""
    with _moteur().connect() as connexion:
        empreinte = connexion.execute(text(
            f"SELECT md5(string_agg(e, ',' ORDER BY e)) FROM (SELECT metadata_->>'element_id' AS e "
            f"FROM data_{config.TABLE_CHUNKS} UNION ALL SELECT metadata_->>'element_id' "
            f"FROM data_{config.TABLE_CLIP}) AS elements")).scalar()
    return (empreinte or "vide")[:12]


def _requete_clip(vecteur, k, source=None, profil=None):
    return [{"score": round(float(s), 3), **_resultat("", meta)}
            for _, _, meta, s in _proches(config.TABLE_CLIP, vecteur, k, profil, source=source)]


def figures_par_texte(question, k=2, source=None, profil=None):
    """Figures visibles par le profil dont l'image (CLIP) correspond le mieux à une question en texte."""
    if clause(profil)[0] == "FALSE":
        return []
    return _requete_clip(modeles.clip_texte(question), k, source, profil)


def figures_par_photo(chemin_photo, k=2, source=None, profil=None):
    """Figures visibles par le profil les plus ressemblantes à une photo envoyée par l'utilisateur."""
    if clause(profil)[0] == "FALSE":
        return []
    return _requete_clip(modeles.clip_image(chemin_photo), k, source, profil)
