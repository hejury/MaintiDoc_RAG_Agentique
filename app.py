"""Étape 5 — Interface Streamlit de MaintiDoc.

Lancer :  uv run streamlit run app.py --server.port 8502
"""
import html
import re
import uuid

import pymupdf
import streamlit as st

from rag import config
from rag.recherche import citation, citations, nom_manuel

st.set_page_config(page_title="MaintiDoc", page_icon="📄", layout="wide", initial_sidebar_state="collapsed")

# Seulement des questions dont la réponse a été jugée juste à la relecture (docs/resultats_tests.json)
SUGGESTIONS = {
    "Huile du moteur 210TY": "Quelle quantité d'huile faut-il pour un moteur submersible de carcasse 210TY ?",
    "Schéma de la fondation": "Montre-moi le schéma de la fondation de la pompe.",
    "Moteur qui ne démarre pas": "Le moteur ne démarre pas, que dois-je vérifier ?",
}

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600&display=swap');
html, body, .stApp, .stApp * { font-family: 'Instrument Sans', sans-serif; }
[data-testid="stIconMaterial"], .material-symbols-rounded { font-family: 'Material Symbols Rounded' !important; }
.stApp { background: #FBEAF0; color: #111; }
header[data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"],
footer, #MainMenu { display: none; }
.block-container, [data-testid="stMainBlockContainer"] { padding: 1.5rem 2rem 1.5rem !important; max-width: 100%; }

/* ---- Colonne de gauche : conversations ---- */
.st-key-panneau { background: #fff; border-radius: 18px; padding: 20px 16px; min-height: calc(100vh - 3rem); }
.logo { display: flex; align-items: center; gap: 8px; font-size: 21px; font-weight: 600; margin-bottom: 16px; }
.logo b { background: #111; color: #fff; font-size: 12px; padding: 3px 7px; border-radius: 5px; }
.titre-section { font-size: 12px; font-weight: 600; letter-spacing: .04em; color: #72243E; margin: 18px 0 6px; }
.aucune { font-size: 13px; color: #888; }
.st-key-historique .stButton button { border: none; border-radius: 10px; text-align: left; justify-content: flex-start;
    font-weight: 400; padding: 6px 10px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.st-key-historique .stButton button:hover { background: #FBEAF0; color: #111; }
.st-key-historique [data-testid="stBaseButton-primary"] { background: #F4C0D1 !important; color: #111 !important; }

.stButton button { border-radius: 999px; border: 1px solid #111; background: transparent; color: #111;
                   font-weight: 500; padding: 4px 14px; }
.stButton button:hover { background: #111; color: #fff; border-color: #111; }
.st-key-nouvelle button { background: #111; color: #fff; }
[data-testid="stPopover"] button { border-radius: 999px; border: 1px solid #ddd; width: 100%; }

.doc { display: flex; gap: 10px; align-items: center; background: #F4C0D1; border-radius: 12px; padding: 7px 10px; margin-bottom: 6px; }
.carre { width: 32px; height: 32px; flex-shrink: 0; background: #111; border-radius: 9px;
         display: flex; align-items: center; justify-content: center; }
.carre svg { width: 17px; height: 17px; }
.doc p { margin: 0 !important; font-weight: 500; line-height: 1.2; font-size: 14px; }
.doc span { font-size: 11.5px; color: #4B1528; display: block; line-height: 1.3; }
.manuels { max-height: 420px; overflow-y: auto; margin-bottom: 8px; }

/* ---- Zone de conversation ---- */
.st-key-chat { background: #fff; border-radius: 18px; padding: 18px 22px !important; }
.accueil { text-align: center; margin: 90px 0 26px; }
.accueil h2 { font-size: 30px; font-weight: 500; margin: 0 0 8px; padding: 0; color: #111; }
.accueil p { color: #72243E; margin: 0 !important; }
.st-key-suggestions .stButton button { border-radius: 14px; border: 1px solid #F4C0D1; background: #FBEAF0;
    min-height: 64px; font-weight: 400; }
.st-key-suggestions .stButton button:hover { background: #111; color: #fff; }

.q { display: flex; justify-content: flex-end; margin: 6px 0 10px; }
.q p { background: #111; color: #fff; padding: 10px 16px; border-radius: 20px; margin: 0; max-width: 80%; }
.r { background: #FBEAF0; border-radius: 18px; padding: 14px 18px; margin-bottom: 8px; max-width: 92%; }
.r .txt { margin: 0 0 10px; line-height: 1.6; }
.meta { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 13px; color: #72243E; }
.page { border: 1px solid #111; color: #111; border-radius: 999px; padding: 1px 9px; background: #fff; }
.r details { margin-top: 10px; border-top: 1px dashed #ED93B1; padding-top: 8px; font-size: 13px; }
.r summary { color: #72243E; cursor: pointer; }
.r details p { font-style: italic; color: #444; margin: 6px 0 0; }
.alerte { background: #FFF4D6; border-left: 4px solid #B7791F; border-radius: 8px; padding: 8px 12px; margin: 0 0 10px;
          font-size: 14px; color: #5C3D00; }

.st-key-nav_image button { margin-top: 6px; }
.st-key-nav_image [data-testid="stBaseButton-primary"] { background: #F4C0D1 !important; color: #111 !important; border-color: #F4C0D1 !important; }
.st-key-page_image { background: #fff; border-radius: 18px; padding: 22px 26px !important; min-height: calc(100vh - 3rem); }
.st-key-page_image h2 { font-size: 28px; font-weight: 500; margin: 0 0 4px; padding: 0; }
.st-key-page_image [data-testid="stImage"] img { max-height: 240px; width: auto !important; margin: 0 auto; display: block; }
.resultat { background: #FBEAF0; border-radius: 14px; padding: 10px 12px; margin-top: 6px; }
.resultat b { display: block; font-size: 14px; }
.resultat span { font-size: 12px; color: #72243E; }
.barre { height: 6px; background: #fff; border-radius: 999px; margin: 6px 0 2px; }
.barre div { height: 6px; background: #111; border-radius: 999px; }
[data-testid="stChatInput"], [data-testid="stChatInput"] > div { border-radius: 26px !important; background: #fff !important; border: 1px solid #111 !important; }
[data-testid="stChatInput"] textarea { background: #fff !important; font-size: 16px; }
[data-testid="stChatInputSubmitButton"] { background: #111 !important; border-radius: 50%; color: #fff; }
</style>
""", unsafe_allow_html=True)

ICONE = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#F4C0D1" stroke-width="1.8" '
         'stroke-linecap="round" stroke-linejoin="round"><path d="M14 3v4a1 1 0 0 0 1 1h4"/>'
         '<path d="M17 21H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7l5 5v11a2 2 0 0 1-2 2z"/><path d="M9 9h1M9 13h6M9 17h6"/></svg>')


@st.cache_resource(show_spinner="Chargement de l'assistant…")
def charger_agent():
    from rag.agent import AgentMaintiDoc
    return AgentMaintiDoc()


TOUS = "Tous les manuels"


@st.cache_data(ttl=60, show_spinner=False)
def liste_manuels():
    """Manuels indexés et leurs statistiques : {nom du PDF: {"texte": n, "tableau": n, "image": n}}."""
    from rag.indexation import manuels_indexes
    return manuels_indexes()


@st.cache_data(show_spinner=False)
def infos_pdf(source):
    """Titre et nombre de pages d'un manuel, lus dans data/pdf (s'il y est encore)."""
    chemin = config.DOSSIER_PDF / source
    if not chemin.exists():
        return nom_manuel(source), None
    doc = pymupdf.open(chemin)
    return (doc.metadata or {}).get("title") or nom_manuel(source), doc.page_count


def manuel_choisi():
    """Nom du PDF sélectionné dans les paramètres, ou None pour chercher dans tous les manuels."""
    choix = st.session_state.get("manuel", TOUS)
    return None if choix == TOUS else choix


MODES = ["Agent LangChain (secours par le code)", "RAG classique"]


def en_html(texte):
    """Réponse affichée : texte échappé, gras Markdown **…** rendu, retours à la ligne conservés."""
    texte = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(texte))
    return texte.replace(chr(10), "<br>")


# ---------- Conversations (une par thread de l'agent) ----------
if "conversations" not in st.session_state:
    premiere = str(uuid.uuid4())
    st.session_state.update(conversations={premiere: {"titre": "Nouvelle conversation", "echanges": []}},
                            active=premiere, question=None, mode=MODES[0],
                            page="assistant")


SEUIL_RESSEMBLANCE = 0.75     # similarité CLIP minimale pour considérer qu'une photo correspond à une figure


def nouvelle_conversation():
    active = st.session_state.conversations[st.session_state.active]
    if active["echanges"]:                                   # on ne crée pas deux conversations vides
        identifiant = str(uuid.uuid4())
        st.session_state.conversations = {identifiant: {"titre": "Nouvelle conversation", "echanges": []},
                                           **st.session_state.conversations}
        st.session_state.active = identifiant
    st.session_state.update(question=None, page="assistant")


def ouvrir(identifiant):
    st.session_state.update(active=identifiant, page="assistant")


def aller(page):
    st.session_state.page = page


def questionner_figure(figure):
    """Depuis la recherche par image : poser une question sur la figure trouvée."""
    nouvelle_conversation()
    st.session_state.update(page="assistant",
                            question=f"Explique la figure « {figure['legende'][:90]} » {citation(figure)}.")


def choisir(question):
    st.session_state.question = question


conversation = st.session_state.conversations[st.session_state.active]
manuels = liste_manuels()
gauche, droite = st.columns([1, 3.4], gap="medium")

# ---------- Colonne de gauche ----------
with gauche:
    with st.container(key="panneau"):
        st.markdown('<div class="logo"><b>Md</b> MaintiDoc</div>', unsafe_allow_html=True)
        st.button("＋  Nouvelle conversation", key="nouvelle", on_click=nouvelle_conversation, width="stretch")
        st.button("🔍  Recherche par image", key="nav_image", on_click=aller, args=("image",), width="stretch",
                  type="primary" if st.session_state.page == "image" else "secondary")

        st.markdown('<div class="titre-section">RÉCENTES</div>', unsafe_allow_html=True)
        with st.container(key="historique"):
            anciennes = [(i, c) for i, c in st.session_state.conversations.items() if c["echanges"]]
            if not anciennes:
                st.markdown('<div class="aucune">Vos conversations apparaîtront ici.</div>', unsafe_allow_html=True)
            for identifiant, conv in anciennes:
                st.button(conv["titre"], key=f"conv_{identifiant}", on_click=ouvrir, args=(identifiant,),
                          width="stretch",
                          type="primary" if identifiant == st.session_state.active else "secondary")

        st.markdown('<div style="height:24px"></div>', unsafe_allow_html=True)
        with st.popover("⚙  Paramètres", width="stretch"):
            st.markdown(f'<div class="titre-section">MANUELS INDEXÉS ({len(manuels)})</div>', unsafe_allow_html=True)
            if not manuels:
                st.markdown('<div class="aucune">Aucun manuel indexé pour le moment.</div>', unsafe_allow_html=True)
            cartes = []
            for source, compte in manuels.items():
                titre, nb_pages = infos_pdf(source)
                pages = f" · {nb_pages} pages" if nb_pages else ""
                chiffres = (f"{compte.get('texte', 0)} passages · {compte.get('tableau', 0)} tableaux · "
                            f"{compte.get('image', 0)} figures")
                cartes.append(f"""
<div class="doc"><div class="carre">{ICONE}</div>
  <div><p>{html.escape(nom_manuel(source))}</p><span>{html.escape(titre[:48])}{pages}</span>
  <span>{chiffres}</span></div></div>""")
            if cartes:
                st.markdown(f'<div class="manuels">{"".join(cartes)}</div>', unsafe_allow_html=True)
            st.selectbox("Manuel interrogé", [TOUS, *manuels], key="manuel",
                         format_func=lambda choix: choix if choix == TOUS else nom_manuel(choix),
                         help="Limite les réponses et la recherche par image à un seul manuel.")
            st.radio("Mode de réponse", MODES, key="mode")
            st.caption(f"Rédaction : {config.LLM_TEXTE} · Vision : {config.LLM} · Traduction du dépannage : opus-mt-en-fr · Embeddings : {config.EMBED} "
                       "· Base : PGVector")
            st.divider()
            pdf = st.file_uploader("Ajouter un document (PDF)", type="pdf")
            decrire = st.checkbox("Décrire les images (plus lent)", value=True)
            if pdf and pdf.name in manuels:
                st.caption(f"{nom_manuel(pdf.name)} est déjà indexé : seules ses lignes seront remplacées.")
            if pdf and st.button("Indexer ce document", width="stretch"):
                config.DOSSIER_PDF.mkdir(parents=True, exist_ok=True)
                chemin = config.DOSSIER_PDF / pdf.name
                chemin.write_bytes(pdf.getvalue())
                from rag.indexation import indexer_pdf
                with st.status("Indexation en cours…", expanded=True) as statut:
                    compte = indexer_pdf(chemin, decrire=decrire, progression=statut.write)
                    statut.update(label=f"{nom_manuel(pdf.name)} indexé : {compte['passages']} passages, "
                                        f"{compte['tableaux']} tableaux, {compte['images']} figures",
                                  state="complete")
                liste_manuels.clear()                    # les autres manuels restent dans l'index
                infos_pdf.clear()
                st.rerun()


# ---------- Zone de conversation ----------
def afficher(echange):
    photo = f" 📎 {html.escape(echange['photo'])}" if echange.get("photo") else ""
    st.markdown(f'<div class="q"><p>{html.escape(echange["question"])}{photo}</p></div>', unsafe_allow_html=True)
    if "reponse" not in echange:
        return
    # Citations tirées des métadonnées des sources, jamais du texte généré par le LLM
    liste = echange.get("citations") or citations(echange["sources"])
    pages = "".join(f'<span class="page">{html.escape(c.strip("[]"))}</span>' for c in liste)
    passages = "".join(f"<p>{html.escape(citation(s)[:-1])} — {s['type']}] {html.escape(s['texte'][:260])}…</p>"
                       for s in echange["sources"][:4])
    # Garde-fou : une valeur chiffrée absente des extraits est signalée avant la réponse,
    # et les extraits sources sont ouverts pour la vérifier.
    alerte = echange.get("avertissement")
    bandeau = f'<div class="alerte">⚠ {html.escape(alerte)}</div>' if alerte else ""
    durees = (f"recherche {echange['duree_recherche']} s · rédaction {echange['duree_redaction']} s"
              if "duree_recherche" in echange else f"{echange['duree']} s")
    if echange.get("choix"):                     # qui a répondu : l'agent (outil choisi) ou le secours du code
        durees = f"{html.escape(echange['choix'])} · {durees}"
    st.markdown(f"""
<div class="r">{bandeau}<p class="txt">{en_html(echange['reponse'])}</p>
<div class="meta">{pages}<span>{durees}</span></div>
<details{' open' if alerte else ''}><summary>Sources</summary>{passages}</details></div>""", unsafe_allow_html=True)
    titre = lambda f: f.get("titre_court") or f["legende"][:80]
    if echange["figures"] and echange.get("figures_incertaines"):
        # Choix incertain : les figures candidates côte à côte, sans en affirmer une
        for colonne, figure in zip(st.columns(len(echange["figures"][:3])), echange["figures"][:3]):
            colonne.image(figure["chemin_image"], caption=f"{titre(figure)} {citation(figure)}", alt=titre(figure))
    elif echange["figures"]:
        # Figure principale en grand ; les autres figures proches dans un volet fermé
        principale, *autres = echange["figures"]
        st.image(principale["chemin_image"], caption=f"{titre(principale)} {citation(principale)}",
                 width="stretch", alt=titre(principale))
        if autres:
            with st.expander(f"Autres figures proches ({len(autres[:3])})"):
                for colonne, figure in zip(st.columns(3), autres[:3]):
                    colonne.image(figure["chemin_image"], caption=f"{titre(figure)} {citation(figure)}",
                                  alt=titre(figure))


def page_recherche_image():
    from rag.recherche import figures_par_photo
    with st.container(key="page_image"):
        st.markdown("<h2>Recherche par image</h2><p style='color:#72243E'>Ajoutez une photo ou une capture : "
                    "MaintiDoc retrouve les figures des manuels qui lui ressemblent le plus (CLIP).</p>",
                    unsafe_allow_html=True)
        photo = st.file_uploader("Photo à rechercher", type=["png", "jpg", "jpeg"], key="photo_recherche")
        if not photo:
            return
        dossier = config.RACINE / "data" / "uploads"
        dossier.mkdir(parents=True, exist_ok=True)
        chemin = dossier / photo.name
        chemin.write_bytes(photo.getvalue())

        gauche_img, droite_img = st.columns([1, 3], gap="large")
        gauche_img.image(photo, caption="Votre photo", width="stretch", alt="Photo envoyée")
        source = manuel_choisi()
        with droite_img:
            perimetre = nom_manuel(source) if source else "tous les manuels"
            with st.spinner(f"Comparaison avec les figures ({perimetre})…"):
                resultats = figures_par_photo(chemin, k=3, source=source)
            if not resultats or resultats[0]["score"] < SEUIL_RESSEMBLANCE:
                st.warning("Aucune figure des manuels ne ressemble vraiment à cette photo. "
                           "Les plus proches sont affichées à titre indicatif.")
            for colonne, figure in zip(st.columns(3), resultats):
                with colonne:
                    st.image(figure["chemin_image"], width="stretch", alt=figure["legende"][:120])
                    pourcentage = max(0, min(100, round(figure["score"] * 100)))
                    st.markdown(f"""<div class="resultat"><b>{html.escape(figure['legende'][:70])}</b>
<span>{html.escape(nom_manuel(figure.get('source')))} · page {figure['page']} · ressemblance {pourcentage} %</span>
<div class="barre"><div style="width:{pourcentage}%"></div></div></div>""", unsafe_allow_html=True)
                    if figure.get("description"):
                        with st.expander("Description"):
                            st.caption(figure["description"])
                    st.button("Poser une question", key=f"q_{figure['chemin_image']}", on_click=questionner_figure,
                              args=(figure,), width="stretch")


if st.session_state.page == "image":
    with droite:
        page_recherche_image()
    st.stop()

with droite:
    chat = st.container(height=640, key="chat", border=False)

    saisie = st.chat_input("Décrivez votre problème ou posez votre question…")
    question = saisie or st.session_state.question

    with chat:
        if not conversation["echanges"] and not question:
            st.markdown('<div class="accueil"><h2>Bonjour, comment puis-je vous aider ?</h2>'
                        f'<p>Posez une question sur {html.escape("le manuel " + nom_manuel(manuel_choisi()) if manuel_choisi() else "vos manuels")}, procédures et schémas, ou utilisez la recherche par image.</p>'
                        '</div>', unsafe_allow_html=True)
            with st.container(key="suggestions"):
                for colonne, (libelle, texte) in zip(st.columns(len(SUGGESTIONS)), SUGGESTIONS.items()):
                    colonne.button(libelle, on_click=choisir, args=(texte,), width="stretch")

        for echange in conversation["echanges"]:
            afficher(echange)

        if question:
            st.session_state.question = None
            afficher({"question": question})
            with st.status("MaintiDoc consulte la documentation…") as statut:
                if st.session_state.mode == MODES[0]:
                    resultat = charger_agent().demander(question, st.session_state.active, source=manuel_choisi())
                else:
                    from rag.agent import repondre_rag
                    resultat = {**repondre_rag(question, source=manuel_choisi()), "outils": ["RAG classique"]}
                statut.update(label=f"Réponse trouvée en {resultat['duree']} s", state="complete")
            if not conversation["echanges"]:
                conversation["titre"] = question[:40] + ("…" if len(question) > 40 else "")
            conversation["echanges"].append({"question": question, **resultat})
            st.rerun()
