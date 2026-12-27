"""Bot Telegram de MaintiDoc : commandes, photos, brouillons de ticket avec boutons.

Le bot ne parle qu'à l'API (bot_telegram/client_api.py). Discussions privées seulement ; une demande à la fois par
utilisateur ; limites de taille et de fréquence ; mises à jour déjà traitées ignorées après un redémarrage ; le
jeton du bot est masqué dans tous les journaux. Les photos restent en mémoire le temps de la requête : aucun
fichier n'est écrit par le bot, et l'API supprime sa copie temporaire après l'analyse.
"""
import asyncio
import html
import logging
import re
from datetime import datetime, timezone

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction, ChatType, ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import (Application, ApplicationHandlerStop, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, TypeHandler, filters)

from bot_telegram.client_api import ClientApi, ErreurApi, Injoignable, NonRelie
from bot_telegram.etat import Etat, Frequence
from bot_telegram.formatage import decouper, depuis_html, echapper, texte_brouillon

journal = logging.getLogger("maintidoc.bot")

COMMANDES = [
    ("ask", "Poser une question sur les manuels"),
    ("analyze", "Analyser une photo : envoyez-la avec votre question en légende"),
    ("history", "Historique d'un équipement : /history POMPE-001"),
    ("tickets", "Tickets ouverts : /tickets POMPE-001 ; seul : vos brouillons en attente"),
    ("create_ticket", "Préparer un brouillon : /create_ticket POMPE-001 voyant orange clignotant"),
    ("approve", "Approuver le brouillon affiché"),
    ("cancel", "Annuler la modification en cours, sinon refuser le brouillon affiché"),
    ("link", "Relier ce compte Telegram : /link CODE"),
    ("logout", "Délier ce compte Telegram"),
    ("help", "Aide"),
    ("start", "Présentation"),
]
EQUIPEMENT = re.compile(r"\b(MOTEUR|POMPE)-(\d{3})\b", re.IGNORECASE)
FIGURE_DEMANDEE = re.compile(r"\b(?:figures?|sch[ée]mas?|images?|illustrations?|dessins?|vues?\s+[ée]clat[ée]es?|"
                             r"plans?)\b", re.IGNORECASE)
BOUTON = re.compile(r"(ap|mo|re):([0-9a-f]{32}):([0-9a-f]{24})")
CONFIDENTIEL = ("⚠ Les messages et les photos passent par les serveurs de Telegram : n'envoyez aucun document "
                "confidentiel.")
GROUPE = "MaintiDoc ne répond qu'en discussion privée : écrivez-moi directement."
ANCIEN = "Message reçu pendant une interruption du bot : il n'a pas été traité. Renvoyez-le si besoin."
TROP = "Trop de messages : attendez une minute avant de recommencer."
EN_COURS = "⏳ Une demande est déjà en cours : attendez sa réponse."
SANS_BROUILLON = ("Aucun brouillon affiché. Préparez-en un avec /create_ticket, ou affichez vos brouillons en "
                  "attente avec /tickets.")
STATUTS = {"cree": "Ce brouillon a déjà donné un ticket : aucune nouvelle action.",
           "refuse": "Ce brouillon a été refusé : aucune action.", "clos": "Ce brouillon est clos : aucune action."}
TYPES_IMAGE = {"image/jpeg", "image/png"}


# ---------- Le jeton du bot n'apparaît dans aucun journal ----------
_secrets = set()


def masquer(texte):
    texte = str(texte)
    for s in _secrets:
        texte = texte.replace(s, "[masqué]")
    return re.sub(r"\d{5,12}:[A-Za-z0-9_-]{30,64}", "[masqué]", texte)


