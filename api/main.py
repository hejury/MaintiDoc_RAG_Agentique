"""Routes de l'API MaintiDoc.

Lancer :  uv run python -m api        (http://127.0.0.1:8000 ; documentation interactive sur /docs)

Le profil de l'utilisateur vient uniquement du jeton JWT vérifié par le serveur (Authorization: Bearer …) ;
aucun champ, paramètre ni en-tête envoyé par le client ne peut le changer. Les droits sont ceux de
rag/acces.py : un document ou une figure interdit reçoit la même réponse 404 qu'un élément inexistant.
Une seule génération (réponse, recherche par image, indexation) à la fois : le PC n'a que 8 Go de RAM.
Les journaux ne contiennent ni question ni photo : route, code de retour, durée et identifiant seulement.

Bot Telegram (bot_telegram/) : il s'identifie avec le secret du bot (en-tête X-MaintiDoc-Bot) et donne l'identifiant
Telegram de l'auteur du message (X-Telegram-Id). L'API cherche à chaque requête le compte MaintiDoc relié
(api/liaisons.py) et applique ses droits ; un compte Telegram non relié reçoit 401 et aucune donnée.
"""
import hmac
import io
import logging
import re
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError
from sqlalchemy import text

from api import schemas
from api.assistant import Assistant
from api.liaisons import Liaisons
from api.reglages import charger_reglages
from api.securite import Authentification, AuthentificationRefusee, TropDEssais, Utilisateur

journal = logging.getLogger("maintidoc.api")

INTROUVABLE = "Élément introuvable."
CONVERSATIONS_MAX = 50                   # par utilisateur : les plus anciennes sont oubliées
FORMATS_PHOTO = {"PNG": "image/png", "JPEG": "image/jpeg"}
NOM_PDF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}\.pdf")
CHEMIN_LOCAL = re.compile(r"(?:[A-Za-z]:[\\/]|/(?:home|Users|tmp|mnt)/)[^\s'\"]*")

ENTETE_BOT, ENTETE_TELEGRAM = "X-MaintiDoc-Bot", "X-Telegram-Id"
NON_RELIE = "Compte Telegram non relié à MaintiDoc : envoyez /link avec le code affiché dans MaintiDoc."
CODE_REFUSE = ("Code invalide, expiré ou déjà utilisé : demandez-en un nouveau dans MaintiDoc "
               "(Paramètres, « Relier Telegram »).")

ERREURS = {401: {"model": schemas.Erreur, "description": "Jeton absent, expiré, modifié ou révoqué"},
           404: {"model": schemas.Erreur, "description": "Élément inexistant ou interdit (même réponse)"}}


class Occupe(Exception):
    pass


class DelaiDepasse(Exception):
    pass


class Generation:
    """Un seul calcul lourd à la fois. Le verrou est rendu par le travail lui-même : après un délai dépassé,
    la génération suivante attend la vraie fin de la précédente."""

    def __init__(self, reglages):
        self.reglages = reglages
        self.verrou = threading.Lock()

    def lancer(self, travail, delai=None, attendre=True):
        if not self.verrou.acquire(timeout=self.reglages.attente_generation_s):
            raise Occupe()
        fin, sortie = threading.Event(), {}

        def executer():
            try:
                sortie["valeur"] = travail()
            except BaseException as erreur:          # transmis à la requête
                sortie["erreur"] = erreur
            finally:
                self.verrou.release()
                fin.set()
        threading.Thread(target=executer, daemon=True, name="generation").start()
        if not attendre:
            return None
        if not fin.wait(delai or self.reglages.delai_generation_s):
            raise DelaiDepasse()
        if "erreur" in sortie:
            raise sortie["erreur"]
        return sortie["valeur"]


class Conversations:
    """Conversation → propriétaire. Une conversation appartient à un seul utilisateur."""

    def __init__(self):
        self._c, self._verrou = OrderedDict(), threading.Lock()

    def creer(self, identifiant):
        with self._verrou:
            cle = uuid.uuid4()
            self._c[cle] = identifiant
            siennes = [c for c, p in self._c.items() if p == identifiant]
            for ancienne in siennes[:-CONVERSATIONS_MAX]:
                del self._c[ancienne]
            return cle

    def appartient(self, cle, identifiant):
        with self._verrou:
            return self._c.get(cle) == identifiant

    def supprimer(self, cle, identifiant):
        with self._verrou:
            if self._c.get(cle) != identifiant:
                return False
            del self._c[cle]
            return True


def sans_chemin(texte):
    return CHEMIN_LOCAL.sub("[fichier]", str(texte))


