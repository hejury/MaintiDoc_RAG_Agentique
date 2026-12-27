"""Appels du bot à l'API MaintiDoc, et à elle seule (aucun accès à la base, aux modèles ni au serveur MCP).

Chaque requête porte le secret du bot et l'identifiant Telegram de l'auteur du message ; l'API retrouve le compte
MaintiDoc relié et applique ses droits. Le bot ne garde aucun jeton d'utilisateur.
"""
import httpx

NON_RELIE = ("Votre compte Telegram n'est pas relié à MaintiDoc. Connectez-vous à MaintiDoc (navigateur), "
             "ouvrez Paramètres → « Relier Telegram », puis envoyez ici : /link CODE")
INJOIGNABLE = "Le service MaintiDoc ne répond pas pour le moment : réessayez dans quelques minutes."


class ErreurApi(Exception):
    """Réponse d'erreur de l'API : message pour l'utilisateur, et le brouillon actuel s'il est renvoyé."""

    def __init__(self, code, message, brouillon=None):
        super().__init__(message)
        self.code, self.message, self.brouillon = code, message, brouillon


class NonRelie(ErreurApi):
    pass


class Injoignable(ErreurApi):
    pass


class ClientApi:
    def __init__(self, url, secret_bot, delai_s=330.0, transport=None):
        self._client = httpx.AsyncClient(base_url=url, timeout=httpx.Timeout(delai_s, connect=5.0),
                                         transport=transport, headers={"X-MaintiDoc-Bot": secret_bot})

    async def fermer(self):
        await self._client.aclose()

    async def _requete(self, methode, chemin, telegram_id, **options):
        try:
            r = await self._client.request(methode, chemin, headers={"X-Telegram-Id": str(int(telegram_id))},
                                           **options)
        except httpx.HTTPError:
            raise Injoignable(0, INJOIGNABLE) from None
        if r.status_code < 400:
            return r
        try:
            corps = r.json()
        except ValueError:
            corps = {}
        detail = corps.get("detail") if isinstance(corps.get("detail"), str) else None
        if r.status_code == 401:
            raise NonRelie(401, NON_RELIE if chemin != "/bot/lier" else (detail or NON_RELIE))
        if r.status_code >= 500 and detail is None:
            raise Injoignable(r.status_code, INJOIGNABLE)
        raise ErreurApi(r.status_code, detail or f"Erreur de l'API ({r.status_code}).", corps.get("brouillon"))

    # ----- identité -----
    async def lier(self, telegram_id, code):
        return (await self._requete("POST", "/bot/lier", telegram_id, json={"code": code})).json()

    async def delier(self, telegram_id):
        await self._requete("POST", "/bot/delier", telegram_id)

    async def moi(self, telegram_id):
        return (await self._requete("GET", "/auth/moi", telegram_id)).json()

    # ----- questions -----
    async def question(self, telegram_id, texte, conversation_id=None, photo=None):
        """photo : (octets, type MIME) ou None. Envoyée en multipart, jamais écrite sur le disque par le bot."""
        champs = {"question": texte, **({"conversation_id": conversation_id} if conversation_id else {})}
        if photo is None:
            return (await self._requete("POST", "/questions", telegram_id, json=champs)).json()
        octets, type_ = photo
        return (await self._requete("POST", "/questions", telegram_id, data=champs,
                                    files={"photo": ("photo.jpg", octets, type_)})).json()

    async def figure(self, telegram_id, url):
        return (await self._requete("GET", url, telegram_id)).content

    # ----- brouillons -----
    async def brouillons(self, telegram_id):
        return (await self._requete("GET", "/brouillons", telegram_id)).json()

    async def brouillon(self, telegram_id, demande_id):
        return (await self._requete("GET", f"/brouillons/{demande_id}", telegram_id)).json()

    async def approuver(self, telegram_id, demande_id, empreinte):
        return (await self._requete("POST", f"/brouillons/{demande_id}/approuver", telegram_id,
                                    json={"empreinte": empreinte})).json()

    async def modifier(self, telegram_id, demande_id, empreinte, titre, description):
        return (await self._requete("POST", f"/brouillons/{demande_id}/modifier", telegram_id,
                                    json={"empreinte": empreinte, "titre": titre, "description": description})).json()

    async def refuser(self, telegram_id, demande_id):
        return (await self._requete("POST", f"/brouillons/{demande_id}/refuser", telegram_id)).json()
