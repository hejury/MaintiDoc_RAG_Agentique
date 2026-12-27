"""Droits d'accès : chaque profil, chaque type de recherche, document et image interdits, absence de profil,
caches et mémoire des conversations après un changement de profil.

Lancer :  uv run pytest            (base PGVector et Ollama démarrés ; CLIP est chargé pour deux tests)

Aucun test n'appelle le modèle de rédaction : les fonctions de recherche, de liste et d'ouverture sont
appelées directement, comme l'agent et l'application les appellent.
"""
import pytest
from sqlalchemy import text

from rag import config, recherche
from rag.acces import PROFILS, DocumentIntrouvable, chemin_image, chemin_pdf, clause, visible
from rag.documents import documents, fiche, libelle
from rag.indexation import _moteur, manuels_indexes

MOTEURS, POMPES, RESPONSABLE = "technicien_moteurs", "technicien_pompes", "responsable"
TECHNICIENS = (MOTEURS, POMPES)
FAMILLE = {MOTEURS: "moteur", POMPES: "pompe"}
SANS_GROUPE = "attention_is_all_you_need.pdf"
INTERDIT = {MOTEURS: "PMP312_v1.pdf", POMPES: "MTR205_v2.pdf"}
IMAGE_MOTEUR = config.DOSSIER_IMAGES / "MTR201_v1_p2_img1.png"
IMAGE_POMPE = config.DOSSIER_IMAGES / "PMP301_v1_p2_img1.png"
# Requête qui vise un document moteur : un technicien pompes ne doit rien en recevoir
REQUETE_MOTEUR = "MTR205 motor regreasing interval bearings operating hours"
REQUETE_COMMUNE = "maintenance schedule check temperature and vibration"


def familles(resultats):
    return {fiche(r["source"]).get("famille") for r in resultats}


def tous_visibles(profil, resultats):
    return all(visible(profil, r["source"]) for r in resultats)


# ---------- Métadonnées ----------
def test_chaque_ligne_a_ses_metadonnees():
    """Texte, tableau, figure, dépannage et CLIP : toutes les métadonnées, element_id unique."""
    cles = ("document_id", "titre", "version", "page", "element_id", "famille", "modele", "allowed_groups")
    with _moteur().connect() as connexion:
        for table in (config.TABLE_CHUNKS, config.TABLE_CLIP):
            manquantes = connexion.execute(text(
                f"SELECT count(*) FROM data_{table} WHERE NOT (CAST(metadata_ AS jsonb) ?& :cles)"),
                {"cles": list(cles)}).scalar()
            assert manquantes == 0, f"{manquantes} lignes de data_{table} sans toutes les métadonnées"
            total, distincts = connexion.execute(text(
                f"SELECT count(*), count(DISTINCT metadata_->>'element_id') FROM data_{table}")).one()
            assert total == distincts
        types = {t for (t,) in connexion.execute(text(f"SELECT DISTINCT metadata_->>'type' FROM data_{config.TABLE_CHUNKS}"))}
    assert {"texte", "tableau", "image", "depannage"} <= types


def test_metadonnees_viennent_de_documents_json():
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(
            f"SELECT DISTINCT metadata_->>'source', metadata_->>'document_id', CAST(metadata_->'allowed_groups' AS text) "
            f"FROM data_{config.TABLE_CHUNKS}")).all()
    import json
    for source, document_id, groupes in lignes:
        assert source in documents(), f"{source} absent de data/corpus/documents.json"
        assert document_id == documents()[source]["document_id"]
        assert json.loads(groupes) == documents()[source]["allowed_groups"]


def test_contexte_en_tete_du_texte_indexe_mais_pas_du_texte_rendu():
    with _moteur().connect() as connexion:
        sans = connexion.execute(text(
            f"SELECT count(*) FROM data_{config.TABLE_CHUNKS} WHERE metadata_->>'type' IN ('texte', 'tableau') "
            f"AND text NOT LIKE 'Reference: %'")).scalar()
    assert sans == 0
    resultats = recherche.rechercher(REQUETE_COMMUNE, k=5, profil=RESPONSABLE)
    assert resultats and not any(r["texte"].startswith("Reference: ") for r in resultats)


