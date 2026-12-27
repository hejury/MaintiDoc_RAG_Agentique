"""Bot Telegram (L4.1, L4.2) : faux Telegram, vraie API, vrai serveur MCP, vrai état durable du graphe.

Le faux Telegram remplace seulement la couche HTTP de python-telegram-bot (BaseRequest) : les commandes passent par
les vrais gestionnaires du bot, qui appellent la vraie API (uvicorn, port libre) avec le secret du bot ; l'API
applique les droits du compte relié et le serveur MCP crée les tickets. Chaque test compte les tickets en base.
Faux modèle de rédaction (FauxAgent) : aucun appel au vrai modèle.
"""
import asyncio
import itertools
import json
import re
import secrets
import socket
import threading
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import text
from telegram import Update
from telegram.request import BaseRequest

from conftest import MOTS_DE_PASSE, RACINE, env_test
from test_graphe import FauxAgent, auth, checkpointer, serveur, tickets, workflow  # noqa: F401
from test_validation import AssistantGraphe, sans_ticket_restant  # noqa: F401

SECRET_BOT = secrets.token_urlsafe(40)
JETON_BOT = f"{secrets.randbelow(10**9) + 10**9}:{secrets.token_urlsafe(26)[:35]}"
POMPES, MOTEURS, INCONNU = 111, 222, 333
NUMEROS = itertools.count(1_000_000)
PHOTO_FLOUE = RACINE / "tests" / "photos" / "simulee_07_mtr207_tres_flou.jpg"


# ---------- Faux Telegram ----------
class FauxTelegram(BaseRequest):
    """Répond aux méthodes de l'API Bot de Telegram utilisées par le bot et garde tout ce qui est envoyé."""

    def __init__(self):
        self.envoyes, self.photos, self.supprimes, self.sans_boutons, self.alertes, self.quittes = [], [], [], [], [], []
        self.fichiers, self._id = {}, 1000

    @property
    def read_timeout(self):
        return 5.0

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    def _message(self, chat_id, **autres):
        self._id += 1
        return {"message_id": self._id, "date": int(time.time()), "chat": {"id": int(chat_id), "type": "private"},
                **autres}

    async def do_request(self, url, method, request_data=None, read_timeout=None, write_timeout=None,
                         connect_timeout=None, pool_timeout=None):
        if "/file/bot" in url:
            return 200, self.fichiers[url.rsplit("/", 1)[-1]]
        methode = url.rsplit("/", 1)[-1]
        p = request_data.parameters if request_data else {}
        if methode == "getMe":
            r = {"id": 42, "is_bot": True, "first_name": "MaintiDoc", "username": "maintidoc_test_bot"}
        elif methode == "sendMessage":
            r = self._message(p["chat_id"], text=p["text"])
            self.envoyes.append({"chat_id": int(p["chat_id"]), "text": p["text"], "boutons": p.get("reply_markup"),
                                 "message_id": r["message_id"]})
        elif methode == "sendPhoto":
            r = self._message(p["chat_id"], photo=[{"file_id": "f", "file_unique_id": "u", "width": 1, "height": 1}])
            self.photos.append({"chat_id": int(p["chat_id"]), "caption": p.get("caption")})
        elif methode == "deleteMessage":
            self.supprimes.append(int(p["message_id"]))
            r = True
        elif methode == "editMessageReplyMarkup":
            self.sans_boutons.append(int(p["message_id"]))
            r = True
        elif methode == "answerCallbackQuery":
            if p.get("text"):
                self.alertes.append(p["text"])
            r = True
        elif methode == "leaveChat":
            self.quittes.append(int(p["chat_id"]))
            r = True
        elif methode == "getFile":
            nom = f"{p['file_id']}.jpg"
            r = {"file_id": p["file_id"], "file_unique_id": "u" + p["file_id"], "file_size": len(self.fichiers[nom]),
                 "file_path": f"photos/{nom}"}
        elif methode in ("sendChatAction", "setMyCommands", "deleteWebhook"):
            r = True
        else:
            raise AssertionError(f"méthode Telegram inattendue : {methode}")
        return 200, json.dumps({"ok": True, "result": r}).encode()

    def textes(self, chat_id=None):
        return [e["text"] for e in self.envoyes if chat_id is None or e["chat_id"] == chat_id]


