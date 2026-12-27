"""Étape 5 — Interface Streamlit de MaintiDoc, cliente de l'API (api/).

Lancer :  uv run python -m api                                 (API sur http://127.0.0.1:8000)
          uv run streamlit run app.py --server.port 8502      (interface)

L'interface n'appelle que l'API, avec le jeton reçu à la connexion : aucun accès direct à la base, aux
modèles ni aux fichiers. Le profil vient du jeton ; il n'est jamais envoyé par l'interface.
"""
import html
import os
import time
import uuid

import httpx
import streamlit as st
import streamlit.components.v1 as components

API = os.getenv("MAINTIDOC_API_URL", "http://127.0.0.1:8000").rstrip("/")
BOT_TELEGRAM = os.getenv("MAINTIDOC_TELEGRAM_BOT", "").strip().lstrip("@")   # nom affiché (facultatif)
DELAI_API = 330              # secondes : un peu plus que le délai maximal d'une génération côté API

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
.rubrique { background: #fff; border-radius: 12px; padding: 10px 16px; margin-bottom: 10px; }
.rubrique ul { margin: 0 0 4px; padding-left: 20px; }
.rubrique li { margin: 2px 0; line-height: 1.5; }
.rubrique .meta { margin: 8px 0 6px; }
.rubrique .precision { margin: 8px 0 2px; font-size: 16px; }
.description-ticket { white-space: pre-wrap; overflow-wrap: anywhere; background: #FBEAF0; border-radius: 10px;
    padding: 8px 12px; font-size: 14px; line-height: 1.5; }
.rubrique .titre-ticket { margin: 6px 0; }
.rubrique.cree .ticket-cree { font-size: 16px; }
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
.st-key-connexion { background: #fff; border-radius: 18px; padding: 30px 32px !important; max-width: 430px;
    margin: 9vh auto 0; }
.st-key-connexion h2 { font-size: 26px; font-weight: 500; margin: 6px 0 4px; padding: 0; }
.st-key-connexion [data-testid="stForm"] { border: none; padding: 0; }
.st-key-connexion [data-testid="stFormSubmitButton"] button { border-radius: 999px; background: #111; color: #fff;
    border: 1px solid #111; width: 100%; }
.st-key-connexion [data-testid="stFormSubmitButton"] button:hover { background: #72243E; border-color: #72243E; }
.st-key-connexion input { border-radius: 10px; }
.compte { font-size: 13.5px; margin: 2px 0 8px; }
.compte b { display: block; font-size: 14.5px; }
[data-testid="stChatInput"], [data-testid="stChatInput"] > div { border-radius: 26px !important; background: #fff !important; border: 1px solid #111 !important; }
[data-testid="stChatInput"] textarea { background: #fff !important; font-size: 16px; }
[data-testid="stChatInputSubmitButton"] { background: #111 !important; border-radius: 50%; color: #fff; }
</style>
""", unsafe_allow_html=True)

ICONE = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#F4C0D1" stroke-width="1.8" '
         'stroke-linecap="round" stroke-linejoin="round"><path d="M14 3v4a1 1 0 0 0 1 1h4"/>'
         '<path d="M17 21H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7l5 5v11a2 2 0 0 1-2 2z"/><path d="M9 9h1M9 13h6M9 17h6"/></svg>')


# ---------- Appels à l'API ----------
class ErreurAPI(Exception):
    """Erreur renvoyée par l'API, avec son message pour l'utilisateur."""


def jeton():
    return st.session_state.get("jeton")


SANS_JETON = "-"


def appeler(methode, chemin, jeton_=None, **options):
    """Requête à l'API avec le jeton de la session (ou celui donné ; SANS_JETON pour /auth/login et /health).
    401 : session terminée, retour à la page de connexion."""
    utilise = jeton_ or jeton()
    entetes = {"Authorization": f"Bearer {utilise}"} if utilise and utilise != SANS_JETON else {}
    try:
        reponse = httpx.request(methode, API + chemin, headers=entetes, timeout=DELAI_API, **options)
    except httpx.HTTPError:
        raise ErreurAPI("L'API MaintiDoc ne répond pas : lancez-la avec « uv run python -m api ».") from None
    if reponse.status_code == 401 and jeton_ is None and jeton():
        oublier_session("Votre session a expiré : reconnectez-vous.")
        st.rerun()
    if reponse.status_code >= 400:
        try:
            detail = reponse.json().get("detail")
        except ValueError:
            detail = None
        raise ErreurAPI(detail if isinstance(detail, str) else f"Erreur de l'API ({reponse.status_code}).")
    return reponse


# Les caches ont le jeton dans leur clé : un utilisateur ne reçoit jamais le résultat d'un autre.
@st.cache_data(ttl=60, show_spinner=False)
def liste_manuels(jeton_):
    """Documents indexés visibles par l'utilisateur : {document_id: fiche (libellé, titre, pages, comptes)}."""
    try:
        return {d["document_id"]: d for d in appeler("GET", "/documents", jeton_).json()}
    except ErreurAPI:
        return {}


@st.cache_data(ttl=300, show_spinner=False)
def modeles_utilises():
    try:
        return appeler("GET", "/health", SANS_JETON).json()["modeles"]
    except (ErreurAPI, KeyError):
        return {}


def image_permise(figure):
    """Octets de l'image d'une figure, si l'API la donne à cet utilisateur (sinon None : interdite ou absente)."""
    cache = st.session_state.setdefault("images", {})
    if figure["element_id"] not in cache:
        try:
            cache[figure["element_id"]] = appeler("GET", figure["url"]).content
        except ErreurAPI:
            cache[figure["element_id"]] = None
    return cache[figure["element_id"]]


def libelle(document_id):
    fiche = liste_manuels(jeton()).get(document_id)
    return fiche["libelle"] if fiche else document_id


def indexer_document(pdf, decrire):
    """Envoie le PDF à l'API (profil responsable) et affiche l'avancement de son indexation."""
    try:
        suivi = appeler("POST", "/documents", files={"pdf": (pdf.name, pdf.getvalue(), "application/pdf")},
                        data={"decrire": "true" if decrire else "false"}).json()
    except ErreurAPI as erreur:
        st.error(str(erreur))
        return
    with st.status("Indexation en cours…", expanded=True) as statut:
        vues = 0
        while True:
            for etape in suivi["etapes"][vues:]:
                statut.write(etape)
            vues = len(suivi["etapes"])
            if suivi["statut"] != "en cours":
                break
            time.sleep(2)
            suivi = appeler("GET", f"/indexations/{suivi['indexation_id']}").json()
        if suivi["statut"] != "terminée":
            statut.update(label="L'indexation a échoué.", state="error")
            return
        r = suivi.get("resultat") or {}
        statut.update(label=f"{pdf.name} indexé : {r.get('passages', 0)} passages, {r.get('tableaux', 0)} tableaux, "
                            f"{r.get('images', 0)} figures", state="complete")
    liste_manuels.clear()                    # les autres manuels restent dans l'index
    st.rerun()


TOUS = "Tous les manuels"


def manuel_choisi():
    """document_id du manuel sélectionné dans les paramètres, ou None pour chercher dans tous les manuels visibles."""
    choix = st.session_state.get("manuel", TOUS)
    return None if choix == TOUS or choix not in liste_manuels(jeton()) else choix


MODES = ["Agent LangChain (secours par le code)", "RAG classique"]
MODE_API = {MODES[0]: "agent", MODES[1]: "rag"}


# ---------- Conversations ----------
# Une conversation appartient à l'utilisateur connecté ; son identifiant est donné par l'API à la première
# question. Se déconnecter supprime les conversations côté API (et la mémoire de l'agent).
def _conversation_vide():
    return {"titre": "Nouvelle conversation", "echanges": [], "api_id": None,
            "utilisateur": st.session_state.get("identifiant")}


def initialiser():
    premiere = str(uuid.uuid4())
    st.session_state.update(conversations={premiere: _conversation_vide()}, active=premiere, question=None,
                            mode=st.session_state.get("mode", MODES[0]), page="assistant", manuel=TOUS, images={})


def oublier_session(message=None):
    for cle in ("jeton", "identifiant", "libelle_profil", "profil", "conversations", "active", "images",
                "code_telegram"):
        st.session_state.pop(cle, None)
    liste_manuels.clear()
    st.session_state.message_connexion = message


def se_deconnecter():
    for conv in st.session_state.get("conversations", {}).values():
        if conv.get("api_id"):
            try:
                appeler("DELETE", f"/conversations/{conv['api_id']}")
            except ErreurAPI:
                pass
    try:
        appeler("POST", "/auth/logout")
    except ErreurAPI:
        pass
    oublier_session("Vous êtes déconnecté.")


# ---------- Liaison Telegram : code à usage unique, jamais de mot de passe dans Telegram ----------
def relier_telegram():
    try:
        r = appeler("POST", "/telegram/code").json()
        st.session_state.code_telegram = {"code": r["code"], "expire": time.time() + r["expire_dans"]}
    except ErreurAPI as erreur:
        st.session_state.code_telegram = {"erreur": str(erreur)}


def delier_telegram():
    try:
        appeler("DELETE", "/telegram/liaison")
        st.session_state.code_telegram = {"message": "Compte Telegram délié : il ne reçoit plus aucune donnée."}
    except ErreurAPI as erreur:
        st.session_state.code_telegram = {"erreur": str(erreur)}


def section_telegram():
    st.markdown('<div class="titre-section">TELEGRAM</div>', unsafe_allow_html=True)
    try:
        liaison = appeler("GET", "/telegram/liaison").json()
    except ErreurAPI:
        liaison = None
    if liaison and liaison.get("relie"):
        depuis = (liaison.get("depuis") or "")[:16].replace("T", " à ")
        st.caption(f"Compte Telegram relié depuis le {depuis} (UTC).")
        st.button("Délier Telegram", key="delier_telegram", on_click=delier_telegram, width="stretch")
    st.button("Relier Telegram" if not (liaison and liaison.get("relie")) else "Relier un autre compte Telegram",
              key="relier_telegram", on_click=relier_telegram, width="stretch")
    etat = st.session_state.get("code_telegram") or {}
    if etat.get("erreur"):
        st.error(etat["erreur"])
    elif etat.get("message"):
        st.info(etat["message"])
    elif etat.get("code") and etat["expire"] > time.time():
        bot = f" @{BOT_TELEGRAM}" if BOT_TELEGRAM else ""
        st.code(f"/link {etat['code']}", language=None)
        st.caption(f"Envoyez cette commande au bot{bot} en discussion privée. Code à usage unique, valable jusqu'à "
                   f"{time.strftime('%H:%M', time.localtime(etat['expire']))}. Aucun mot de passe dans Telegram.")
        st.caption("⚠ Les messages passent par les serveurs de Telegram : n'y envoyez aucun document confidentiel.")


# ---------- Page de connexion ----------
def page_connexion():
    _, milieu, _ = st.columns([1, 1.25, 1])
    with milieu, st.container(key="connexion"):
        st.markdown('<div class="logo"><b>Md</b> MaintiDoc</div><h2>Connexion</h2>'
                    '<p style="color:#72243E;margin:0 0 14px">Assistant de maintenance sur vos manuels techniques.</p>',
                    unsafe_allow_html=True)
        if message := st.session_state.get("message_connexion"):
            st.info(message)
        with st.form("formulaire_connexion", border=False):
            identifiant = st.text_input("Identifiant", placeholder="tech.moteurs, tech.pompes ou responsable")
            mot_de_passe = st.text_input("Mot de passe", type="password")
            envoyer = st.form_submit_button("Se connecter")
        st.caption("Comptes de démonstration : chaque compte ne voit que les documents de son profil.")
        if envoyer:
            try:
                donnees = appeler("POST", "/auth/login", SANS_JETON, json={"identifiant": identifiant.strip(),
                                                                    "mot_de_passe": mot_de_passe}).json()
            except ErreurAPI as erreur:
                st.error(str(erreur))
                return
            st.session_state.update(jeton=donnees["access_token"], identifiant=donnees["identifiant"],
                                    profil=donnees["profil"], libelle_profil=donnees["libelle_profil"],
                                    message_connexion=None)
            initialiser()
            st.rerun()


if not jeton():
    page_connexion()
    st.stop()
if "conversations" not in st.session_state:
    initialiser()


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


def ouvrir(identifiant):
    st.session_state.update(active=identifiant, page="assistant")


def aller(page):
    st.session_state.page = page


def questionner_figure(figure):
    """Depuis la recherche par image : poser une question sur la figure trouvée."""
    nouvelle_conversation()
    st.session_state.update(page="assistant",
                            question=f"Explique la figure « {figure['legende'][:90]} » {figure['citation']}.")


def choisir(question):
    st.session_state.question = question


conversation = st.session_state.conversations[st.session_state.active]
if conversation.get("utilisateur") != st.session_state.identifiant:   # jamais la conversation d'un autre compte
    nouvelle_conversation(forcer=True)
    conversation = st.session_state.conversations[st.session_state.active]
manuels = liste_manuels(jeton())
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
                         if c["echanges"] and c.get("utilisateur") == st.session_state.identifiant]
            if not anciennes:
                st.markdown('<div class="aucune">Vos conversations apparaîtront ici.</div>', unsafe_allow_html=True)
            for identifiant, conv in anciennes:
                st.button(conv["titre"], key=f"conv_{identifiant}", on_click=ouvrir, args=(identifiant,),
                          width="stretch",
                          type="primary" if identifiant == st.session_state.active else "secondary")

        st.markdown('<div style="height:24px"></div>', unsafe_allow_html=True)
        with st.popover("⚙  Paramètres", width="stretch"):
            st.markdown(f'<div class="compte"><b>{html.escape(st.session_state.libelle_profil)}</b>'
                        f'Connecté : {html.escape(st.session_state.identifiant)}</div>', unsafe_allow_html=True)
            st.button("Se déconnecter", key="deconnexion", on_click=se_deconnecter, width="stretch")
            section_telegram()
            st.markdown(f'<div class="titre-section">MANUELS INDEXÉS ({len(manuels)})</div>', unsafe_allow_html=True)
            if not manuels:
                st.markdown('<div class="aucune">Aucun manuel indexé pour le moment.</div>', unsafe_allow_html=True)
            cartes = []
            for fiche in manuels.values():
                pages = f" · {fiche['pages']} pages" if fiche.get("pages") else ""
                chiffres = f"{fiche['passages']} passages · {fiche['tableaux']} tableaux · {fiche['figures']} figures"
                cartes.append(f"""
<div class="doc"><div class="carre">{ICONE}</div>
  <div><p>{html.escape(fiche['libelle'])}</p><span>{html.escape(fiche['titre'][:48])}{pages}</span>
  <span>{chiffres}</span></div></div>""")
            if cartes:
                st.markdown(f'<div class="manuels">{"".join(cartes)}</div>', unsafe_allow_html=True)
            st.selectbox("Manuel interrogé", [TOUS, *manuels], key="manuel",
                         format_func=lambda choix: choix if choix == TOUS else libelle(choix),
                         help="Limite les réponses et la recherche par image à un seul manuel.")
            st.radio("Mode de réponse", MODES, key="mode")
            m = modeles_utilises()
            if m:
                st.caption(f"Rédaction : {m['redaction']} · Vision : {m['vision']} · Traduction du dépannage : "
                           f"{m['traduction']} · Embeddings : {m['embeddings']} · Base : {m['base']}")
            st.divider()
            responsable = st.session_state.profil == "responsable"
            if not responsable:
                st.caption("L'ajout de documents est réservé au profil responsable.")
            pdf = st.file_uploader("Ajouter un document (PDF)", type="pdf", disabled=not responsable)
            decrire = st.checkbox("Décrire les images (plus lent)", value=True)
            deja = next((f for f in manuels.values() if f["fichier"] == (pdf.name if pdf else None)), None)
            if deja:
                st.caption(f"{deja['libelle']} est déjà indexé : seules ses lignes seront remplacées.")
            if pdf and responsable and st.button("Indexer ce document", width="stretch"):
                indexer_document(pdf, decrire)


# ---------- Brouillon de ticket : approuver, modifier, refuser ----------
DEBUT_BROUILLON, FIN_BROUILLON = "<!--brouillon-->", "<!--/brouillon-->"


def _remplacer_brouillon(echange, bloc_html):
    """Remplace le bloc du brouillon dans la réponse affichée par celui que renvoie l'API."""
    page = echange["affichage_html"]
    debut, fin = page.find(DEBUT_BROUILLON), page.find(FIN_BROUILLON)
    if debut >= 0 and fin > debut:
        echange["affichage_html"] = page[:debut] + bloc_html + page[fin + len(FIN_BROUILLON):]


def _etat_brouillon(echange):
    """État du brouillon de cet échange, gardé dans la conversation (statut, empreinte du contenu affiché)."""
    if "brouillon_etat" not in echange:
        b = echange["sortie"]["proposed_action"]
        echange["brouillon_etat"] = {"statut": "en_attente", "empreinte": echange.get("brouillon_empreinte"),
                                     "titre": b["title"], "description": b["description"], "message": "",
                                     "niveau": "info", "modifier": False}
    return echange["brouillon_etat"]


def agir_brouillon(echange, action):
    """Appel à l'API pour approuver, modifier ou refuser. Le numéro de ticket n'est affiché qu'après la
    réponse du serveur ; si le brouillon a changé (autre onglet), son nouveau contenu est affiché."""
    etat = _etat_brouillon(echange)
    if etat["statut"] != "en_attente":                 # double clic : l'action est déjà faite
        return
    demande_id = echange["demande_id"]
    corps = {"empreinte": etat["empreinte"]}
    if action == "modifier":
        corps |= {"titre": st.session_state[f"titre_{demande_id}"],
                  "description": st.session_state[f"description_{demande_id}"]}
    try:
        reponse = httpx.post(f"{API}/brouillons/{demande_id}/{action}", json=None if action == "refuser" else corps,
                             headers={"Authorization": f"Bearer {jeton()}"}, timeout=DELAI_API)
    except httpx.HTTPError:
        etat.update(message="L'API MaintiDoc ne répond pas : aucune action n'a été confirmée.", niveau="error")
        return
    if reponse.status_code == 401:
        oublier_session("Votre session a expiré : reconnectez-vous.")
        return
    try:
        donnees = reponse.json()
    except ValueError:
        donnees = {}
    brouillon = donnees.get("brouillon") if reponse.status_code >= 400 else donnees
    if brouillon:                                      # contenu et statut actuels, venus du serveur
        etat.update(statut=brouillon["statut"], empreinte=brouillon["empreinte"], titre=brouillon["titre"],
                    description=brouillon["description"])
        _remplacer_brouillon(echange, brouillon["brouillon_html"])
    message = donnees.get("message") if reponse.status_code < 400 else donnees.get("detail")
    etat["message"] = message if isinstance(message, str) else f"Erreur de l'API ({reponse.status_code})."
    etat["niveau"] = ("success" if reponse.status_code < 400 and etat["statut"] == "cree" else
                      "info" if reponse.status_code < 400 else "warning" if reponse.status_code in (409, 503)
                      else "error")
    if reponse.status_code < 400 or brouillon:
        etat["modifier"] = False


def basculer_modification(echange, ouvrir):
    etat = _etat_brouillon(echange)
    etat["modifier"], etat["message"] = ouvrir, ""
    if ouvrir:                                         # le formulaire part du contenu affiché
        st.session_state[f"titre_{echange['demande_id']}"] = etat["titre"]
        st.session_state[f"description_{echange['demande_id']}"] = etat["description"]


def actions_brouillon(echange):
    """Sous le brouillon : « Approuver et créer », « Modifier », « Refuser » (aucun bouton une fois traité)."""
    etat, demande_id = _etat_brouillon(echange), echange["demande_id"]
    if etat["message"]:
        getattr(st, etat["niveau"])(etat["message"])
    if etat["statut"] != "en_attente":
        return
    if etat["modifier"]:
        with st.form(key=f"form_{demande_id}", border=True):
            st.text_input("Titre", key=f"titre_{demande_id}", max_chars=120)
            st.text_area("Description", key=f"description_{demande_id}", max_chars=2000, height=240)
            st.caption("Toute modification annule l'approbation précédente : le nouveau contenu devra être validé.")
            with st.container(horizontal=True):
                st.form_submit_button("Enregistrer les modifications", type="primary", icon=":material/save:",
                                      on_click=agir_brouillon, args=(echange, "modifier"))
                st.form_submit_button("Annuler", on_click=basculer_modification, args=(echange, False))
        return
    with st.container(horizontal=True, key=f"actions_{demande_id}"):
        st.button("Approuver et créer", type="primary", icon=":material/check:", key=f"approuver_{demande_id}",
                  on_click=agir_brouillon, args=(echange, "approuver"))
        st.button("Modifier", icon=":material/edit:", key=f"modifier_{demande_id}",
                  on_click=basculer_modification, args=(echange, True))
        st.button("Refuser", icon=":material/close:", key=f"refuser_{demande_id}",
                  on_click=agir_brouillon, args=(echange, "refuser"))


# ---------- Zone de conversation ----------
def afficher(echange):
    photo = f" 📎 {html.escape(echange['photo'])}" if echange.get("photo") else ""
    st.markdown(f'<div class="q"><p>{html.escape(echange["question"])}{photo}</p></div>', unsafe_allow_html=True)
    if echange.get("photo_octets"):             # la photo envoyée, puis ce que je vois / dit le manuel / manque
        st.image(echange["photo_octets"], width=380, caption="Votre photo", alt="Photo jointe à la question")
    if "reponse" not in echange:
        return
    st.html(echange["affichage_html"])          # bloc mis en forme par l'API (rag/affichage.py)
    if (echange.get("sortie") or {}).get("proposed_action") and echange.get("demande_id"):
        actions_brouillon(echange)
    figures = echange.get("figures") or []
    if not figures:
        return
    # La figure la plus proche en grand ; les autres dans un volet fermé
    figures = [f for f in figures if image_permise(f)]       # image donnée par l'API pour cet utilisateur
    if not figures:
        return
    principale, *autres = figures
    st.image(image_permise(principale), caption=f"{principale['titre']} {principale['citation']}",
             width="stretch", alt=principale["titre"])
    if autres:
        with st.expander(f"Autres figures proches ({len(autres[:3])})"):
            for figure in autres[:3]:
                st.image(image_permise(figure), caption=f"{figure['titre']} {figure['citation']}",
                         width="stretch", alt=figure["titre"])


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
<span>{html.escape(figure['libelle'])} · page {figure['page']} · ressemblance {pourcentage} %</span>
<div class="barre"><div style="width:{pourcentage}%"></div></div></div>""")
    if figure.get("description"):
        with st.expander("Description"):
            st.caption(figure["description"])
    st.button("Poser une question", key=f"q_{figure['element_id']}", on_click=questionner_figure,
              args=(figure,), width="stretch")


def page_recherche_image():
    with st.container(key="page_image"):
        st.markdown("<h2>Recherche par image</h2><p style='color:#72243E'>Ajoutez une photo ou une capture : "
                    "MaintiDoc retrouve les figures des manuels qui lui ressemblent le plus (CLIP).</p>",
                    unsafe_allow_html=True)
        photo = st.file_uploader("Photo à rechercher", type=["png", "jpg", "jpeg"], key="photo_recherche")
        if not photo:
            return
        source = manuel_choisi()
        perimetre = libelle(source) if source else "tous les manuels"
        with st.spinner(f"Comparaison avec les figures ({perimetre})…"):
            try:
                resultats = appeler("POST", "/recherche-image",
                                    files={"photo": ("photo", photo.getvalue(), photo.type or "image/png")},
                                    data={"k": "3", **({"document_id": source} if source else {})}).json()
            except ErreurAPI as erreur:
                st.error(str(erreur))
                return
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

    saisie = st.chat_input("Décrivez votre problème ou posez votre question… (photo PNG ou JPEG possible)",
                           accept_file=True, file_type=["png", "jpg", "jpeg"], max_upload_size=5)
    photo = saisie.files[0] if saisie and saisie.files else None
    question = (saisie.text.strip() if saisie and saisie.text else "") or (
        "Que signifie ce que montre cette photo ?" if photo else st.session_state.question)

    with chat:
        if not conversation["echanges"] and not question:
            st.markdown('<div class="accueil"><h2>Bonjour, comment puis-je vous aider ?</h2>'
                        + (f'<p>Posez une question sur {html.escape("le manuel " + libelle(manuel_choisi()) if manuel_choisi() else "vos manuels")}, procédures et schémas, ou utilisez la recherche par image.</p>'
                           if manuels else '<p>Aucun manuel n\'est accessible avec ce compte.</p>')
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
            envoi = {"question": question, "photo": photo.name if photo else None,
                     "photo_octets": photo.getvalue() if photo else None}
            afficher(envoi)
            champs = {"question": question, "conversation_id": conversation["api_id"],
                      "document_id": manuel_choisi(), "mode": MODE_API[st.session_state.mode]}
            with st.status("MaintiDoc analyse la photo et consulte la documentation…" if photo
                           else "MaintiDoc consulte la documentation…") as statut:
                try:
                    if photo:                    # multipart : la photo et les champs de la question
                        resultat = appeler("POST", "/questions", data={c: v for c, v in champs.items() if v},
                                           files={"photo": (photo.name, envoi["photo_octets"],
                                                            photo.type or "image/jpeg")}).json()
                    else:
                        resultat = appeler("POST", "/questions", json=champs).json()
                except ErreurAPI as erreur:
                    statut.update(label=str(erreur), state="error")
                    st.stop()
                statut.update(label=f"Réponse trouvée en {resultat['duree']} s", state="complete")
            conversation["api_id"] = resultat["conversation_id"]
            if not conversation["echanges"]:
                conversation["titre"] = question[:40] + ("…" if len(question) > 40 else "")
            conversation["echanges"].append({**envoi, **resultat})
            st.session_state.montrer = True
            st.rerun()
