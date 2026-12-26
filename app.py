"""Étape 5 — Interface Streamlit de MaintiDoc.

Lancer :  uv run streamlit run app.py --server.port 8502
"""
import html
import uuid

import pymupdf
import streamlit as st
import streamlit.components.v1 as components

from rag import config
from rag.acces import MENTION, PROFILS, DocumentIntrouvable, chemin_image, chemin_pdf
from rag.affichage import reponse_html
from rag.documents import libelle
from rag.recherche import citation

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
    font-weight: 400; padding: 6px 10px; overflow: hidden; }
.st-key-historique .stButton button div { min-width: 0; max-width: 100%; justify-content: flex-start; }
.st-key-historique .stButton button > div { width: 100%; }
.st-key-historique .stButton button p { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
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
[data-testid="stLayoutWrapper"]:has(> .st-key-chat), .st-key-chat { height: calc(100vh - 8.5rem) !important; min-height: 420px; flex: 0 0 auto !important; }
[data-testid="stElementContainer"]:has(iframe[height="0"]) { display: none; }
.accueil { text-align: center; margin: 90px 0 26px; }
.accueil h2 { font-size: 30px; font-weight: 500; margin: 0 0 8px; padding: 0; color: #111; }
.accueil p { color: #72243E; margin: 0 !important; }
.st-key-suggestions .stButton button { border-radius: 14px; border: 1px solid #F4C0D1; background: #FBEAF0;
    min-height: 64px; font-weight: 400; }
.st-key-suggestions .stButton button:hover { background: #111; color: #fff; }

.q { display: flex; justify-content: flex-end; margin: 6px 0 10px; }
.q p { background: #111; color: #fff; padding: 10px 16px; border-radius: 20px; margin: 0; max-width: 80%; }
.r { background: #FBEAF0; border-radius: 18px; padding: 16px 20px; margin-bottom: 8px; max-width: 92%; font-size: 15px; }
.r p { margin: 0 0 8px; line-height: 1.55; }
.r .txt { font-size: 16px; }
.meta { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; font-size: 13px; color: #72243E; margin: 2px 0 12px; }
.page { display: inline-block; border: 1px solid #111; color: #111; border-radius: 999px; padding: 1px 10px; background: #fff; font-size: 13px; }
.extrait { background: #fff; border-radius: 12px; padding: 12px 16px; }
.titre-bloc { font-size: 13px; font-weight: 600; color: #72243E; margin-bottom: 6px; }
.titre-extrait { font-weight: 600; font-size: 14px; margin-bottom: 8px; }
.extrait .citation-manuel { margin: 0; font-size: 14px; color: #333; overflow-wrap: anywhere; }
.extrait mark { background: #F4C0D1; color: #111; padding: 0 3px; border-radius: 4px; }
.tableau { overflow-x: auto; }
.tableau table { border-collapse: collapse; font-size: 14px; }
.tableau th, .tableau td { border: 1px solid #E5C3CF; padding: 6px 14px; text-align: left; vertical-align: top; }
.tableau th { background: #FBEAF0; font-weight: 600; }
.note { font-size: 12.5px; color: #72243E; margin-top: 8px; }
.probleme { font-size: 17px; margin-bottom: 10px; }
.cause { background: #fff; border-radius: 12px 12px 0 0; padding: 10px 14px 4px; margin-top: 8px; font-size: 15px; line-height: 1.5; }
.cause:not(:has(+ .original)) { border-radius: 12px; padding-bottom: 10px; }
.solution { margin-top: 2px; }
.original { background: #fff; border-radius: 0 0 12px 12px; padding: 0 14px 10px; font-size: 13px; color: #555; line-height: 1.45; }
.securite { background: #FFF4D6; border-radius: 12px 12px 0 0; padding: 10px 14px 6px; margin-top: 14px; font-size: 15px; line-height: 1.5; }
.securite:not(:has(+ .original)) { border-radius: 12px; }
.securite + .original { background: #FFF4D6; }
.r details { margin-top: 12px; border-top: 1px dashed #ED93B1; padding-top: 8px; font-size: 13px; }
.r summary { color: #72243E; cursor: pointer; }
.passage { margin-top: 10px; }
.passage em { color: #72243E; margin-left: 4px; }
.passage p { margin: 4px 0 0; color: #444; overflow-wrap: anywhere; }
.r .technique { margin: 10px 0 0; color: #72243E; }
.alerte { background: #FFF4D6; border-radius: 12px; padding: 8px 12px; margin: 0 0 10px; font-size: 14px; color: #5C3D00; }
.st-key-chat [data-testid="stImage"] img { max-height: max(300px, calc(100vh - 27rem)); width: auto !important; max-width: 100%; margin: 0 auto; display: block; }
.st-key-chat [data-testid="stImageCaption"] { text-align: center; color: #333; font-size: 14px; }

.st-key-nav_image button { margin-top: 6px; }
.st-key-nav_image [data-testid="stBaseButton-primary"] { background: #F4C0D1 !important; color: #111 !important; border-color: #F4C0D1 !important; }
.st-key-page_image { background: #fff; border-radius: 18px; padding: 22px 26px !important; min-height: calc(100vh - 3rem); }
.st-key-page_image h2 { font-size: 28px; font-weight: 500; margin: 0 0 4px; padding: 0; }
.st-key-page_image [data-testid="stImage"] img { max-height: 340px; max-width: 100%; width: auto !important; margin: 0 auto; display: block; }
.sous-titre { font-size: 14px; font-weight: 600; color: #72243E; margin: 6px 0; }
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


def profil_actif():
    """Profil de démonstration choisi dans les paramètres (None : aucun document accessible)."""
    return st.session_state.get("profil")


# Les caches dépendent du profil : il fait partie de leur clé, un profil ne reçoit jamais le résultat d'un autre.
@st.cache_data(ttl=60, show_spinner=False)
def liste_manuels(profil):
    """Manuels indexés visibles par le profil et leurs statistiques : {nom du PDF: {"texte": n, …}}."""
    from rag.indexation import manuels_indexes
    return manuels_indexes(profil)


@st.cache_data(show_spinner=False)
def infos_pdf(source, profil):
    """Titre et nombre de pages d'un manuel, lus dans data/pdf, si le profil peut l'ouvrir."""
    try:
        doc = pymupdf.open(chemin_pdf(profil, source))
    except DocumentIntrouvable:
        return libelle(source), None
    return (doc.metadata or {}).get("title") or libelle(source), doc.page_count


def image_permise(figure):
    """Chemin de l'image si le profil peut l'ouvrir (requête filtrée par profil), sinon None."""
    try:
        return str(chemin_image(profil_actif(), figure.get("chemin_image")))
    except DocumentIntrouvable:
        return None


def manuel_choisi():
    """Nom du PDF sélectionné dans les paramètres, ou None pour chercher dans tous les manuels visibles."""
    choix = st.session_state.get("manuel", TOUS)
    return None if choix == TOUS or choix not in liste_manuels(profil_actif()) else choix


MODES = ["Agent LangChain (secours par le code)", "RAG classique"]


# ---------- Conversations (une par thread de l'agent) ----------
# Chaque conversation appartient à un profil : la liste, l'affichage et la mémoire de l'agent (clé profil +
# conversation) ne mélangent jamais deux profils. Changer de profil ouvre une nouvelle conversation.
def _conversation_vide():
    return {"titre": "Nouvelle conversation", "echanges": [], "profil": profil_actif()}


if "conversations" not in st.session_state:
    premiere = str(uuid.uuid4())
    st.session_state.update(conversations={premiere: _conversation_vide()},
                            active=premiere, question=None, mode=MODES[0],
                            page="assistant")


SEUIL_RESSEMBLANCE = 0.75     # similarité CLIP minimale pour considérer qu'une photo correspond à une figure


def nouvelle_conversation(forcer=False):
    active = st.session_state.conversations[st.session_state.active]
    if active["echanges"] or forcer:                         # on ne crée pas deux conversations vides
        identifiant = str(uuid.uuid4())
        st.session_state.conversations = {identifiant: _conversation_vide(),
                                           **{i: c for i, c in st.session_state.conversations.items()
                                              if c["echanges"]}}
        st.session_state.active = identifiant
    st.session_state.update(question=None, page="assistant")


def changer_profil():
    """Nouveau profil : nouvelle conversation, choix du manuel remis à « tous » (il peut être interdit)."""
    st.session_state.manuel = TOUS
    nouvelle_conversation(forcer=True)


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
if conversation.get("profil") != profil_actif():             # sécurité : jamais la conversation d'un autre profil
    nouvelle_conversation(forcer=True)
    conversation = st.session_state.conversations[st.session_state.active]
manuels = liste_manuels(profil_actif())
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
            anciennes = [(i, c) for i, c in st.session_state.conversations.items()
                         if c["echanges"] and c.get("profil") == profil_actif()]
            if not anciennes:
                st.markdown('<div class="aucune">Vos conversations apparaîtront ici.</div>', unsafe_allow_html=True)
            for identifiant, conv in anciennes:
                st.button(conv["titre"], key=f"conv_{identifiant}", on_click=ouvrir, args=(identifiant,),
                          width="stretch",
                          type="primary" if identifiant == st.session_state.active else "secondary")

        st.markdown('<div style="height:24px"></div>', unsafe_allow_html=True)
        with st.popover("⚙  Paramètres", width="stretch"):
            st.selectbox("Profil", [None, *PROFILS], key="profil", on_change=changer_profil,
                         format_func=lambda p: "Aucun profil" if p is None else PROFILS[p]["libelle"],
                         help="Chaque profil ne voit que les documents de ses groupes. Changer de profil ouvre "
                              "une nouvelle conversation.")
            st.caption(MENTION)
            st.markdown(f'<div class="titre-section">MANUELS INDEXÉS ({len(manuels)})</div>', unsafe_allow_html=True)
            if not manuels:
                st.markdown('<div class="aucune">' + ("Aucun document : choisissez un profil." if profil_actif() is None
                            else "Aucun manuel indexé pour le moment.") + '</div>', unsafe_allow_html=True)
            cartes = []
            for source, compte in manuels.items():
                titre, nb_pages = infos_pdf(source, profil_actif())
                pages = f" · {nb_pages} pages" if nb_pages else ""
                chiffres = (f"{compte.get('texte', 0)} passages · {compte.get('tableau', 0)} tableaux · "
                            f"{compte.get('image', 0)} figures")
                cartes.append(f"""
<div class="doc"><div class="carre">{ICONE}</div>
  <div><p>{html.escape(libelle(source))}</p><span>{html.escape(titre[:48])}{pages}</span>
  <span>{chiffres}</span></div></div>""")
            if cartes:
                st.markdown(f'<div class="manuels">{"".join(cartes)}</div>', unsafe_allow_html=True)
            st.selectbox("Manuel interrogé", [TOUS, *manuels], key="manuel",
                         format_func=lambda choix: choix if choix == TOUS else libelle(choix),
                         help="Limite les réponses et la recherche par image à un seul manuel.")
            st.radio("Mode de réponse", MODES, key="mode")
            st.caption(f"Rédaction : {config.LLM_TEXTE} · Vision : {config.LLM} · Traduction du dépannage : opus-mt-en-fr · Embeddings : {config.EMBED} "
                       "· Base : PGVector")
            st.divider()
            if profil_actif() != "responsable":
                st.caption("L'ajout de documents est réservé au profil responsable.")
            pdf = st.file_uploader("Ajouter un document (PDF)", type="pdf",
                                   disabled=profil_actif() != "responsable")
            decrire = st.checkbox("Décrire les images (plus lent)", value=True)
            if pdf and pdf.name in manuels:
                st.caption(f"{libelle(pdf.name)} est déjà indexé : seules ses lignes seront remplacées.")
            if pdf and profil_actif() == "responsable" and st.button("Indexer ce document", width="stretch"):
                config.DOSSIER_PDF.mkdir(parents=True, exist_ok=True)
                chemin = config.DOSSIER_PDF / pdf.name
                chemin.write_bytes(pdf.getvalue())
                from rag.indexation import indexer_pdf
                with st.status("Indexation en cours…", expanded=True) as statut:
                    compte = indexer_pdf(chemin, decrire=decrire, progression=statut.write)
                    statut.update(label=f"{libelle(pdf.name)} indexé : {compte['passages']} passages, "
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
    st.html(reponse_html(echange))
    figures = echange.get("figures") or []
    if not figures:
        return
    # La figure la plus proche en grand ; les autres dans un volet fermé
    titre = lambda f: f.get("titre_court") or f["legende"][:80]
    figures = [f for f in figures if image_permise(f)]       # ouverture de l'image vérifiée pour le profil
    if not figures:
        return
    principale, *autres = figures
    st.image(image_permise(principale), caption=f"{titre(principale)} {citation(principale)}",
             width="stretch", alt=titre(principale))
    if autres:
        with st.expander(f"Autres figures proches ({len(autres[:3])})"):
            for figure in autres[:3]:
                st.image(image_permise(figure), caption=f"{titre(figure)} {citation(figure)}",
                         width="stretch", alt=titre(figure))


def montrer_derniere_question():
    """Après une réponse, place le début de l'échange en haut du fil : la question et la réponse restent visibles
    même si des figures suivent."""
    components.html(f"""<script>/* {uuid.uuid4()} */
const fil = window.parent.document.querySelector('.st-key-chat');
const placer = () => {{ const q = fil && [...fil.querySelectorAll('.q')].pop();
  if (q) fil.scrollTop += q.getBoundingClientRect().top - fil.getBoundingClientRect().top - 16; }};
[100, 500, 1200].forEach(t => setTimeout(placer, t));
</script>""", height=0)


def carte_figure(figure):
    """Figure trouvée par la recherche par image : image, légende, ressemblance, description et question."""
    chemin = image_permise(figure)
    if not chemin:
        return
    st.image(chemin, width="stretch", alt=figure["legende"][:120])
    pourcentage = max(0, min(100, round(figure["score"] * 100)))
    st.html(f"""<div class="resultat"><b>{html.escape(figure['legende'][:90])}</b>
<span>{html.escape(libelle(figure.get('source')))} · page {figure['page']} · ressemblance {pourcentage} %</span>
<div class="barre"><div style="width:{pourcentage}%"></div></div></div>""")
    if figure.get("description"):
        with st.expander("Description"):
            st.caption(figure["description"])
    st.button("Poser une question", key=f"q_{figure['chemin_image']}", on_click=questionner_figure,
              args=(figure,), width="stretch")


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

        source = manuel_choisi()
        perimetre = libelle(source) if source else "tous les manuels"
        with st.spinner(f"Comparaison avec les figures ({perimetre})…"):
            resultats = figures_par_photo(chemin, k=3, source=source, profil=profil_actif())
        if not resultats or resultats[0]["score"] < SEUIL_RESSEMBLANCE:
            st.warning("Aucune figure des manuels ne ressemble vraiment à cette photo. "
                       "Les plus proches sont affichées à titre indicatif.")
        gauche_img, droite_img = st.columns(2, gap="large")
        with gauche_img:
            st.html('<div class="sous-titre">Votre image</div>')
            st.image(photo, width="stretch", alt="Image envoyée")
        if not resultats:
            return
        with droite_img:
            st.html('<div class="sous-titre">Figure la plus ressemblante</div>')
            carte_figure(resultats[0])
        if resultats[1:]:
            st.html('<div class="sous-titre">Autres figures</div>')
            for colonne, figure in zip(st.columns(2, gap="large"), resultats[1:]):
                with colonne:
                    carte_figure(figure)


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
                        + (f'<p>Posez une question sur {html.escape("le manuel " + libelle(manuel_choisi()) if manuel_choisi() else "vos manuels")}, procédures et schémas, ou utilisez la recherche par image.</p>'
                           if profil_actif() else '<p>Choisissez d\'abord un profil dans ⚙ Paramètres : sans profil, aucun document n\'est accessible.</p>')
                        + '</div>', unsafe_allow_html=True)
            with st.container(key="suggestions"):
                for colonne, (nom_bouton, texte) in zip(st.columns(len(SUGGESTIONS)), SUGGESTIONS.items()):
                    colonne.button(nom_bouton, on_click=choisir, args=(texte,), width="stretch")

        for echange in conversation["echanges"]:
            afficher(echange)
        if st.session_state.pop("montrer", False) or question:
            montrer_derniere_question()

        if question:
            st.session_state.question = None
            afficher({"question": question})
            with st.status("MaintiDoc consulte la documentation…") as statut:
                if st.session_state.mode == MODES[0]:
                    resultat = charger_agent().demander(question, st.session_state.active, source=manuel_choisi(),
                                                        profil=profil_actif())
                else:
                    from rag.agent import repondre_rag
                    resultat = {**repondre_rag(question, source=manuel_choisi(), profil=profil_actif()),
                                "outils": ["RAG classique"]}
                statut.update(label=f"Réponse trouvée en {resultat['duree']} s", state="complete")
            if not conversation["echanges"]:
                conversation["titre"] = question[:40] + ("…" if len(question) > 40 else "")
            conversation["echanges"].append({"question": question, **resultat})
            st.session_state.montrer = True
            st.rerun()