# ---------- API réelle (uvicorn) avec le vrai graphe ----------
class FauxAgentCite(FauxAgent):
    """Faux modèle qui cite le premier extrait trouvé (comme une réponse sourcée) et donne les figures trouvées par
    la vraie recherche filtrée par profil."""

    def demander(self, question, thread_id="session", chemin_photo=None, source=None, profil=None):
        from rag.recherche import rechercher
        r = super().demander(question, thread_id, chemin_photo, source, profil)
        if r.get("choix") == "faux modèle" and r.get("citations"):
            r["reponse"] = f"Réponse du faux modèle {r['citations'][0]}."
            r["figures"] = rechercher(question, k=2, type_="image", source=source, profil=profil)
        return r


class AssistantBot(AssistantGraphe):
    """Le vrai graphe et le vrai serveur MCP ; une photo passe par la vraie analyse avec une fausse vision."""

    def __init__(self, workflow, dossier):  # noqa: F811
        super().__init__(workflow)
        self.dossier, self.photo_presente = dossier, []

    def demander(self, question, fil, source, profil, mode, photo=None, auteur=None, jeton=None):
        if photo is not None:
            self.photo_presente.append(photo.exists())
        return self._w.demander(question, auteur, profil, fil.split(":", 1)[1], FauxAgentCite(), jeton=jeton,
                                source=source, chemin_photo=photo)


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def api_bot(workflow, tmp_path_factory):  # noqa: F811
    import uvicorn
    from api.main import creer_app
    from api.reglages import charger_reglages
    temp = tmp_path_factory.mktemp("temp_api")
    reglages = charger_reglages(env_test(MAINTIDOC_BOT_SECRET=SECRET_BOT), dossier_temp=temp,
                                dossier_pdf=tmp_path_factory.mktemp("pdf"))
    assistant = AssistantBot(workflow, temp)
    port = port_libre()
    serveur_api = uvicorn.Server(uvicorn.Config(creer_app(reglages, assistant), host="127.0.0.1", port=port,
                                                log_level="warning", access_log=False))
    fil = threading.Thread(target=serveur_api.run, daemon=True)
    fil.start()
    for _ in range(100):
        if serveur_api.started:
            break
        time.sleep(0.1)
    url = f"http://127.0.0.1:{port}"
    yield {"url": url, "temp": temp, "assistant": assistant}
    serveur_api.should_exit = True
    fil.join(timeout=10)


def connexion_web(url, identifiant):
    r = httpx.post(url + "/auth/login", json={"identifiant": identifiant, "mot_de_passe": MOTS_DE_PASSE[identifiant]})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def code(url, identifiant):
    r = httpx.post(url + "/telegram/code", headers=connexion_web(url, identifiant))
    assert r.status_code == 200, r.text
    return r.json()["code"]


def sql(requete, **parametres):
    from api.revocations import _moteur
    with _moteur().begin() as c:
        return c.execute(text(requete), parametres)


@pytest.fixture(autouse=True)
def sans_liaison():
    yield
    try:
        sql("DELETE FROM securite_test.liaisons_telegram")
    except Exception:
        pass