def installer_masque(*secrets):
    """Toute ligne de journal (de ce bot, de python-telegram-bot, de httpx…) est filtrée à sa création : le jeton
    et le secret du bot sont remplacés, y compris dans le texte d'une exception."""
    _secrets.update(s for s in secrets if s)
    usine = logging.getLogRecordFactory()
    if getattr(usine, "masque_maintidoc", False):
        return
    formateur = logging.Formatter()

    def creer(*args, **kwargs):
        record = usine(*args, **kwargs)
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        propre = masquer(message)
        if propre != message:
            record.msg, record.args = propre, ()
        if record.exc_info:
            record.exc_text = masquer(formateur.formatException(record.exc_info))
            record.exc_info = None
        return record
    creer.masque_maintidoc = True
    logging.setLogRecordFactory(creer)
    logging.getLogger("httpx").setLevel(logging.WARNING)      # ses lignes INFO contiennent l'URL avec le jeton


# ---------- Le bot ----------
class BotMaintiDoc:
    def __init__(self, reglages, client, etat):
        self.reglages, self.client, self.etat = reglages, client, etat
        self.frequence = Frequence(reglages.messages_par_minute)
        self.verrous = {}

    # ----- filtre commun : groupe, doublon, ancienneté, fréquence -----
    async def filtrer(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if self.etat.deja_traitee(update.update_id):
            journal.info("mise à jour %s déjà traitée : ignorée", update.update_id)
            raise ApplicationHandlerStop
        chat, user = update.effective_chat, update.effective_user
        if update.my_chat_member is not None:
            if chat and chat.type != ChatType.PRIVATE:
                await self._quitter(context, chat.id)
            raise ApplicationHandlerStop
        if chat is None or user is None or update.edited_message is not None or user.is_bot:
            raise ApplicationHandlerStop
        if chat.type != ChatType.PRIVATE:
            journal.info("discussion de groupe refusée")
            if update.callback_query:
                await self._repondre_bouton(update.callback_query, GROUPE)
            elif update.effective_message:
                await self._envoyer_sans_erreur(context, chat.id, GROUPE)
            await self._quitter(context, chat.id)
            raise ApplicationHandlerStop
        message = update.message
        if message is not None and message.date is not None:
            age = (datetime.now(timezone.utc) - message.date).total_seconds()
            if age > self.reglages.age_max_s:
                await self._envoyer_sans_erreur(context, chat.id, ANCIEN)
                raise ApplicationHandlerStop
        if not self.frequence.accepter(user.id):
            if update.callback_query:
                await self._repondre_bouton(update.callback_query, TROP)
            else:
                await self._envoyer_sans_erreur(context, chat.id, TROP)
            raise ApplicationHandlerStop

    async def _quitter(self, context, chat_id):
        try:
            await context.bot.leave_chat(chat_id)
        except TelegramError:
            pass

    @staticmethod
    async def _repondre_bouton(requete, texte):
        try:
            await requete.answer(texte, show_alert=True)
        except TelegramError:
            pass

    async def _envoyer_sans_erreur(self, context, chat_id, texte):
        try:
            await context.bot.send_message(chat_id, echapper(texte), parse_mode=ParseMode.HTML)
        except TelegramError:
            pass

    # ----- envoi -----
    async def envoyer(self, bot, chat_id, texte_html, clavier=None):
        """Texte HTML découpé en messages ; le clavier va sur le dernier. Dernier message envoyé."""
        morceaux = decouper(texte_html) or ["…"]
        dernier = None
        for i, morceau in enumerate(morceaux):
            boutons = clavier if i == len(morceaux) - 1 else None
            try:
                dernier = await bot.send_message(chat_id, morceau, parse_mode=ParseMode.HTML, reply_markup=boutons,
                                                 disable_web_page_preview=True)
            except BadRequest:                       # mise en forme refusée : le même texte, sans balise
                brut = html.unescape(re.sub(r"</?(?:b|i|blockquote)>", "", morceau))
                dernier = await bot.send_message(chat_id, brut, reply_markup=boutons)
        return dernier

    async def _indicateur(self, bot, chat_id):
        """« en train d'écrire… » pendant l'attente de l'API (Telegram l'efface au bout de 5 s)."""
        try:
            while True:
                await bot.send_chat_action(chat_id, ChatAction.TYPING)
                await asyncio.sleep(4)
        except (TelegramError, asyncio.CancelledError):
            pass

    async def executer(self, update, context, travail, attente=None):
        """Une seule demande à la fois par utilisateur ; erreurs de l'API traduites en messages."""
        tid, chat_id = update.effective_user.id, update.effective_chat.id
        verrou = self.verrous.setdefault(tid, asyncio.Lock())
        if verrou.locked():
            if update.callback_query:
                await self._repondre_bouton(update.callback_query, EN_COURS)
            else:
                await self._envoyer_sans_erreur(context, chat_id, EN_COURS)
            return
        async with verrou:
            indicateur = asyncio.create_task(self._indicateur(context.bot, chat_id))
            message_attente = None
            try:
                if attente:
                    message_attente = await context.bot.send_message(chat_id, attente)
                await travail(message_attente)
            except NonRelie as e:
                await self.envoyer(context.bot, chat_id, echapper(e.message))
            except Injoignable as e:
                await self.envoyer(context.bot, chat_id, "⚠ " + echapper(e.message))
            except ErreurApi as e:
                if e.brouillon:
                    await self.afficher_brouillon(context.bot, chat_id, tid, e.brouillon, e.message)
                else:
                    await self.envoyer(context.bot, chat_id, "⚠ " + echapper(e.message))
            finally:
                indicateur.cancel()
                if message_attente is not None:
                    try:
                        await message_attente.delete()
                    except TelegramError:
                        pass

    # ----- brouillons -----
    async def _sans_boutons(self, bot, chat_id, message_id):
        if not message_id:
            return
        try:
            await bot.edit_message_reply_markup(chat_id, message_id, reply_markup=None)
        except TelegramError:
            pass

    async def afficher_brouillon(self, bot, chat_id, tid, b, message=""):
        """Contenu exact du brouillon ; boutons Approuver / Modifier / Refuser s'il est en attente. Les boutons du
        brouillon affiché avant sont retirés : seul le dernier affichage peut agir."""
        precedent = self.etat.utilisateur(tid).get("brouillon") or {}
        await self._sans_boutons(bot, precedent.get("chat_id"), precedent.get("message_id"))
        clavier = None
        if b.get("statut") == "en_attente":
            suffixe = f"{b['demande_id']}:{b['empreinte'][:24]}"
            clavier = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Approuver", callback_data=f"ap:{suffixe}"),
                                             InlineKeyboardButton("✏️ Modifier", callback_data=f"mo:{suffixe}"),
                                             InlineKeyboardButton("🚫 Refuser", callback_data=f"re:{suffixe}")]])
        envoye = await self.envoyer(bot, chat_id, texte_brouillon(b, message), clavier)
        if clavier is not None:
            self.etat.modifier(tid, brouillon={"demande_id": b["demande_id"], "empreinte": b["empreinte"],
                                               "chat_id": chat_id, "message_id": envoye.message_id})
        elif precedent.get("demande_id") == b.get("demande_id"):
            self.etat.modifier(tid, brouillon=None, modification=None)

    async def bouton(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        requete, tid, chat_id = update.callback_query, update.effective_user.id, update.effective_chat.id
        m = BOUTON.fullmatch(requete.data or "")
        if m is None:
            await self._repondre_bouton(requete, "Bouton inconnu : aucune action.")
            return
        action, demande_id, prefixe = m.groups()

        async def travail(_):
            try:
                await requete.answer()
            except TelegramError:
                pass
            try:
                b = await self.client.brouillon(tid, demande_id)
            except ErreurApi as e:
                if e.code == 404:
                    await self.envoyer(context.bot, chat_id, "Ce brouillon n'existe pas ou n'est pas le vôtre : "
                                                             "aucune action.")
                    return
                raise
            if b["statut"] != "en_attente":
                await self._sans_boutons(context.bot, chat_id, requete.message and requete.message.message_id)
                await self.afficher_brouillon(context.bot, chat_id, tid, b, STATUTS[b["statut"]])
                return
            if not b["empreinte"].startswith(prefixe):           # ancien message : le contenu a changé depuis
                await self._sans_boutons(context.bot, chat_id, requete.message and requete.message.message_id)
                await self.afficher_brouillon(context.bot, chat_id, tid, b, "Ce message montrait une ancienne "
                                              "version du brouillon : voici le contenu actuel. Vérifiez-le puis "
                                              "validez de nouveau.")
                return
            if action == "ap":
                await self._approuver(context.bot, chat_id, tid, b["demande_id"], b["empreinte"])
            elif action == "re":
                await self._refuser(context.bot, chat_id, tid, b["demande_id"])
            else:
                self.etat.modifier(tid, modification={"demande_id": b["demande_id"], "empreinte": b["empreinte"]})
                await self.envoyer(context.bot, chat_id, (
                    "✏️ Envoyez le nouveau contenu en un seul message :\n• 1re ligne : le titre (5 à 120 caractères)"
                    "\n• lignes suivantes : la description (10 à 2000 caractères)\n\nContenu actuel à copier :\n"
                    f"<blockquote>{echapper(b['titre'])}\n{echapper(b['description'])}</blockquote>\n"
                    "/cancel pour annuler la modification. Toute modification devra être approuvée de nouveau."))
        await self.executer(update, context, travail)

    async def _approuver(self, bot, chat_id, tid, demande_id, empreinte):
        """Approbation du contenu d'empreinte donnée ; le numéro affiché est celui renvoyé par le serveur."""
        b = await self.client.approuver(tid, demande_id, empreinte)
        self.etat.modifier(tid, modification=None)
        await self.afficher_brouillon(bot, chat_id, tid, b, b.get("message", ""))

    async def _refuser(self, bot, chat_id, tid, demande_id):
        b = await self.client.refuser(tid, demande_id)
        self.etat.modifier(tid, modification=None)
        await self.afficher_brouillon(bot, chat_id, tid, b, b.get("message", ""))

    # ----- questions -----
    async def poser(self, update, context, question, photo=None):
        tid, chat_id = update.effective_user.id, update.effective_chat.id
        question = " ".join((question or "").split()) if photo is None else (question or "").strip()
        if not question:
            await self.envoyer(context.bot, chat_id, "Écrivez votre question après la commande, par exemple :\n"
                                                     "/ask Quelle est la pression maximale de la PMP301 ?")
            return
        if len(question) > self.reglages.texte_max:
            await self.envoyer(context.bot, chat_id, f"Question trop longue : {self.reglages.texte_max} caractères "
                                                     "au plus.")
            return

        async def travail(_):
            conversation = self.etat.utilisateur(tid).get("conversation")
            try:
                r = await self.client.question(tid, question, conversation, photo)
            except ErreurApi as e:
                if e.code != 404 or not conversation:
                    raise
                r = await self.client.question(tid, question, None, photo)   # conversation oubliée par l'API
            self.etat.modifier(tid, conversation=r["conversation_id"])
            await self.envoyer(context.bot, chat_id, depuis_html(r.get("affichage_html", "")) or echapper(r["reponse"]))
            await self._figure(context.bot, chat_id, tid, question, r)
            action = (r.get("sortie") or {}).get("proposed_action")
            if action and r.get("demande_id") and r.get("brouillon_empreinte"):
                await self.afficher_brouillon(context.bot, chat_id, tid, {
                    "demande_id": r["demande_id"], "statut": "en_attente", "equipment_id": action["equipment_id"],
                    "titre": action["title"], "description": action["description"],
                    "empreinte": r["brouillon_empreinte"]})
        attente = "⏳ J'analyse la photo…" if photo else "⏳ Je cherche dans les manuels…"
        await self.executer(update, context, travail, attente)

    async def _figure(self, bot, chat_id, tid, question, r):
        """La figure principale, si la question en demande une (l'image vient de l'API, droits vérifiés)."""
        figures = r.get("figures") or []
        if not figures or not FIGURE_DEMANDEE.search(question):
            return
        f = figures[0]
        try:
            octets = await self.client.figure(tid, f["url"])
        except ErreurApi:
            return
        legende = f"{f.get('titre', '')} {f.get('citation', '')}".strip()[:1000]
        await bot.send_photo(chat_id, octets, caption=legende)
        if len(figures) > 1:
            await self.envoyer(bot, chat_id, f"<i>{len(figures) - 1} autre(s) figure(s) proche(s) : voir MaintiDoc "
                                             "dans le navigateur.</i>")

    # ----- commandes -----
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        tid, chat_id = update.effective_user.id, update.effective_chat.id
        self.etat.modifier(tid, conversation=None)

        async def travail(_):
            try:
                compte = await self.client.moi(tid)
                etat = (f"Compte relié : <b>{echapper(compte['identifiant'])}</b> "
                        f"({echapper(compte['libelle_profil'])}).")
            except NonRelie as e:
                etat = echapper(e.message)
            await self.envoyer(context.bot, chat_id, "👋 <b>MaintiDoc</b> : questions sur les manuels de maintenance, "
                                                     "analyse de photo, historique et tickets.\n\n" + etat + "\n\n"
                                                     + echapper(CONFIDENTIEL) + "\n\n/help : toutes les commandes.")
        await self.executer(update, context, travail)

    async def aide(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        lignes = [f"/{c} – {echapper(d)}" for c, d in COMMANDES]
        await self.envoyer(context.bot, update.effective_chat.id, "<b>Commandes</b>\n" + "\n".join(lignes)
                           + "\n\nUn message simple vaut /ask ; une photo avec légende vaut /analyze.\n\n"
                           + echapper(CONFIDENTIEL))

    async def lier(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        tid, chat_id = update.effective_user.id, update.effective_chat.id
        code = "".join(context.args or []).strip().upper()
        try:
            await update.message.delete()                   # le code ne reste pas dans la discussion
        except TelegramError:
            pass
        if not re.fullmatch(r"[A-Z0-9]{6,12}", code):
            await self.envoyer(context.bot, chat_id, "Envoyez le code affiché dans MaintiDoc (Paramètres → "
                                                     "« Relier Telegram ») : /link CODE")
            return

        async def travail(_):
            compte = await self.client.lier(tid, code)
            self.etat.oublier(tid)
            await self.envoyer(context.bot, chat_id, f"✅ Compte relié : <b>{echapper(compte['identifiant'])}</b> "
                                                     f"({echapper(compte['libelle_profil'])}).\n"
                                                     "Vos droits sont ceux de ce compte, vérifiés à chaque demande.\n\n"
                                                     + echapper(CONFIDENTIEL))
        await self.executer(update, context, travail)

    async def delier(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        tid, chat_id = update.effective_user.id, update.effective_chat.id

        async def travail(_):
            await self.client.delier(tid)
            self.etat.oublier(tid)
            await self.envoyer(context.bot, chat_id, "Compte délié : ce compte Telegram ne reçoit plus aucune donnée "
                                                     "MaintiDoc. Pour le relier de nouveau : /link CODE")
        await self.executer(update, context, travail)

    async def ask(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.poser(update, context, " ".join(context.args or []))

    async def history(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        equipement = self._equipement(context)
        if equipement is None:
            await self.envoyer(context.bot, update.effective_chat.id, "Précisez l'équipement : /history POMPE-001")
            return
        await self.poser(update, context, f"Consulte l'historique de {equipement}.")

    async def tickets(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        tid, chat_id = update.effective_user.id, update.effective_chat.id
        equipement = self._equipement(context)
        if equipement is not None:
            await self.poser(update, context, f"Consulte les tickets ouverts de {equipement}.")
            return
        if context.args:
            await self.envoyer(context.bot, chat_id, "Précisez l'équipement : /tickets POMPE-001")
            return

        async def travail(_):
            attente = await self.client.brouillons(tid)
            if not attente:
                await self.envoyer(context.bot, chat_id, "Aucun brouillon de ticket en attente. Tickets ouverts d'un "
                                                         "équipement : /tickets POMPE-001")
                return
            dernier = attente[-1]
            if len(attente) > 1:
                await self.envoyer(context.bot, chat_id, f"{len(attente)} brouillons en attente ; voici le plus "
                                                         "récent (les autres restent visibles dans MaintiDoc).")
            b = await self.client.brouillon(tid, dernier["demande_id"])
            await self.afficher_brouillon(context.bot, chat_id, tid, b)
        await self.executer(update, context, travail)

    async def create_ticket(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        texte = " ".join(context.args or []).strip().rstrip(".")
        if not texte:
            await self.envoyer(context.bot, update.effective_chat.id, "Décrivez le problème et l'équipement, par "
                               "exemple :\n/create_ticket POMPE-001 voyant orange clignotant")
            return
        await self.poser(update, context, f"{texte}. Prépare un ticket.")

    async def approve(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        tid, chat_id = update.effective_user.id, update.effective_chat.id
        affiche = self.etat.utilisateur(tid).get("brouillon")
        if not affiche:
            await self.envoyer(context.bot, chat_id, SANS_BROUILLON)
            return

        async def travail(_):
            await self._approuver(context.bot, chat_id, tid, affiche["demande_id"], affiche["empreinte"])
        await self.executer(update, context, travail)

    async def cancel(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        tid, chat_id = update.effective_user.id, update.effective_chat.id
        u = self.etat.utilisateur(tid)
        if u.get("modification"):
            self.etat.modifier(tid, modification=None)
            await self.envoyer(context.bot, chat_id, "Modification annulée : le brouillon affiché reste en attente.")
            return
        affiche = u.get("brouillon")
        if not affiche:
            await self.envoyer(context.bot, chat_id, "Rien à annuler.")
            return

        async def travail(_):
            await self._refuser(context.bot, chat_id, tid, affiche["demande_id"])
        await self.executer(update, context, travail)

    async def analyze(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.envoyer(context.bot, update.effective_chat.id, "Envoyez une photo avec votre question en légende, "
                           "par exemple « Que signifie ce voyant sur POMPE-001 ? ».\n" + echapper(CONFIDENTIEL))

    async def texte(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        tid = update.effective_user.id
        modification = self.etat.utilisateur(tid).get("modification")
        if modification:
            await self._modifier(update, context, modification)
            return
        await self.poser(update, context, update.message.text)

    async def _modifier(self, update, context, modification):
        tid, chat_id = update.effective_user.id, update.effective_chat.id
        texte = (update.message.text or "").replace("\r\n", "\n").strip()
        titre, _, description = texte.partition("\n")
        titre, description = titre.strip(), description.strip()
        if not (5 <= len(titre) <= 120 and 10 <= len(description) <= 2000):
            await self.envoyer(context.bot, chat_id, "Titre (1re ligne, 5 à 120 caractères) ou description (lignes "
                                                     "suivantes, 10 à 2000 caractères) invalide : renvoyez le contenu,"
                                                     " ou /cancel.")
            return

        async def travail(_):
            try:
                b = await self.client.modifier(tid, modification["demande_id"], modification["empreinte"], titre,
                                               description)
            except ErreurApi as e:
                if e.code == 422:
                    await self.envoyer(context.bot, chat_id, "⚠ " + echapper(e.message) + "\nRenvoyez le contenu, ou "
                                                             "/cancel.")
                    return
                self.etat.modifier(tid, modification=None)
                raise
            self.etat.modifier(tid, modification=None)
            await self.afficher_brouillon(context.bot, chat_id, tid, b, b.get("message", ""))
        await self.executer(update, context, travail)

    async def photo(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        message, chat_id = update.message, update.effective_chat.id
        legende = re.sub(r"^/analyze(?:@\w+)?\s*", "", (message.caption or "").strip())
        if not legende:
            await self.envoyer(context.bot, chat_id, "Ajoutez votre question en légende de la photo, par exemple "
                                                     "« Que signifie ce voyant sur POMPE-001 ? ».")
            return
        if message.photo:
            fichier, type_ = message.photo[-1], "image/jpeg"
        elif message.document and message.document.mime_type in TYPES_IMAGE:
            fichier, type_ = message.document, message.document.mime_type
        else:
            await self.non_pris_en_charge(update, context)
            return
        if (fichier.file_size or 0) > self.reglages.photo_max_octets:
            await self.envoyer(context.bot, chat_id, f"Photo trop volumineuse : "
                                                     f"{self.reglages.photo_max_octets // (1024 * 1024)} Mo au plus.")
            return
        octets = bytes(await (await context.bot.get_file(fichier.file_id)).download_as_bytearray())
        if len(octets) > self.reglages.photo_max_octets:
            await self.envoyer(context.bot, chat_id, "Photo trop volumineuse.")
            return
        try:
            await self.poser(update, context, legende, photo=(octets, type_))
        finally:
            del octets                                  # en mémoire seulement : rien sur le disque

    async def non_pris_en_charge(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.envoyer(context.bot, update.effective_chat.id, "Je traite le texte et les photos (JPEG ou PNG) "
                           "seulement.\n" + echapper(CONFIDENTIEL))

    async def inconnue(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await self.envoyer(context.bot, update.effective_chat.id, "Commande inconnue : /help pour la liste.")

    @staticmethod
    def _equipement(context):
        m = EQUIPEMENT.search(" ".join(context.args or []))
        return f"{m.group(1).upper()}-{m.group(2)}" if m else None

    async def erreur(self, update, context: ContextTypes.DEFAULT_TYPE):
        """Erreur imprévue : son type seulement dans le journal (jamais le jeton), un message générique."""
        journal.error("erreur dans le bot : %s", type(context.error).__name__)
        chat = getattr(update, "effective_chat", None)
        if chat is not None and chat.type == ChatType.PRIVATE:
            await self._envoyer_sans_erreur(context, chat.id, "Une erreur est survenue : réessayez.")


async def _commandes(application):
    await application.bot.set_my_commands([BotCommand(c, d[:256]) for c, d in COMMANDES])


async def _fermer(application):
    await application.bot_data["maintidoc"].client.fermer()


def construire(reglages, client=None, requete=None, requete_maj=None):
    """Application python-telegram-bot prête pour le long polling. requete / requete_maj : faux Telegram (tests)."""
    installer_masque(reglages.jeton, reglages.secret_bot)
    b = Application.builder().token(reglages.jeton).concurrent_updates(16).post_init(_commandes) \
        .post_shutdown(_fermer)
    if requete is not None:
        b = b.request(requete).get_updates_request(requete_maj or requete)
    application = b.build()
    bot = BotMaintiDoc(reglages, client or ClientApi(reglages.url_api, reglages.secret_bot, reglages.delai_api_s),
                       Etat(reglages.fichier_etat))
    application.bot_data["maintidoc"] = bot
    application.add_handler(TypeHandler(Update, bot.filtrer), group=-1)
    prive = filters.ChatType.PRIVATE
    for nom, fonction in (("start", bot.start), ("help", bot.aide), ("link", bot.lier), ("logout", bot.delier),
                          ("ask", bot.ask), ("history", bot.history), ("tickets", bot.tickets),
                          ("create_ticket", bot.create_ticket), ("approve", bot.approve), ("cancel", bot.cancel),
                          ("analyze", bot.analyze)):
        application.add_handler(CommandHandler(nom, fonction, filters=prive & ~filters.PHOTO))
    application.add_handler(MessageHandler(prive & (filters.PHOTO | filters.Document.IMAGE), bot.photo))
    application.add_handler(MessageHandler(prive & filters.TEXT & ~filters.COMMAND, bot.texte))
    application.add_handler(MessageHandler(prive & filters.COMMAND, bot.inconnue))
    application.add_handler(CallbackQueryHandler(bot.bouton))
    application.add_handler(MessageHandler(prive & ~filters.COMMAND & ~filters.TEXT, bot.non_pris_en_charge))
    application.add_error_handler(bot.erreur)
    return application


def lancer(reglages):
    application = construire(reglages)
    journal.info("bot MaintiDoc démarré (long polling), API : %s", reglages.url_api)
    application.run_polling(allowed_updates=["message", "callback_query", "my_chat_member"],
                            drop_pending_updates=False)