# ---------- Profils et liste des documents ----------
@pytest.mark.manuels_reels
def test_liste_des_documents_par_profil():
    tous = manuels_indexes(RESPONSABLE)
    assert len(tous) == len(documents()) and SANS_GROUPE in tous
    for profil in TECHNICIENS:
        liste = manuels_indexes(profil)
        assert liste and familles([{"source": s} for s in liste]) == {FAMILLE[profil]}
        assert SANS_GROUPE not in liste and INTERDIT[profil] not in liste
    assert len(manuels_indexes(MOTEURS)) + len(manuels_indexes(POMPES)) + 1 == len(tous)


def test_document_sans_groupe_visible_du_seul_responsable():
    assert fiche(SANS_GROUPE)["allowed_groups"] == []
    assert visible(RESPONSABLE, SANS_GROUPE)
    assert not any(visible(p, SANS_GROUPE) for p in TECHNICIENS)
    assert fiche("inconnu.pdf")["allowed_groups"] == []            # PDF absent de documents.json : sans groupe


# ---------- Chaque type de recherche ----------
@pytest.mark.parametrize("profil", TECHNICIENS)
@pytest.mark.parametrize("type_", [None, "texte", "tableau", "image", "depannage"])
def test_recherche_hybride_par_profil_et_par_type(profil, type_):
    resultats = recherche.rechercher(REQUETE_COMMUNE, k=8, type_=type_, profil=profil)
    assert resultats, "aucun résultat"
    assert tous_visibles(profil, resultats) and familles(resultats) == {FAMILLE[profil]}
    assert type_ is None or {r["type"] for r in resultats} == {type_}


@pytest.mark.parametrize("profil", TECHNICIENS)
def test_recherche_vectorielle_et_plein_texte(profil):
    for fonction in (recherche._vectorielle, recherche._plein_texte):
        resultats = [r for _, r in fonction(REQUETE_MOTEUR, 10, profil=profil)]
        assert len(resultats) == 10, fonction.__name__
        assert tous_visibles(profil, resultats), fonction.__name__


def test_filtre_avant_le_classement():
    """Sans filtre, la requête moteur remplit les 10 premières places de documents moteur. Le technicien pompes
    reçoit quand même 10 résultats, tous de pompes : le filtre est dans la requête, pas appliqué après coup."""
    tous = recherche.rechercher(REQUETE_MOTEUR, k=10, profil=RESPONSABLE)
    assert sum(fiche(r["source"]).get("famille") == "moteur" for r in tous) >= 8
    pompes = recherche.rechercher(REQUETE_MOTEUR, k=10, profil=POMPES)
    assert len(pompes) == 10 and familles(pompes) == {"pompe"}


def test_clause_dans_les_requetes_sql():
    assert clause(None) == ("FALSE", {}) and clause("inconnu") == ("FALSE", {})
    assert clause(RESPONSABLE) == ("TRUE", {})
    condition, parametres = clause(POMPES)
    assert "allowed_groups" in condition and parametres == {"acces_groupes": ["pompes"]}


@pytest.mark.manuels_reels
def test_similarite_vocabulaire_et_termes_par_profil():
    assert recherche.similarite_max([REQUETE_COMMUNE], profil=POMPES) > 0.5
    # « Velmora » (fabricant fictif) n'existe que dans les manuels de moteurs
    assert "velmora" in recherche.vocabulaire(MOTEURS)
    assert "velmora" not in recherche.vocabulaire(POMPES)
    assert recherche.mots_du_corpus("velmora", profil=MOTEURS) == {"velmora"}
    assert recherche.mots_du_corpus("velmora", profil=POMPES) == set()
    manuels = recherche.manuels_avec_termes({"bear", "grease"}, profil=POMPES)
    assert manuels and familles([{"source": s} for s in manuels]) == {"pompe"}