# ---------- Banc : le vrai bot, le faux Telegram ----------
class Banc:
    def __init__(self, url_api, dossier, **reglages):
        from bot_telegram.reglages import Reglages
        self.reglages = Reglages(jeton=JETON_BOT, secret_bot=SECRET_BOT, url_api=url_api,
                                 fichier_etat=dossier / "etat.json", **reglages)
        self.tg, self.maj = FauxTelegram(), 0

    async def __aenter__(self):
        from bot_telegram.bot import construire
        self.app = construire(self.reglages, requete=self.tg, requete_maj=FauxTelegram())
        await self.app.initialize()
        self.tg.envoyes.clear()
        return self

    async def __aexit__(self, *erreur):
        await self.app.bot_data["maintidoc"].client.fermer()
        await self.app.shutdown()

    def _update(self, donnees, update_id=None):
        self.maj += 1
        if update_id is None:
            update_id = next(NUMEROS)
        return Update.de_json({"update_id": update_id, **donnees}, self.app.bot)

    def message(self, texte, uid=POMPES, type_="private", age_s=0, update_id=None, **autres):
        m = {"message_id": 1 + self.maj, "date": int(time.time() - age_s), "text": texte,
             "chat": {"id": uid if type_ == "private" else -100, "type": type_},
             "from": {"id": uid, "is_bot": False, "first_name": "Essai"}, **autres}
        if texte.startswith("/"):
            m["entities"] = [{"type": "bot_command", "offset": 0, "length": len(texte.split()[0])}]
        return self._update({"message": m}, update_id)

    def photo(self, octets, legende, uid=POMPES):
        self.tg.fichiers["photo1.jpg"] = octets
        return self._update({"message": {
            "message_id": 500, "date": int(time.time()), "caption": legende,
            "photo": [{"file_id": "photo1", "file_unique_id": "p1", "width": 800, "height": 600,
                       "file_size": len(octets)}],
            "chat": {"id": uid, "type": "private"}, "from": {"id": uid, "is_bot": False, "first_name": "Essai"}}})

    def clic(self, donnees, uid=POMPES, message_id=1, type_="private"):
        return self._update({"callback_query": {
            "id": str(secrets.randbelow(10**9)), "chat_instance": "ci", "data": donnees,
            "from": {"id": uid, "is_bot": False, "first_name": "Essai"},
            "message": {"message_id": message_id, "date": int(time.time()), "text": "brouillon",
                        "chat": {"id": uid if type_ == "private" else -100, "type": type_}}}})

    async def envoyer(self, *updates):
        avant = len(self.tg.envoyes)
        await asyncio.gather(*(self.app.process_update(u) for u in updates))
        return [e["text"] for e in self.tg.envoyes[avant:]]

    def dernier_brouillon(self):
        return next(e for e in reversed(self.tg.envoyes) if e["boutons"])

    @staticmethod
    def donnees(brouillon, action):
        return next(b["callback_data"] for b in brouillon["boutons"]["inline_keyboard"][0]
                    if b["callback_data"].startswith(action + ":"))


def jouer(scenario):
    """Scénario asynchrone dans son propre fil (Playwright synchrone occupe déjà une boucle dans ce fil)."""
    erreurs = []

    def executer():
        try:
            asyncio.run(scenario())
        except BaseException as erreur:          # transmise au test
            erreurs.append(erreur)
    fil = threading.Thread(target=executer)
    fil.start()
    fil.join()
    if erreurs:
        raise erreurs[0]


def lier(url, uid, identifiant):
    from api.liaisons import Liaisons
    l = Liaisons("securite_test")
    assert l.lier(code(url, identifiant), uid) == identifiant


def tout(textes):
    return "\n".join(textes)


# ---------- Identité ----------
def test_compte_non_relie_ne_recoit_aucune_donnee(api_bot, tmp_path):
    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            debut = await b.envoyer(b.message("/start", uid=INCONNU))
            assert "n'est pas relié" in tout(debut) and "serveurs de Telegram" in tout(debut)
            for commande in ("Quelle est la pression maximale de la PMP301 ?", "/ask pression PMP301",
                             "/history POMPE-001", "/tickets POMPE-001", "/tickets",
                             "/create_ticket POMPE-001 voyant orange"):
                r = tout(await b.envoyer(b.message(commande, uid=INCONNU)))
                assert "n'est pas relié" in r and "PMP301, p." not in r and "TCK-" not in r
            assert "Aucun brouillon affiché" in tout(await b.envoyer(b.message("/approve", uid=INCONNU)))
    jouer(scenario)