def creer_app(reglages=None, assistant=None):
    """Application FastAPI. Sans réglages, ils sont lus dans l'environnement : sans secret JWT, le démarrage
    échoue (ConfigurationInvalide)."""
    reglages = reglages or charger_reglages()
    assistant = assistant or Assistant()
    auth = Authentification(reglages)
    generation = Generation(reglages)
    conversations = Conversations()
    indexations = {}
    liaisons = Liaisons(reglages.schema_revocations) if reglages.schema_revocations else None
    echecs_liaison, verrou_echecs = {}, threading.Lock()

    app = FastAPI(title="MaintiDoc API", version="1.0",
                  description="Assistant de maintenance sur manuels techniques (RAG agentique). "
                              "Connectez-vous avec POST /auth/login, puis « Authorize » avec le jeton reçu.")
    app.state.reglages, app.state.assistant, app.state.generation = reglages, assistant, generation

    # ---------- Préchauffage : modèles chargés au démarrage, pas à la première question ----------
    def prechauffer():
        debut = time.time()
        try:
            durees = assistant.prechauffer()
        except Exception as erreur:              # l'API répond quand même : la première question chargera
            journal.warning("Préchauffage en échec : %s", type(erreur).__name__)
            return
        journal.info("Préchauffage des modèles en %.1f s : %s", time.time() - debut, durees)

    if hasattr(assistant, "prechauffer"):
        app.router.on_startup.append(
            lambda: threading.Thread(target=prechauffer, name="prechauffage", daemon=True).start())

    # ---------- Journal et erreurs : jamais de question, de photo ni de détail interne ----------
    @app.middleware("http")
    async def journaliser(request: Request, suivant):
        debut = time.time()
        longueur = request.headers.get("content-length")
        if request.method == "POST" and longueur and longueur.isdigit() \
                and int(longueur) > max(reglages.pdf_max_octets, reglages.photo_max_octets) + 1_000_000:
            reponse = JSONResponse({"detail": "Fichier trop volumineux."}, status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        else:
            reponse = await suivant(request)
        route = request.scope.get("route")
        journal.info("%s %s %s %.0f ms utilisateur=%s", request.method, getattr(route, "path", "?"),
                     reponse.status_code, 1000 * (time.time() - debut),
                     getattr(request.state, "identifiant", "-"))
        return reponse

    @app.exception_handler(RequestValidationError)
    async def requete_invalide(request, erreur):
        messages = []
        for e in erreur.errors():
            champ = ".".join(str(x) for x in e.get("loc", ())[1:]) or "requête"
            messages.append(f"{champ} : {'champ non autorisé' if e.get('type') == 'extra_forbidden' else e.get('msg')}")
        return JSONResponse({"detail": "Requête invalide. " + " ; ".join(messages)}, 422)

    @app.exception_handler(Exception)
    async def erreur_interne(request, erreur):
        journal.error("erreur interne %s sur %s", type(erreur).__name__, request.url.path)
        return JSONResponse({"detail": "Erreur interne du serveur."}, 500)

    # ---------- Authentification : jeton JWT (Streamlit, Swagger) ou bot Telegram relié ----------
    porteur = HTTPBearer(auto_error=False)

    def par_jeton(request, credentials):
        if credentials is None:
            raise HTTPException(401, "Authentification requise.", headers={"WWW-Authenticate": "Bearer"})
        try:
            u = auth.verifier(credentials.credentials)
        except AuthentificationRefusee:
            raise HTTPException(401, "Jeton invalide ou expiré : reconnectez-vous.",
                                headers={"WWW-Authenticate": "Bearer"}) from None
        request.state.identifiant = u.identifiant
        request.state.jeton = credentials.credentials      # transmis au client MCP (identité), jamais enregistré
        return u

    def bot_reconnu(request):
        """Le secret du bot, comparé en temps constant ; puis l'identifiant Telegram (entier positif)."""
        secret = request.headers.get(ENTETE_BOT) or ""
        if not (reglages.secret_bot and liaisons and hmac.compare_digest(secret.encode(), reglages.secret_bot.encode())):
            raise HTTPException(401, "Bot non reconnu.")
        brut = request.headers.get(ENTETE_TELEGRAM) or ""
        if not re.fullmatch(r"[1-9][0-9]{0,15}", brut):
            raise HTTPException(401, NON_RELIE)
        return int(brut)

    def base_liaisons(travail):
        try:
            return travail()
        except HTTPException:
            raise
        except Exception:
            journal.error("base des liaisons Telegram injoignable")
            raise HTTPException(503, "Base indisponible : réessayez dans un instant.") from None

    def utilisateur(request: Request,
                    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(porteur)]):
        """Jeton JWT ; ou bien bot + compte Telegram relié : droits du compte MaintiDoc relié, lus à chaque
        requête. Pour le bot, un jeton interne de courte durée porte l'identité jusqu'au serveur MCP ; il n'est
        jamais renvoyé et il est révoqué à la fin de la requête."""
        if credentials is not None or ENTETE_BOT not in request.headers:
            yield par_jeton(request, credentials)
            return
        telegram_id = bot_reconnu(request)
        identifiant = base_liaisons(lambda: liaisons.compte(telegram_id))
        compte = reglages.comptes.get(identifiant) if identifiant else None
        if compte is None:
            raise HTTPException(401, NON_RELIE)
        interne, _ = auth.emettre(compte, duree_s=int(reglages.delai_generation_s) + 120)
        u = auth.verifier(interne)
        request.state.identifiant, request.state.jeton, request.state.telegram = u.identifiant, interne, True
        try:
            yield u
        finally:
            try:
                auth.revoquer(u)
            except Exception:
                journal.warning("révocation du jeton interne du bot impossible (il expire de lui-même)")

    def utilisateur_web(request: Request,
                        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(porteur)]) -> Utilisateur:
        """Jeton JWT seulement : actions réservées à l'interface web (liaison Telegram, ajout de documents)."""
        return par_jeton(request, credentials)

    Connecte = Annotated[Utilisateur, Depends(utilisateur)]
    ConnecteWeb = Annotated[Utilisateur, Depends(utilisateur_web)]

    def responsable(u: ConnecteWeb) -> Utilisateur:
        if u.profil != "responsable":
            raise HTTPException(403, "Action réservée au profil responsable.")
        return u

    @app.post("/auth/login", summary="Connexion : jeton JWT", response_model=schemas.Jeton, tags=["authentification"],
              responses={401: {"model": schemas.Erreur}, 429: {"model": schemas.Erreur}})
    def connexion(donnees: schemas.Connexion, request: Request):
        """Identifiant et mot de passe d'un compte de démonstration → jeton JWT à durée limitée."""
        from rag.acces import PROFILS
        try:
            compte = auth.connecter(donnees.identifiant, donnees.mot_de_passe)
        except TropDEssais:
            raise HTTPException(429, "Trop d'essais : réessayez dans quelques minutes.") from None
        except AuthentificationRefusee:
            raise HTTPException(401, "Identifiant ou mot de passe incorrect.") from None
        request.state.identifiant = compte.identifiant
        jeton, duree = auth.emettre(compte)
        return schemas.Jeton(access_token=jeton, expire_dans=duree, identifiant=compte.identifiant,
                             profil=compte.profil, libelle_profil=PROFILS[compte.profil]["libelle"])

    @app.post("/auth/logout", summary="Déconnexion : jeton révoqué", status_code=204, tags=["authentification"], responses=ERREURS)
    def deconnexion(u: ConnecteWeb):
        """Révoque le jeton jusqu'à son expiration."""
        auth.revoquer(u)
        return Response(status_code=204)

    @app.get("/auth/moi", summary="Compte connecté", response_model=schemas.Compte, tags=["authentification"],
             responses=ERREURS)
    def moi(u: Connecte):
        """Identifiant et profil du jeton, ou du compte relié au compte Telegram (bot)."""
        from rag.acces import PROFILS
        return schemas.Compte(identifiant=u.identifiant, profil=u.profil, libelle_profil=PROFILS[u.profil]["libelle"])

    # ---------- Liaison Telegram ----------
    @app.post("/telegram/code", summary="Code de liaison Telegram (usage unique)", response_model=schemas.CodeTelegram,
              tags=["telegram"], responses=ERREURS)
    def code_telegram(u: ConnecteWeb):
        """Code à usage unique et de courte durée, à envoyer au bot avec /link. Le précédent est annulé.
        Aucun mot de passe ne passe par Telegram."""
        if liaisons is None or not reglages.secret_bot:
            raise HTTPException(503, "Bot Telegram non configuré : MAINTIDOC_BOT_SECRET manque.")
        code = base_liaisons(lambda: liaisons.nouveau_code(u.identifiant, reglages.duree_code_telegram_s))
        return schemas.CodeTelegram(code=code, expire_dans=reglages.duree_code_telegram_s)

    @app.get("/telegram/liaison", summary="Compte Telegram relié ?", response_model=schemas.LiaisonTelegram,
             tags=["telegram"], responses=ERREURS)
    def etat_liaison(u: ConnecteWeb):
        depuis = base_liaisons(lambda: liaisons.liaison(u.identifiant)) if liaisons else None
        return schemas.LiaisonTelegram(relie=depuis is not None, depuis=depuis)

    @app.delete("/telegram/liaison", summary="Délier le compte Telegram", status_code=204, tags=["telegram"],
                responses=ERREURS)
    def delier_web(u: ConnecteWeb):
        """Le compte Telegram relié ne reçoit plus rien, dès la requête suivante du bot."""
        if liaisons is not None:
            base_liaisons(lambda: liaisons.delier_compte(u.identifiant))
        return Response(status_code=204)

    @app.post("/bot/lier", summary="Relier un compte Telegram (bot)", response_model=schemas.Compte, tags=["telegram"],
              responses={400: {"model": schemas.Erreur}, 401: {"model": schemas.Erreur}, 429: {"model": schemas.Erreur}})
    def lier(donnees: schemas.CodeLiaison, request: Request):
        """Réservé au bot (secret du bot). Code faux, expiré ou déjà utilisé : la même réponse 400 ; trop de codes
        faux pour ce compte Telegram : 429."""
        from rag.acces import PROFILS
        telegram_id = bot_reconnu(request)
        limite = time.time() - reglages.fenetre_liaison_s
        with verrou_echecs:
            recents = [t for t in echecs_liaison.get(telegram_id, []) if t > limite]
            echecs_liaison[telegram_id] = recents
            if len(recents) >= reglages.essais_liaison:
                raise HTTPException(429, "Trop de codes faux : réessayez dans quelques minutes.")
        identifiant = base_liaisons(lambda: liaisons.lier(donnees.code, telegram_id))
        compte = reglages.comptes.get(identifiant) if identifiant else None
        if compte is None:
            with verrou_echecs:
                echecs_liaison.setdefault(telegram_id, []).append(time.time())
            raise HTTPException(400, CODE_REFUSE)
        with verrou_echecs:
            echecs_liaison.pop(telegram_id, None)
        request.state.identifiant = compte.identifiant
        return schemas.Compte(identifiant=compte.identifiant, profil=compte.profil,
                              libelle_profil=PROFILS[compte.profil]["libelle"])

    @app.post("/bot/delier", summary="Délier ce compte Telegram (bot, /logout)", status_code=204, tags=["telegram"],
              responses={401: {"model": schemas.Erreur}})
    def delier_bot(request: Request):
        telegram_id = bot_reconnu(request)
        base_liaisons(lambda: liaisons.delier_telegram(telegram_id))
        return Response(status_code=204)

    @app.get("/health", summary="État de l'API et de la base", response_model=schemas.Sante, tags=["état"])
    def sante():
        base = assistant.base_disponible()
        return schemas.Sante(statut="ok" if base else "dégradé", base=base, modeles=assistant.modeles())

    # ---------- Documents et figures ----------
    def source_du_document(document_id, profil):
        """Nom du PDF d'un document visible par le profil (requête filtrée), sinon 404 comme un inexistant."""
        from rag.documents import fiche
        from rag.indexation import manuels_indexes
        for source in manuels_indexes(profil):
            if fiche(source)["document_id"] == document_id:
                return source
        raise HTTPException(404, INTROUVABLE)

    def figure_publique(f):
        from rag.documents import fiche, libelle
        from rag.recherche import citation
        legende = f.get("legende") or ""
        return schemas.Figure(
            element_id=f["element_id"], url=f"/figures/{f['element_id']}", document_id=fiche(f.get("source"))["document_id"],
            libelle=libelle(f.get("source")), page=_entier(f.get("page")), legende=legende,
            titre=f.get("titre_court") or legende[:80], citation=citation(f), description=f.get("description"),
            score=f.get("score"))

    @app.get("/documents", summary="Documents visibles par le profil", response_model=list[schemas.Document], tags=["documents"], responses=ERREURS)
    def liste_documents(u: Connecte):
        """Documents indexés visibles par le profil du jeton."""
        from rag.documents import fiche, libelle
        from rag.indexation import manuels_indexes
        sortie = []
        for source, compte in manuels_indexes(u.profil).items():
            d = fiche(source)
            titre, pages = _infos_pdf(reglages.dossier_pdf / source)
            sortie.append(schemas.Document(
                document_id=d["document_id"], fichier=Path(source).name, libelle=libelle(source), titre=titre or libelle(source),
                version=None if d.get("version") is None else str(d["version"]), famille=d.get("famille"),
                pages=pages, passages=compte.get("texte", 0), tableaux=compte.get("tableau", 0),
                figures=compte.get("image", 0)))
        return sortie

    @app.get("/documents/{document_id}/pdf", summary="PDF d'un document", response_class=FileResponse, tags=["documents"], responses=ERREURS)
    def pdf(document_id: str, u: Connecte):
        """Le PDF du document, si le profil peut le voir."""
        from rag.acces import DocumentIntrouvable, chemin_pdf
        source = source_du_document(document_id, u.profil)
        try:
            chemin = chemin_pdf(u.profil, source)
        except DocumentIntrouvable:
            raise HTTPException(404, INTROUVABLE) from None
        return FileResponse(chemin, media_type="application/pdf", filename=f"{document_id}.pdf")

    @app.get("/figures/{element_id}", summary="Image d'une figure", response_class=FileResponse, tags=["documents"], responses=ERREURS)
    def figure(element_id: str, u: Connecte):
        """Image d'une figure désignée par son element_id, si une ligne visible par le profil la référence."""
        from rag import config
        from rag.acces import DocumentIntrouvable, chemin_image, clause
        from rag.indexation import _moteur
        condition, parametres = clause(u.profil)
        with _moteur().connect() as connexion:
            chemin = connexion.execute(text(
                f"SELECT metadata_->>'chemin_image' FROM data_{config.TABLE_CHUNKS} "
                f"WHERE metadata_->>'element_id' = :e AND {condition} "
                f"UNION ALL SELECT metadata_->>'chemin_image' FROM data_{config.TABLE_CLIP} "
                f"WHERE metadata_->>'element_id' = :e AND {condition} LIMIT 1"),
                {"e": element_id, **parametres}).scalar()
        try:
            chemin = chemin_image(u.profil, chemin) if chemin else None
        except DocumentIntrouvable:
            chemin = None
        if not chemin or not Path(chemin).resolve().is_relative_to(reglages.dossier_images.resolve()):
            raise HTTPException(404, INTROUVABLE)
        return FileResponse(chemin, media_type="image/png" if chemin.suffix.lower() == ".png" else "image/jpeg")

    # ---------- Questions et conversations ----------
    def source_publique(s):
        from rag.documents import fiche, libelle
        from rag.recherche import citation
        return schemas.Source(document_id=fiche(s.get("source"))["document_id"], libelle=libelle(s.get("source")),
                              page=_entier(s.get("page")), type=s.get("type"), citation=citation(s),
                              element_id=s.get("element_id"), texte=sans_chemin(s.get("texte", "")))

    CORPS_QUESTION = {"requestBody": {"required": True, "content": {
        "application/json": {"schema": schemas.Question.model_json_schema()},
        "multipart/form-data": {"schema": {"type": "object", "required": ["question"], "properties": {
            "question": {"type": "string"}, "conversation_id": {"type": "string", "format": "uuid"},
            "document_id": {"type": "string"}, "mode": {"type": "string", "enum": ["agent", "rag"]},
            "photo": {"type": "string", "format": "binary", "description": "Photo PNG ou JPEG (facultative)"}}}}}}}

    async def lire_question(request):
        """(Question validée, octets de la photo ou None) : JSON, ou multipart avec une photo facultative."""
        type_contenu = request.headers.get("content-type", "")
        octets = None
        try:
            if type_contenu.startswith(("multipart/form-data", "application/x-www-form-urlencoded")):
                formulaire = await request.form()
                champs = {c: v for c, v in formulaire.items() if c != "photo" and isinstance(v, str) and v != ""}
                photo = formulaire.get("photo")
                if photo is not None and not isinstance(photo, str):
                    octets = _lire(photo, reglages.photo_max_octets)
                donnees = schemas.Question.model_validate(champs)
            elif type_contenu.startswith("application/json"):
                donnees = schemas.Question.model_validate(await request.json())
            else:
                raise HTTPException(415, "Envoyez la question en JSON, ou en multipart/form-data avec une photo.")
        except ValidationError as erreur:
            raise RequestValidationError([{**e, "loc": ("body", *e.get("loc", ()))} for e in erreur.errors()]) from None
        except ValueError:
            raise HTTPException(422, "Requête invalide : corps illisible.") from None
        return donnees, octets

    @app.post("/questions", summary="Poser une question (photo facultative)", response_model=schemas.Reponse, tags=["questions"],
              openapi_extra=CORPS_QUESTION,
              responses={**ERREURS, 413: {"model": schemas.Erreur}, 415: {"model": schemas.Erreur},
                         503: {"model": schemas.Erreur, "description": "Une génération est en cours"},
                         504: {"model": schemas.Erreur, "description": "Délai maximal dépassé"}})
    async def poser_question(request: Request, u: Connecte):
        """Question posée à l'agent (ou au RAG classique) avec le profil du jeton, en JSON ; ou en multipart avec
        une photo jointe (PNG ou JPEG), analysée par rag/photo.py. Sans conversation_id, une nouvelle conversation
        est créée ; celle d'un autre utilisateur reçoit 404. La réponse à une clarification reprend la même
        conversation sans renvoyer la photo. La photo n'est pas gardée."""
        donnees, octets = await lire_question(request)
        question = donnees.question.strip()
        if len(question) > reglages.question_max:
            raise HTTPException(422, f"Question trop longue : {reglages.question_max} caractères au plus.")
        if not question:
            raise HTTPException(422, "La question est vide.")
        format_ = _verifier_photo(octets) if octets is not None else None
        if donnees.conversation_id is None:
            conversation = conversations.creer(u.identifiant)
        elif conversations.appartient(donnees.conversation_id, u.identifiant):
            conversation = donnees.conversation_id
        else:
            raise HTTPException(404, INTROUVABLE)
        source = source_du_document(donnees.document_id, u.profil) if donnees.document_id else None
        fil = f"{u.identifiant}:{conversation}"
        chemin = None
        if octets is not None:
            reglages.dossier_temp.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(suffix=".png" if format_ == "PNG" else ".jpg",
                                             dir=reglages.dossier_temp, delete=False) as fichier:
                fichier.write(octets)
            chemin = Path(fichier.name)
        try:
            r = await run_in_threadpool(
                _generer, lambda: assistant.demander(question, fil, source, u.profil, donnees.mode, photo=chemin,
                                                    auteur=u.identifiant, jeton=request.state.jeton))
        finally:
            if chemin is not None:
                chemin.unlink(missing_ok=True)              # la photo n'est pas gardée
        return await run_in_threadpool(reponse_publique, question, conversation, r, donnees.mode)

    def reponse_publique(question, conversation, r, mode):
        from rag.affichage import reponse_html
        from rag.graphe import empreinte_brouillon
        from rag.sortie import structurer
        sortie = structurer(r, mode)                         # validée par Pydantic (rag/sortie.py)
        html = reponse_html({"question": question, **r, "sortie": sortie.model_dump()})
        return schemas.Reponse(
            conversation_id=conversation, reponse=sans_chemin(r.get("reponse", "")), type=r.get("type"),
            choix=r.get("choix", ""), citations=r.get("citations", []),
            sources=[source_publique(s) for s in r.get("sources", [])],
            figures=[figure_publique(f) for f in r.get("figures", []) if f.get("element_id")],
            figures_incertaines=bool(r.get("figures_incertaines")), extrait_direct=bool(r.get("extrait_direct")),
            avertissement=r.get("avertissement", ""), duree=r.get("duree", 0.0),
            duree_recherche=r.get("duree_recherche"), duree_redaction=r.get("duree_redaction"),
            affichage_html=sans_chemin(html), sortie=sortie, demande_id=r.get("demande_id"),
            brouillon_empreinte=empreinte_brouillon(r["brouillon"]) if r.get("brouillon") else None)

    @app.get("/brouillons", summary="Brouillons de ticket en attente de validation", tags=["questions"],
             response_model=list[schemas.BrouillonEnAttente], responses=ERREURS)
    def brouillons(u: Connecte):
        """Brouillons de ticket de l'utilisateur connecté en attente de validation (état durable du graphe,
        conservé après un redémarrage de l'API). Ceux des autres utilisateurs ne sont jamais renvoyés."""
        return [schemas.BrouillonEnAttente(**b) for b in assistant.brouillons(u.identifiant)]

    # ---------- Validation humaine d'un brouillon (seul l'auteur) ----------
    def _workflow():
        w = assistant.workflow() if hasattr(assistant, "workflow") else None
        if w is None:
            raise HTTPException(503, "Les brouillons de ticket ne sont pas disponibles.")
        return w

    def brouillon_public(vue, message=""):
        from rag.affichage import bloc_brouillon
        b, ticket = vue["brouillon"], vue.get("ticket") or {}
        cree = vue["statut"] == "cree"
        return schemas.Brouillon(
            demande_id=vue["demande_id"], statut=vue["statut"], equipment_id=b["equipment_id"], titre=b["title"],
            description=b["description"], empreinte=vue["empreinte"],
            ticket_id=ticket.get("ticket_id") if cree else None,
            deja_cree=bool(cree and (vue.get("deja_traite") or ticket.get("deja_cree"))),
            creation_non_confirmee=bool(vue.get("creation_non_confirmee")), message=message,
            brouillon_html=bloc_brouillon(vue))

    def refus(code, message, vue=None):
        """Erreur avec le brouillon actuel : l'interface l'affiche de nouveau."""
        corps = {"detail": message}
        if vue is not None:
            corps["brouillon"] = brouillon_public(vue, message).model_dump()
        return JSONResponse(corps, code)

    def action_brouillon(action):
        from rag.graphe import AccesRetire, BrouillonConflit, BrouillonIntrouvable
        try:
            return action()
        except BrouillonIntrouvable:
            raise HTTPException(404, INTROUVABLE) from None
        except BrouillonConflit as conflit:
            return refus(409, str(conflit), conflit.vue)
        except AccesRetire:
            raise HTTPException(403, "Vous n'avez plus accès à cet équipement : aucun ticket n'a été créé.") from None
        except ValueError as erreur:                    # titre ou description hors limites
            raise HTTPException(422, "Titre (5 à 120 caractères) ou description (10 à 2000 caractères) invalide."
                                ) from erreur

    @app.get("/brouillons/{demande_id}", summary="Contenu exact d'un brouillon", response_model=schemas.Brouillon,
             tags=["brouillons"], responses=ERREURS)
    def lire_brouillon(demande_id: str, u: Connecte):
        """Équipement, titre et description exacts, empreinte et statut ; celui d'un autre utilisateur : 404."""
        vue = _workflow().brouillon(u.identifiant, demande_id)
        if vue is None:
            raise HTTPException(404, INTROUVABLE)
        return brouillon_public(vue)

    @app.post("/brouillons/{demande_id}/modifier", summary="Modifier le titre et la description",
              response_model=schemas.Brouillon, tags=["brouillons"],
              responses={**ERREURS, 409: {"description": "Brouillon changé ou clos : nouvel affichage"}})
    def modifier_brouillon(demande_id: str, donnees: schemas.Modification, u: Connecte):
        """Toute modification annule l'approbation précédente : le nouveau contenu doit être validé de nouveau."""
        w = _workflow()
        return action_brouillon(lambda: brouillon_public(
            w.modifier(u.identifiant, demande_id, donnees.empreinte, donnees.titre, donnees.description),
            "Brouillon modifié : vérifiez-le puis validez de nouveau."))

    @app.post("/brouillons/{demande_id}/refuser", summary="Refuser un brouillon", response_model=schemas.Brouillon,
              tags=["brouillons"], responses=ERREURS)
    def refuser_brouillon(demande_id: str, u: Connecte):
        """Aucun ticket ; le brouillon est clos."""
        w = _workflow()
        return action_brouillon(lambda: brouillon_public(w.refuser(u.identifiant, demande_id),
                                                         "Brouillon refusé : aucun ticket n'a été créé."))

    @app.post("/brouillons/{demande_id}/approuver", summary="Approuver et créer le ticket",
              response_model=schemas.Brouillon, tags=["brouillons"],
              responses={**ERREURS, 409: {"description": "Brouillon changé ou approbation refusée"},
                         503: {"description": "Création non confirmée : réessayer avec la même clé"}})
    def approuver_brouillon(demande_id: str, donnees: schemas.Empreinte, request: Request, u: Connecte):
        """L'API crée le jeton d'approbation pour CE contenu (empreinte affichée), reprend le graphe, et le serveur
        MCP crée le ticket. Le numéro n'est donné qu'après la réponse du serveur. Le jeton d'approbation n'est
        jamais renvoyé, ni enregistré, ni journalisé."""
        from api.approbation import creer_jeton_approbation
        if not reglages.secret_approbation:
            raise HTTPException(503, "Approbation non configurée : MAINTIDOC_APPROVAL_SECRET manque.")
        w = _workflow()

        def fabriquer(cle, b):
            return creer_jeton_approbation(reglages.secret_approbation, u.identifiant, b["equipment_id"], b["title"],
                                           b["description"], duree_s=reglages.duree_approbation_s, jti=cle)

        def approuver():
            vue = w.approuver(u.identifiant, u.profil, demande_id, donnees.empreinte, request.state.jeton, fabriquer)
            ticket = vue.get("ticket") or {}
            if vue["statut"] == "cree":
                deja = vue.get("deja_traite") or ticket.get("deja_cree")
                return brouillon_public(vue, f"Ticket {ticket['ticket_id']} "
                                             + ("déjà créé pour ce brouillon." if deja else "créé."))
            if ticket.get("statut") == "incertain":
                return refus(503, "Le serveur de maintenance n'a pas confirmé la création. Réessayez : la même clé "
                                  "sera vérifiée, aucun doublon ne sera créé.", vue)
            if ticket.get("raison") == "acces":
                return refus(403, "Vous n'avez plus accès à cet équipement : aucun ticket n'a été créé.", vue)
            return refus(409, "Approbation refusée par le serveur de maintenance (expirée ou contenu différent) : "
                              "aucun ticket n'a été créé. Vérifiez le brouillon et validez de nouveau.", vue)
        return action_brouillon(approuver)

    @app.delete("/conversations/{conversation_id}", summary="Supprimer une conversation", status_code=204, tags=["questions"], responses=ERREURS)
    def supprimer_conversation(conversation_id: uuid.UUID, u: Connecte):
        """Supprime une conversation de l'utilisateur et la mémoire de l'agent qui lui correspond."""
        if not conversations.supprimer(conversation_id, u.identifiant):
            raise HTTPException(404, INTROUVABLE)
        assistant.oublier(f"{u.identifiant}:{conversation_id}", u.profil)
        return Response(status_code=204)

    def _generer(travail):
        try:
            return generation.lancer(travail)
        except Occupe:
            raise HTTPException(503, "Une autre génération est en cours : réessayez dans un instant.",
                                headers={"Retry-After": "10"}) from None
        except DelaiDepasse:
            raise HTTPException(504, f"Délai maximal dépassé ({reglages.delai_generation_s:.0f} s) : "
                                     "réessayez ou reformulez la question.") from None

    # ---------- Recherche par image ----------
    @app.post("/recherche-image", summary="Recherche par photo (CLIP)", response_model=list[schemas.Figure], tags=["questions"],
              responses={**ERREURS, 413: {"model": schemas.Erreur}, 415: {"model": schemas.Erreur}})
    def recherche_image(u: Connecte, photo: Annotated[UploadFile, File(description="Photo PNG ou JPEG")],
                        document_id: Annotated[str | None, Form(max_length=120)] = None,
                        k: Annotated[int, Form(ge=1, le=6)] = 3):
        """Figures des manuels visibles par le profil les plus ressemblantes à la photo (CLIP)."""
        octets = _lire(photo, reglages.photo_max_octets)
        format_ = _verifier_photo(octets)
        source = source_du_document(document_id, u.profil) if document_id else None
        reglages.dossier_temp.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(suffix=".png" if format_ == "PNG" else ".jpg",
                                         dir=reglages.dossier_temp, delete=False) as fichier:
            fichier.write(octets)
        chemin = Path(fichier.name)
        try:
            figures = _generer(lambda: assistant.figures_par_photo(chemin, source, u.profil, k))
        finally:
            chemin.unlink(missing_ok=True)                  # la photo n'est pas gardée
        return [figure_publique(f) for f in figures if f.get("element_id")]

    def _verifier_photo(octets):
        from PIL import Image
        try:
            with Image.open(io.BytesIO(octets)) as image:
                format_, taille = image.format, image.size
                image.verify()
        except Exception:
            raise HTTPException(415, "La photo doit être une image PNG ou JPEG valide.") from None
        if format_ not in FORMATS_PHOTO:
            raise HTTPException(415, "La photo doit être une image PNG ou JPEG valide.")
        if taille[0] * taille[1] > reglages.pixels_max:
            raise HTTPException(413, "Image trop grande (nombre de pixels).")
        return format_

    # ---------- Ajout et indexation d'un document (responsable) ----------
    @app.post("/documents", summary="Ajouter et indexer un PDF (responsable)", response_model=schemas.Indexation, status_code=202, tags=["documents"],
              responses={**ERREURS, 403: {"model": schemas.Erreur}, 413: {"model": schemas.Erreur},
                         415: {"model": schemas.Erreur}, 503: {"model": schemas.Erreur}})
    def ajouter_document(u: Annotated[Utilisateur, Depends(responsable)],
                         pdf: Annotated[UploadFile, File(description="Manuel PDF")],
                         decrire: Annotated[bool, Form(description="Décrire les images (plus lent)")] = True):
        """Enregistre le PDF et lance son indexation ; l'avancement se lit sur GET /indexations/{id}."""
        nom = pdf.filename or ""
        if not NOM_PDF.fullmatch(nom):                      # refuse aussi « ../ », « \ » et les chemins
            raise HTTPException(422, "Nom de fichier invalide : lettres, chiffres, « . », « _ », « - », et .pdf.")
        octets = _lire(pdf, reglages.pdf_max_octets)
        _verifier_pdf(octets)
        from rag.documents import fiche
        identifiant = uuid.uuid4()
        suivi = {"indexation_id": identifiant, "statut": "en cours", "document_id": fiche(nom)["document_id"],
                 "etapes": ["Fichier reçu, indexation en attente."], "resultat": None, "proprietaire": u.identifiant}

        def indexer():
            try:
                reglages.dossier_pdf.mkdir(parents=True, exist_ok=True)
                chemin = reglages.dossier_pdf / nom
                chemin.write_bytes(octets)
                compte = assistant.indexer(chemin, decrire, lambda m: suivi["etapes"].append(sans_chemin(m)))
                suivi["resultat"] = {c: v for c, v in compte.items() if isinstance(v, (int, float))}
                suivi["statut"] = "terminée"
            except Exception as erreur:
                journal.error("indexation en erreur : %s", type(erreur).__name__)
                suivi["etapes"].append("L'indexation a échoué.")
                suivi["statut"] = "erreur"
        try:
            generation.lancer(indexer, attendre=False)
        except Occupe:
            raise HTTPException(503, "Une autre génération est en cours : réessayez dans un instant.",
                                headers={"Retry-After": "30"}) from None
        indexations[identifiant] = suivi
        return _suivi(suivi)

    @app.get("/indexations/{indexation_id}", summary="Avancement d'une indexation", response_model=schemas.Indexation, tags=["documents"],
             responses={**ERREURS, 403: {"model": schemas.Erreur}})
    def avancement(indexation_id: uuid.UUID, u: Annotated[Utilisateur, Depends(responsable)]):
        """Avancement d'une indexation lancée par cet utilisateur."""
        suivi = indexations.get(indexation_id)
        if not suivi or suivi["proprietaire"] != u.identifiant:
            raise HTTPException(404, INTROUVABLE)
        return _suivi(suivi)

    def _verifier_pdf(octets):
        import pymupdf
        if not octets.startswith(b"%PDF-"):
            raise HTTPException(415, "Le fichier n'est pas un PDF valide.")
        try:
            with pymupdf.open(stream=octets, filetype="pdf") as doc:
                valide = doc.page_count > 0 and not doc.needs_pass
        except Exception:
            valide = False
        if not valide:
            raise HTTPException(415, "Le fichier n'est pas un PDF valide (ou il est protégé par mot de passe).")

    return app