def test_figures_et_ocr_par_profil():
    from rag.figures import figures_indexees, textes_ocr
    for profil in TECHNICIENS:
        figures = figures_indexees(profil=profil)
        assert figures and familles(figures) == {FAMILLE[profil]}
        assert all(visible(profil, f["source"]) for f in figures)
        chemins = {f["chemin_image"] for f in figures}
        assert set(textes_ocr(profil)) <= chemins


@pytest.mark.manuels_reels
def test_message_moteur_ou_pompe_ne_nomme_que_les_documents_visibles():
    """Le responsable voit des moteurs et une pompe : on lui demande l'équipement. Le technicien moteurs reçoit
    la question avec ses seuls manuels ; le technicien pompes n'a qu'un manuel qui en parle (f00637) : pas de
    question, et jamais un manuel de moteur."""
    from rag.agent import _ambigu
    question = "Quelle graisse faut-il utiliser pour les roulements ?"
    tous = _ambigu(question, None, RESPONSABLE)
    assert familles([{"source": s} for s in tous]) == {"moteur", "pompe"}
    moteurs = _ambigu(question, None, MOTEURS)
    assert moteurs and familles([{"source": s} for s in moteurs]) == {"moteur"}
    assert all(visible(POMPES, m) for m in _ambigu(question, None, POMPES))
    assert _ambigu(question, None, None) == []


@pytest.fixture(scope="module")
def clip_charge():
    from rag import modeles
    modeles.decharger_ollama()                     # 8 Go de RAM : libérer Ollama avant CLIP
    yield
    modeles.clip.cache_clear()


def test_clip_texte_par_profil(clip_charge):
    for profil in TECHNICIENS:
        figures = recherche.figures_par_texte("control panel with indicator lights", k=5, profil=profil)
        assert figures and tous_visibles(profil, figures)
    assert recherche.figures_par_texte("control panel", k=5, profil=None) == []


def test_clip_photo_image_interdite(clip_charge):
    """La photo est l'image même d'un manuel moteur : le technicien pompes ne la retrouve pas."""
    moteur = recherche.figures_par_photo(IMAGE_MOTEUR, k=3, profil=MOTEURS)
    assert moteur[0]["chemin_image"] == str(IMAGE_MOTEUR)
    pompes = recherche.figures_par_photo(IMAGE_MOTEUR, k=3, profil=POMPES)
    assert pompes and tous_visibles(POMPES, pompes)
    assert str(IMAGE_MOTEUR) not in {f["chemin_image"] for f in pompes}


# ---------- Document et image interdits : comme s'ils n'existaient pas ----------
def test_ouverture_pdf():
    assert chemin_pdf(MOTEURS, "MTR205_v2.pdf").exists()
    for profil, interdit in INTERDIT.items():
        with pytest.raises(DocumentIntrouvable) as interdit_:
            chemin_pdf(profil, interdit)
        with pytest.raises(DocumentIntrouvable) as absent:
            chemin_pdf(profil, "XYZ999_v1.pdf")
        assert type(interdit_.value) is type(absent.value)
        assert str(interdit_.value).split(":")[0] == str(absent.value).split(":")[0]
    with pytest.raises(DocumentIntrouvable):
        chemin_pdf(MOTEURS, SANS_GROUPE)
    assert chemin_pdf(RESPONSABLE, SANS_GROUPE).exists()


def test_ouverture_image():
    assert chemin_image(MOTEURS, str(IMAGE_MOTEUR)) == IMAGE_MOTEUR
    assert chemin_image(RESPONSABLE, str(IMAGE_POMPE)) == IMAGE_POMPE
    with pytest.raises(DocumentIntrouvable):
        chemin_image(POMPES, str(IMAGE_MOTEUR))
    with pytest.raises(DocumentIntrouvable):
        chemin_image(MOTEURS, str(IMAGE_POMPE))
    with pytest.raises(DocumentIntrouvable):
        chemin_image(MOTEURS, str(config.DOSSIER_IMAGES / "absente.png"))