def test_link_code_usage_unique_expire_et_logout(api_bot, tmp_path):
    url = api_bot["url"]

    async def scenario():
        async with Banc(url, tmp_path) as b:
            c = code(url, "tech.pompes")
            r = tout(await b.envoyer(b.message(f"/link {c.lower()}", uid=POMPES)))
            assert "Compte relié : <b>tech.pompes</b>" in r
            assert b.tg.supprimes, "le message qui contient le code est supprimé"
            # code déjà utilisé, par un autre compte Telegram
            assert "Code invalide, expiré ou déjà utilisé" in tout(await b.envoyer(b.message(f"/link {c}", uid=INCONNU)))
            # code expiré
            c2 = code(url, "tech.moteurs")
            sql("UPDATE securite_test.codes_telegram SET expiration = now() - interval '1 second'")
            assert "Code invalide, expiré ou déjà utilisé" in tout(await b.envoyer(b.message(f"/link {c2}",
                                                                                              uid=MOTEURS)))
            assert "n'est pas relié" in tout(await b.envoyer(b.message("/start", uid=MOTEURS)))
            # compte relié : identité donnée par l'API
            assert "tech.pompes" in tout(await b.envoyer(b.message("/start", uid=POMPES)))
            # /logout : plus aucune donnée
            assert "Compte délié" in tout(await b.envoyer(b.message("/logout", uid=POMPES)))
            assert "n'est pas relié" in tout(await b.envoyer(b.message("pression PMP301 ?", uid=POMPES)))
            # révocation depuis Streamlit (API web)
            lier(url, POMPES, "tech.pompes")
            entete = connexion_web(url, "tech.pompes")
            assert httpx.get(url + "/telegram/liaison", headers=entete).json()["relie"] is True
            assert httpx.delete(url + "/telegram/liaison", headers=entete).status_code == 204
            assert "n'est pas relié" in tout(await b.envoyer(b.message("pression PMP301 ?", uid=POMPES)))
    jouer(scenario)


def test_api_liaison_securite(api_bot):
    url = api_bot["url"]
    bot = {"X-MaintiDoc-Bot": SECRET_BOT, "X-Telegram-Id": "444"}
    # le bot ne peut pas créer de code, ni ajouter un document : jeton web seulement
    assert httpx.post(url + "/telegram/code", headers=bot).status_code == 401
    assert httpx.post(url + "/auth/logout", headers=bot).status_code == 401
    # mauvais secret, identifiant Telegram invalide
    assert httpx.get(url + "/auth/moi", headers={**bot, "X-MaintiDoc-Bot": "x" * 40}).status_code == 401
    assert httpx.get(url + "/auth/moi", headers={**bot, "X-Telegram-Id": "-5"}).status_code == 401
    # trop de codes faux : 429, même avec un bon code ensuite
    for _ in range(5):
        assert httpx.post(url + "/bot/lier", json={"code": "ABCDEFGH"}, headers=bot).status_code == 400
    bon = code(url, "tech.pompes")
    assert httpx.post(url + "/bot/lier", json={"code": bon}, headers=bot).status_code == 429
    # jeton interne d'une requête du bot : révoqué à la fin de la requête
    lier(url, MOTEURS, "tech.moteurs")
    avant = sql("SELECT count(*) FROM securite_test.revocations").scalar()
    assert httpx.get(url + "/auth/moi", headers={**bot, "X-Telegram-Id": str(MOTEURS)}).json()["identifiant"] == \
        "tech.moteurs"
    for _ in range(50):                                   # révocation à la sortie de la dépendance
        if sql("SELECT count(*) FROM securite_test.revocations").scalar() == avant + 1:
            break
        time.sleep(0.1)
    assert sql("SELECT count(*) FROM securite_test.revocations").scalar() == avant + 1