def _entier(valeur):
    try:
        return int(valeur)
    except (TypeError, ValueError):
        return None


def _suivi(suivi):
    return schemas.Indexation(**{c: v for c, v in suivi.items() if c != "proprietaire"}, )


def _lire(fichier, maximum):
    """Octets d'un fichier envoyé, 413 au-delà de la taille maximale."""
    octets = fichier.file.read(maximum + 1)
    if len(octets) > maximum:
        raise HTTPException(413, f"Fichier trop volumineux : {maximum // (1024 * 1024)} Mo au plus.")
    if not octets:
        raise HTTPException(422, "Le fichier est vide.")
    return octets


def _infos_pdf(chemin, _cache={}):
    """(titre, nombre de pages) lus dans le PDF, mis en cache selon la date du fichier."""
    import pymupdf
    try:
        cle = (str(chemin), chemin.stat().st_mtime)
    except OSError:
        return None, None
    if cle not in _cache:
        try:
            with pymupdf.open(chemin) as doc:
                _cache[cle] = ((doc.metadata or {}).get("title") or None, doc.page_count)
        except Exception:
            _cache[cle] = (None, None)
    return _cache[cle]


def __getattr__(nom):
    """« uvicorn api.main:app » : l'application est créée au premier accès (les réglages sont lus à ce moment,
    et le démarrage échoue sans secret JWT)."""
    if nom == "app":
        globals()["app"] = creer_app()
        return globals()["app"]
    raise AttributeError(nom)