def test_document_interdit_traite_comme_inexistant():
    from rag.agent import conflit_de_versions, manuel_nomme, manuels_nommes
    interdit = "Quel est l'intervalle de regraissage du moteur MTR205 ?"
    inexistant = interdit.replace("MTR205", "MTR299")
    assert manuels_nommes(interdit, POMPES) == manuels_nommes(inexistant, POMPES) == []
    assert manuel_nomme(interdit, POMPES) is manuel_nomme(inexistant, POMPES) is None
    assert conflit_de_versions(interdit, REQUETE_MOTEUR, POMPES) == []
    for type_ in (None, "depannage", "image"):
        resultats = recherche.rechercher(REQUETE_MOTEUR, k=20, type_=type_, profil=POMPES)
        assert not any(r["source"].startswith("MTR205") for r in resultats)


# ---------- Absence de profil ----------
@pytest.mark.parametrize("appel", [
    lambda: recherche.rechercher(REQUETE_COMMUNE, k=5),
    lambda: recherche.rechercher(REQUETE_COMMUNE, k=5, type_="depannage"),
    lambda: [r for _, r in recherche._vectorielle(REQUETE_COMMUNE, 5)],
    lambda: [r for _, r in recherche._plein_texte(REQUETE_COMMUNE, 5)],
    lambda: recherche.manuels_avec_termes({"bear", "grease"}),
    lambda: list(recherche.vocabulaire(None)),
    lambda: list(manuels_indexes()),
    lambda: __import__("rag.figures", fromlist=["x"]).figures_indexees(),
])
def test_sans_profil_aucun_resultat(appel):
    assert not appel()


def test_sans_profil_agent_et_ouverture():
    from rag.agent import SANS_PROFIL, AgentMaintiDoc, repondre_rag
    r = AgentMaintiDoc().demander("Quel est l'intervalle de regraissage du moteur MTR207 ?", "t", profil=None)
    assert r["reponse"] == SANS_PROFIL and r["sources"] == [] and r["figures"] == []
    assert repondre_rag("Quelle graisse ?", profil=None)["sources"] == []
    assert recherche.similarite_max([REQUETE_COMMUNE], profil=None) == 0.0
    with pytest.raises(DocumentIntrouvable):
        chemin_pdf(None, "MTR205_v2.pdf")
    with pytest.raises(DocumentIntrouvable):
        chemin_image(None, str(IMAGE_MOTEUR))


# ---------- Versions ----------
def test_citation_avec_version():
    v1, v2 = {"source": "MTR205_v1.pdf", "page": 2}, {"source": "MTR205_v2.pdf", "page": 2}
    assert libelle("MTR205_v2.pdf") == "MTR205 v2" and libelle("MTR207_v1.pdf") == "MTR207"
    assert recherche.citation(v2) == "[MTR205 v2, p. 2]"
    assert recherche.citation({"source": "MN414_0224.pdf", "page": 11}) == "[MN414, p. 11]"
    assert recherche.resoudre_citation("MTR205 v2", 2, [v1, v2]) is v2
    assert recherche.resoudre_citation("MTR205", 2, [v1, v2]) is None           # ambigu : citation retirée
    assert recherche.resoudre_citation("MTR205", 2, [v2]) is v2
    assert recherche.resoudre_citation("MN414_0224", 11, [{"source": "MN414_0224.pdf", "page": 11}])