# ---------- Questions ----------
def test_ask_message_simple_figure_et_clarification(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            r = tout(await b.envoyer(b.message("Quelle est la pression maximale de la pompe PMP301 ?")))
            assert "Source :" in r and "[PMP301, p." in r and "<blockquote>" in r
            assert "Je cherche dans les manuels" in r and b.tg.supprimes      # indicateur d'attente, puis retiré
            assert b.app.bot_data["maintidoc"].etat.utilisateur(POMPES)["conversation"]
            r = tout(await b.envoyer(b.message("/ask Montre la figure du panneau de commande de la PMP301")))
            assert b.tg.photos and "[PMP301, p." in b.tg.photos[-1]["caption"]
            # clarification : deux voyants à la fois, une question précise
            r = tout(await b.envoyer(b.message("Le voyant rouge et le voyant orange sont allumés sur POMPE-001, "
                                               "que faire ?")))
            assert "?" in r and "TCK-" not in r
    jouer(scenario)


def test_acces_interdit(api_bot, tmp_path):
    lier(api_bot["url"], MOTEURS, "tech.moteurs")
    avant = tickets()

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            r = tout(await b.envoyer(b.message("/history POMPE-001", uid=MOTEURS)))
            assert "Je ne trouve pas l'équipement POMPE-001" in r and "TCK-" not in r
            r = tout(await b.envoyer(b.message("/create_ticket POMPE-001 voyant orange clignotant", uid=MOTEURS)))
            assert "Je ne trouve pas l'équipement POMPE-001" in r
            assert not any(e["boutons"] for e in b.tg.envoyes)
    jouer(scenario)
    assert tickets() == avant


def test_history_et_tickets(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            r = tout(await b.envoyer(b.message("/history POMPE-001")))
            assert "Historique de l'équipement" in r and "Dernières interventions" in r
            r = tout(await b.envoyer(b.message("/tickets pompe-001")))
            assert "Tickets ouverts" in r
            assert "Précisez l'équipement" in tout(await b.envoyer(b.message("/history")))
            assert "Aucun brouillon de ticket en attente" in tout(await b.envoyer(b.message("/tickets")))
    jouer(scenario)


def test_photo_floue_et_photo_supprimee(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            r = tout(await b.envoyer(b.photo(PHOTO_FLOUE.read_bytes(), "/analyze Que signifie ce voyant ?")))
            assert "J'analyse la photo" in r
            assert re.search(r"flou|lisible|nette|reprendre", r, re.IGNORECASE), r
            assert "Ajoutez votre question en légende" in tout(await b.envoyer(b.photo(PHOTO_FLOUE.read_bytes(), "")))
            assert "Envoyez une photo" in tout(await b.envoyer(b.message("/analyze")))
    jouer(scenario)
    assert api_bot["assistant"].photo_presente[-1] is True                # reçue par l'API…
    assert not list(api_bot["temp"].iterdir())                            # … et supprimée après l'analyse
    assert not list(tmp_path.glob("*.jpg"))                                # le bot n'écrit aucune photo


# ---------- Tickets : approuver, modifier, refuser ----------
QUESTION_TICKET = "/create_ticket POMPE-001 voyant orange clignotant"


def ticket_en_base(numero):
    from test_validation import ticket_en_base as lire
    return lire(numero)


def test_approuver_double_clic_et_ancien_message(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")
    avant = tickets()

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            r = tout(await b.envoyer(b.message(QUESTION_TICKET)))
            brouillon = b.dernier_brouillon()
            assert "Brouillon de ticket – en attente de votre validation" in brouillon["text"]
            assert "POMPE-001" in brouillon["text"] and tickets() == avant
            assert [x["text"] for x in brouillon["boutons"]["inline_keyboard"][0]] == ["✅ Approuver", "✏️ Modifier",
                                                                                       "🚫 Refuser"]
            approuver = b.donnees(brouillon, "ap")
            # double clic : deux clics en même temps
            r = tout(await b.envoyer(b.clic(approuver, message_id=brouillon["message_id"]),
                                     b.clic(approuver, message_id=brouillon["message_id"])))
            assert tickets() == avant + 1
            numero = re.search(r"TCK-\d+", r).group(0)
            assert f"Numéro : <b>{numero}</b>" in r and "Ticket créé" in r
            en_base = ticket_en_base(numero)
            assert en_base["auteur"] == "tech.pompes" and en_base["equipment_id"] == "POMPE-001"
            assert en_base["titre"] in brouillon["text"].replace("&#x27;", "'")
            # ancien message : bouton cliqué de nouveau, puis /approve
            r = tout(await b.envoyer(b.clic(approuver, message_id=brouillon["message_id"])))
            assert "déjà donné un ticket" in r and tickets() == avant + 1
            assert "Aucun brouillon affiché" in tout(await b.envoyer(b.message("/approve")))
            assert tickets() == avant + 1
    jouer(scenario)


def test_modifier_puis_approuver(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")
    avant = tickets()
    titre = "Voyant orange clignotant – POMPE-001 : contrôle aspiration"
    description = "Contrôler la vanne d'aspiration & le niveau de la bâche <urgent>."

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            await b.envoyer(b.message(QUESTION_TICKET))
            premier = b.dernier_brouillon()
            r = tout(await b.envoyer(b.clic(b.donnees(premier, "mo"), message_id=premier["message_id"])))
            assert "Envoyez le nouveau contenu" in r
            assert "invalide" in tout(await b.envoyer(b.message("court")))                   # refusé, on attend
            r = tout(await b.envoyer(b.message(f"{titre}\n{description}")))
            assert "Brouillon modifié" in r and "&amp; le niveau de la bâche &lt;urgent&gt;" in r   # contenu exact
            second = b.dernier_brouillon()
            assert premier["message_id"] in b.tg.sans_boutons                    # anciens boutons retirés
            # bouton de l'ancien message (ancienne empreinte) : aucune action
            r = tout(await b.envoyer(b.clic(b.donnees(premier, "ap"), message_id=premier["message_id"])))
            assert "ancienne version du brouillon" in r and tickets() == avant
            r = tout(await b.envoyer(b.message("/approve")))
            numero = re.search(r"TCK-\d+", r).group(0)
            assert tickets() == avant + 1
            en_base = ticket_en_base(numero)
            assert en_base["titre"] == titre and en_base["description"] == description
            assert second["message_id"] in b.tg.sans_boutons                      # approuvé : boutons retirés
    jouer(scenario)


def test_refuser_bouton_et_cancel(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")
    avant = tickets()

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            await b.envoyer(b.message(QUESTION_TICKET))
            brouillon = b.dernier_brouillon()
            r = tout(await b.envoyer(b.clic(b.donnees(brouillon, "re"), message_id=brouillon["message_id"])))
            assert "Brouillon refusé" in r and "Aucun ticket n'a été créé" in r
            r = tout(await b.envoyer(b.clic(b.donnees(brouillon, "ap"), message_id=brouillon["message_id"])))
            assert "a été refusé" in r
            await b.envoyer(b.message(QUESTION_TICKET))
            second = b.dernier_brouillon()
            await b.envoyer(b.clic(b.donnees(second, "mo"), message_id=second["message_id"]))
            assert "Modification annulée" in tout(await b.envoyer(b.message("/cancel")))
            assert "Brouillon refusé" in tout(await b.envoyer(b.message("/cancel")))
            assert "Rien à annuler" in tout(await b.envoyer(b.message("/cancel")))
    jouer(scenario)
    assert tickets() == avant


def test_bouton_d_un_autre_utilisateur(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")
    lier(api_bot["url"], MOTEURS, "tech.moteurs")
    avant = tickets()

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            await b.envoyer(b.message(QUESTION_TICKET))
            brouillon = b.dernier_brouillon()
            for action in ("ap", "re", "mo"):
                r = tout(await b.envoyer(b.clic(b.donnees(brouillon, action), uid=MOTEURS)))
                assert "n'est pas le vôtre" in r
            assert "n'est pas relié" in tout(await b.envoyer(b.clic(b.donnees(brouillon, "ap"), uid=INCONNU)))
            # le brouillon de tech.pompes est toujours en attente, intact
            demande_id = b.donnees(brouillon, "ap").split(":")[1]
            entete = connexion_web(api_bot["url"], "tech.pompes")
            assert httpx.get(api_bot["url"] + f"/brouillons/{demande_id}", headers=entete).json()["statut"] == \
                "en_attente"
    jouer(scenario)
    assert tickets() == avant


# ---------- Sécurité et robustesse ----------
def test_groupe_refuse(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            r = tout(await b.envoyer(b.message("/ask pression PMP301", type_="group")))
            assert "discussion privée" in r and "PMP301, p." not in r and -100 in b.tg.quittes
            await b.envoyer(b.clic("ap:" + "0" * 32 + ":" + "0" * 24, type_="supergroup"))
            assert any("discussion privée" in a for a in b.tg.alertes)
    jouer(scenario)


def test_api_arretee(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")

    async def scenario():
        async with Banc(f"http://127.0.0.1:{port_libre()}", tmp_path) as b:
            r = tout(await b.envoyer(b.message("Quelle est la pression maximale de la PMP301 ?")))
            assert "ne répond pas" in r
            assert "ne répond pas" in tout(await b.envoyer(b.message("/start")))
    jouer(scenario)


def test_limites_doublons_et_redemarrage(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")

    async def scenario():
        async with Banc(api_bot["url"], tmp_path, messages_par_minute=4) as b:
            assert "trop longue" in tout(await b.envoyer(b.message("x" * 1001)))
            assert "interruption du bot" in tout(await b.envoyer(b.message("/help", age_s=3600)))
            r = await b.envoyer(*(b.message("/help") for _ in range(4)))
            assert "Trop de messages" in tout(r)
        async with Banc(api_bot["url"], tmp_path) as b:
            u = b.message("/help", update_id=5_000_000)
            assert await b.envoyer(u)
            assert await b.envoyer(b.message("/help", update_id=5_000_000)) == []        # même mise à jour : ignorée
        async with Banc(api_bot["url"], tmp_path) as b:                             # redémarrage du bot
            assert await b.envoyer(b.message("/help", update_id=5_000_000)) == []
            assert await b.envoyer(b.message("/help", update_id=5_000_001))
    jouer(scenario)


def test_une_demande_a_la_fois(api_bot, tmp_path):
    lier(api_bot["url"], POMPES, "tech.pompes")

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            r = await b.envoyer(b.message("Quelle est la pression maximale de la PMP301 ?"),
                                b.message("Quel est le débit minimal de la PMP301 ?"))
            assert sum("déjà en cours" in t for t in r) == 1
    jouer(scenario)


def test_jeton_du_bot_absent_des_journaux(api_bot, tmp_path, caplog):
    import logging
    lier(api_bot["url"], POMPES, "tech.pompes")
    caplog.set_level(logging.DEBUG)

    async def scenario():
        async with Banc(api_bot["url"], tmp_path) as b:
            await b.envoyer(b.message("/start"), b.message("/help"))
            logging.getLogger("essai").error("échec sur https://api.telegram.org/bot%s/getUpdates", JETON_BOT)
            try:
                raise RuntimeError(f"url https://api.telegram.org/bot{JETON_BOT}/sendMessage")
            except RuntimeError:
                logging.getLogger("essai").exception("erreur")
            assert all(JETON_BOT not in t and SECRET_BOT not in t for t in b.tg.textes())
    jouer(scenario)
    assert caplog.records
    assert JETON_BOT not in caplog.text and SECRET_BOT not in caplog.text and "[masqué]" in caplog.text


# ---------- Mise en forme ----------
def test_mise_en_forme_echappee_et_decoupee():
    from bot_telegram.formatage import decouper, depuis_html
    bloc = ('<div class="r"><script>alert(1)</script><div class="txt"><p>Pression &lt;b&gt; 10 bar &amp; plus</p>'
            '</div><div class="meta"><span>Source</span><span class="page">PMP301, p. 2</span></div>'
            '<div class="extrait"><div class="titre-bloc">Extrait du manuel</div><p class="citation-manuel">'
            'maximum <mark>10</mark> bar</p></div><details><summary>Détails</summary><p class="technique">'
            'faux modèle · 3 s</p></details><!--brouillon--><p>brouillon caché</p><!--/brouillon--></div>')
    t = depuis_html(bloc)
    assert "alert" not in t and "Détails" not in t and "faux modèle" not in t and "brouillon caché" not in t
    assert "Pression &lt;b&gt; 10 bar &amp; plus" in t and "Source : [PMP301, p. 2]" in t
    assert "<blockquote><b>Extrait du manuel</b>" in t and "<b>10</b>" in t
    long = "<blockquote>" + "\n".join(f"ligne {i} " + "mot " * 30 for i in range(200)) + "</blockquote>"
    morceaux = decouper(long)
    assert len(morceaux) > 1 and all(len(m) < 4096 for m in morceaux)
    assert all(m.count("<blockquote>") == m.count("</blockquote>") == 1 for m in morceaux)


# ---------- Interface : code affiché dans Streamlit, puis /link, puis déliaison ----------
def test_relier_depuis_streamlit(api_bot, tmp_path):
    import os
    import subprocess
    import sys
    import urllib.request
    sync_api = pytest.importorskip("playwright.sync_api")
    port = port_libre()
    env = {**os.environ, **env_test(), "MAINTIDOC_API_URL": api_bot["url"], "PYTHONIOENCODING": "utf-8"}
    processus = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", str(port),
                                  "--server.address", "127.0.0.1", "--server.headless", "true"],
                                 cwd=RACINE, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(120):
            try:
                if urllib.request.urlopen(f"{url}/_stcore/health", timeout=2).read() == b"ok":
                    break
            except OSError:
                time.sleep(0.5)
        with sync_api.sync_playwright() as p:
            navigateur = p.chromium.launch(headless=True)
            page = navigateur.new_page(viewport={"width": 1440, "height": 1100})

            def ouvrir_parametres():
                page.goto(url)
                page.get_by_label("Identifiant").fill("tech.pompes")
                page.get_by_label("Mot de passe", exact=True).fill(MOTS_DE_PASSE["tech.pompes"])
                page.get_by_role("button", name="Se connecter").click()
                page.wait_for_selector(".st-key-panneau", timeout=60_000)
                page.get_by_role("button", name="Paramètres").click()
            ouvrir_parametres()
            page.get_by_role("button", name="Relier Telegram").click()
            commande = page.locator("code", has_text="/link ").first
            commande.wait_for(timeout=30_000)
            texte = commande.inner_text().strip()
            assert re.fullmatch(r"/link [A-Z0-9]{8}", texte)
            assert page.get_by_text("Aucun mot de passe dans Telegram").is_visible()

            async def scenario():
                async with Banc(api_bot["url"], tmp_path) as b:
                    assert "Compte relié : <b>tech.pompes</b>" in tout(await b.envoyer(b.message(texte)))
            jouer(scenario)
            ouvrir_parametres()                                     # nouvelle session : liaison lue dans la base
            page.get_by_text("Compte Telegram relié depuis").wait_for(timeout=30_000)
            page.get_by_role("button", name="Délier Telegram").click()
            page.get_by_text("Compte Telegram délié").wait_for(timeout=30_000)
            navigateur.close()

        async def apres():
            async with Banc(api_bot["url"], tmp_path) as b:
                assert "n'est pas relié" in tout(await b.envoyer(b.message("/start")))
        jouer(apres)
    finally:
        processus.terminate()
        processus.wait(timeout=30)
