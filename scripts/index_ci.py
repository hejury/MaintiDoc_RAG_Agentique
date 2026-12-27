"""Index du corpus pour l'intégration continue : tests/donnees/index_ci.sql.gz.

    uv run python scripts/index_ci.py                 # écrit le fichier depuis la base locale
    gunzip -c tests/donnees/index_ci.sql.gz | psql …  # le charge (.github/workflows/tests.yml)
    uv run python scripts/index_ci.py --chemins       # puis : chemins d'images absolus dans cette copie du dépôt

La CI n'a ni Ollama (pas d'embeddings pour indexer) ni les manuels ABB et Pentair (jamais publiés). Le fichier
contient seulement les extraits déjà indexés des documents publiés dans le dépôt : manuels fictifs MTR et PMP
(data/pdf, scripts/generer_corpus.py) et l'article « Attention Is All You Need » ; texte, métadonnées et
vecteurs. Aucun extrait des manuels réels : le filtre est une liste de documents autorisés, pas d'exclusions.
"""
import gzip
import io
import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

SORTIE = RACINE / "tests" / "donnees" / "index_ci.sql.gz"
PUBLIES = r"^(MTR2[0-9]{2}_v[0-9]+|PMP3[0-9]{2}_v[0-9]+|attention_is_all_you_need)\.pdf$"

SCHEMA = """CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS public.data_chunks (id bigserial PRIMARY KEY, text varchar NOT NULL, metadata_ json,
    node_id varchar, embedding vector(768));
CREATE INDEX IF NOT EXISTS chunks_idx_1 ON public.data_chunks ((metadata_ ->> 'ref_doc_id'));
CREATE INDEX IF NOT EXISTS data_chunks_fts ON public.data_chunks USING gin (to_tsvector('english', text));
CREATE TABLE IF NOT EXISTS public.data_images_clip (id bigserial PRIMARY KEY, text varchar NOT NULL,
    metadata_ json, node_id varchar, embedding vector(512));
CREATE INDEX IF NOT EXISTS images_clip_idx_1 ON public.data_images_clip ((metadata_ ->> 'ref_doc_id'));
"""


def relatifs(texte):
    """Chemins d'images absolus du PC (« C:\\Users\\…\\data\\images\\x.png », échappés une ou plusieurs fois
    dans le JSON) → « data/images/x.png » : aucun chemin local dans le dépôt."""
    parties = [re.escape(p) for p in RACINE.parts[1:]]
    separateur = r"(?:\\+|/)"
    debut = re.escape(RACINE.drive) + separateur + separateur.join(parties) + separateur
    return re.sub(debut + r"data" + separateur + r"images" + separateur, "data/images/", texte, flags=re.IGNORECASE)


def main():
    from rag.indexation import _moteur
    publies = re.compile(PUBLIES)
    parties, comptes = [SCHEMA], {}
    connexion = _moteur().raw_connection()
    try:
        curseur = connexion.cursor()
        for table in ("data_chunks", "data_images_clip"):
            curseur.execute(f"SELECT DISTINCT metadata_->>'source' FROM public.{table}")
            sources = sorted(s for (s,) in curseur.fetchall() if s and publies.fullmatch(s))
            tampon = io.StringIO()
            curseur.copy_expert(
                curseur.mogrify(f"COPY (SELECT id, text, metadata_, node_id, embedding FROM public.{table} "
                                "WHERE metadata_->>'source' = ANY(%s) ORDER BY id) TO STDOUT", (sources,)).decode(),
                tampon)
            lignes = tampon.getvalue()
            comptes[table] = lignes.count("\n")
            parties.append(f"COPY public.{table} (id, text, metadata_, node_id, embedding) FROM stdin;\n{lignes}\\.\n")
            parties.append(f"SELECT setval('public.{table}_id_seq', (SELECT max(id) FROM public.{table}));\n")
    finally:
        connexion.close()
    texte = relatifs("".join(parties))
    if re.search(r"MN4\d\d|f00637", texte, re.IGNORECASE):          # garde-fou : rien des manuels réels
        sys.exit("Un extrait d'un manuel réel est dans l'export : rien n'est écrit.")
    if re.search(re.escape(RACINE.name), texte, re.IGNORECASE) or re.search(r"[A-Z]:\\\\", texte):
        sys.exit("Un chemin local reste dans l'export : rien n'est écrit.")
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(SORTIE, "wt", encoding="utf-8", compresslevel=9) as f:
        f.write(texte)
    print(f"{SORTIE.relative_to(RACINE)} : {comptes}, {SORTIE.stat().st_size // 1024} Ko")


def chemins_absolus():
    """Après le chargement : « data/images/x.png » → chemin absolu dans le dossier du dépôt, comme ceux qu'écrit
    l'indexation (les droits sur une image sont vérifiés par égalité de chemin)."""
    from sqlalchemy import text
    from rag import config
    from rag.indexation import _moteur
    total = 0
    with _moteur().begin() as c:
        for table in ("data_chunks", "data_images_clip"):
            relatifs_ = c.execute(text(f"SELECT DISTINCT metadata_->>'chemin_image' FROM public.{table} "
                                       "WHERE metadata_->>'chemin_image' LIKE 'data/images/%'")).scalars().all()
            for relatif in relatifs_:
                total += c.execute(text(
                    f"UPDATE public.{table} SET metadata_ = jsonb_set(metadata_::jsonb, '{{chemin_image}}', "
                    "to_jsonb(CAST(:absolu AS text)))::json WHERE metadata_->>'chemin_image' = :relatif"),
                    {"absolu": str(config.RACINE.joinpath(*relatif.split("/"))), "relatif": relatif}).rowcount
    print(f"{total} lignes : chemins d'images absolus")


if __name__ == "__main__":
    chemins_absolus() if "--chemins" in sys.argv else main()