def test_version_precisee_ou_a_demander():
    from rag.agent import conflit_de_versions, manuel_nomme, reponse_versions
    assert manuel_nomme("Intervalle de regraissage du MTR205 v2 ?", MOTEURS) == "MTR205_v2.pdf"
    assert manuel_nomme("Intervalle de regraissage du MTR205 (version 1) ?", MOTEURS) == "MTR205_v1.pdf"
    assert manuel_nomme("Intervalle de regraissage du MTR205 ?", MOTEURS) is None
    question = "Quel est l'intervalle de regraissage du moteur MTR205 ?"
    choix = conflit_de_versions(question, "What is the regreasing interval of the MTR205 motor?", MOTEURS)
    assert [e["source"] for e, _ in choix] == ["MTR205_v1.pdf", "MTR205_v2.pdf"]
    texte = reponse_versions(choix)
    assert "[MTR205 v1, p." in texte and "[MTR205 v2, p." in texte and "v1 ou v2" in texte
    assert conflit_de_versions(question + " (v2)", "regreasing interval MTR205 v2", MOTEURS) == []
    # Valeur identique dans les deux versions : pas de question
    assert conflit_de_versions("Quelle est la vitesse nominale du moteur MTR205 ?",
                               "What is the rated speed of the MTR205 motor?", MOTEURS) == []


# ---------- Mémoire des conversations et caches ----------
def test_memoire_des_conversations_separee_par_profil():
    from rag.agent import AgentMaintiDoc
    agent = AgentMaintiDoc()
    assert agent.conversation(MOTEURS, "c1") != agent.conversation(POMPES, "c1")
    agent.en_attente[agent.conversation(MOTEURS, "c1")] = "Quel est l'intervalle de regraissage du moteur MTR205 ?"
    assert agent.reprendre("v2", "c1", POMPES) == "v2"                  # l'autre profil ne reprend rien
    assert agent.reprendre("v2", "c1", MOTEURS).endswith("MTR205 ? (v2)")


def test_cache_du_vocabulaire_apres_changement_de_profil():
    moteurs = recherche.vocabulaire(MOTEURS)
    pompes = recherche.vocabulaire(POMPES)
    assert recherche.vocabulaire(MOTEURS) == moteurs and moteurs != pompes
    assert recherche.vocabulaire(None) == frozenset()


def test_application_changement_de_profil(api_en_ligne, monkeypatch):
    """Application Streamlit, cliente de l'API : liste des documents (cache), conversation et manuel choisi
    après chaque déconnexion puis connexion avec un autre compte."""
    from streamlit.testing.v1 import AppTest
    from conftest import MOTS_DE_PASSE
    monkeypatch.setenv("MAINTIDOC_API_URL", api_en_ligne)
    app = AppTest.from_file(str(config.RACINE / "app.py"), default_timeout=120).run()
    assert not app.exception
    assert len(app.text_input) == 2 and not app.selectbox                 # page de connexion seulement
    titres = lambda: " ".join(m.value for m in app.markdown)
    conversations = []
    for identifiant, profil in (("tech.pompes", POMPES), ("tech.moteurs", MOTEURS), ("tech.pompes", POMPES),
                                ("responsable", RESPONSABLE)):
        app.text_input[0].input(identifiant)
        app.text_input[1].input(MOTS_DE_PASSE[identifiant])
        app.button[0].click().run()
        assert not app.exception and app.session_state.profil == profil
        liste = manuels_indexes(profil)
        assert f"MANUELS INDEXÉS ({len(liste)})" in titres()
        cartes = titres()
        if profil == POMPES:
            assert "PMP312" in cartes and "MTR205" not in cartes and "MN403" not in cartes
        if profil == MOTEURS:
            assert "MTR205 v2" in cartes and "PMP312" not in cartes and "f00637" not in cartes
        options = app.selectbox(key="manuel").options
        assert all(o == "Tous les manuels" or o.split()[0] in cartes for o in options)
        conversations.append(app.session_state.active)
        conversation = app.session_state.conversations[app.session_state.active]
        assert conversation["utilisateur"] == identifiant and conversation["echanges"] == []
        app.button(key="deconnexion").click().run()
        assert not app.exception and "jeton" not in app.session_state
    assert len(set(conversations)) == len(conversations)            # chaque connexion : nouvelle conversation
    assert PROFILS[RESPONSABLE]["groupes"] is None
