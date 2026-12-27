"""Mise en forme pour Telegram (mode HTML) du bloc de réponse produit par l'API, sans rien rédiger.

Le contenu est celui de Streamlit : l'API renvoie le même bloc HTML (affichage_html, rag/affichage.py) que
l'interface web ; il est converti ici en HTML Telegram (b, i, blockquote seulement). Le volet « Détails » (ligne
technique, autres passages) est laissé de côté, comme le brouillon de ticket, affiché à part avec ses boutons.
Tout texte est échappé ; un message trop long est découpé sans couper une balise.
"""
import html
import re
from html.parser import HTMLParser

LONGUEUR_MAX = 3800                 # limite Telegram : 4096 caractères après analyse des entités
IGNORES = {"details", "style", "script", "svg", "img", "summary"}
BALISE = re.compile(r"<(/?)(b|i|blockquote)>")


def echapper(texte):
    return html.escape(str(texte or ""), quote=False)


class _Conversion(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sortie, self.pile, self.ignore, self.brouillon, self.meta = [], [], 0, False, 0

    # pile : (balise, ce qu'il faut écrire à sa fermeture)
    def handle_starttag(self, balise, attributs):
        if balise in ("br", "img", "hr"):
            if balise == "br" and not self.ignore and not self.brouillon:
                self.sortie.append("\n")
            return
        classes = (dict(attributs).get("class") or "").split()
        fin = ""
        if self.ignore or self.brouillon or balise in IGNORES:
            self.ignore += 1
            self.pile.append((balise, None))
            return
        if balise == "div" and "titre-bloc" in classes:
            self.sortie.append("\n<b>")
            fin = "</b>\n"
        elif balise == "div" and "extrait" in classes:
            self.sortie.append("\n<blockquote>")
            fin = "</blockquote>\n"
        elif balise == "div" and "meta" in classes:
            self.meta += 1
            self.sortie.append("\n")
            fin = "\n"
            self.pile.append((balise, "META"))
            return
        elif balise == "span" and "page" in classes:
            self.sortie.append(" [" if self.meta else "[")
            fin = "]"
        elif balise == "span" and self.meta:
            fin = " :"
        elif balise == "div" and ("note" in classes or "titre-extrait" in classes):
            self.sortie.append("\n<i>")
            fin = "</i>\n"
        elif balise == "div" and "solution" in classes:
            self.sortie.append("\n   → ")
            fin = "\n"
        elif balise in ("b", "strong", "mark"):
            self.sortie.append("<b>")
            fin = "</b>"
        elif balise in ("i", "em"):
            self.sortie.append("<i>")
            fin = "</i>"
        elif balise == "li":
            self.sortie.append("\n• ")
            fin = "\n"
        elif balise in ("th", "td"):
            fin = " · "
        elif balise == "tr":
            self.sortie.append("\n")
            fin = "\n"
        elif balise in ("p", "div", "ul", "table"):
            self.sortie.append("\n")
            fin = "\n"
        self.pile.append((balise, fin))

    def handle_endtag(self, balise):
        while self.pile:
            ouverte, fin = self.pile.pop()
            if fin is None:
                self.ignore -= 1
            else:
                if fin == "META":
                    self.meta -= 1
                    fin = "\n"
                self.sortie.append(fin)
            if ouverte == balise:
                break

    def handle_comment(self, commentaire):
        if commentaire.strip() == "brouillon":
            self.brouillon = True
        elif commentaire.strip() == "/brouillon":
            self.brouillon = False

    def handle_data(self, texte):
        if self.ignore or self.brouillon:
            return
        if not texte.strip():
            return
        debut, fin = " " if texte[0].isspace() else "", " " if texte[-1].isspace() else ""
        texte = debut + " ".join(texte.split()) + fin
        if texte:
            self.sortie.append(echapper(texte))


def depuis_html(bloc):
    """HTML de l'API → texte au format HTML de Telegram."""
    analyse = _Conversion()
    analyse.feed(bloc or "")
    analyse.close()
    texte = "".join(analyse.sortie)
    texte = re.sub(r" · (\n|$)", r"\1", texte)                      # dernière cellule d'une ligne de tableau
    texte = re.sub(r"\] \[", "] [", texte)
    texte = re.sub(r"[ \t]+\n", "\n", texte)
    texte = re.sub(r"\n[ \t]+", "\n", texte)
    texte = re.sub(r"(<b>|<i>|<blockquote>)\n+", r"\n\1", texte)
    texte = re.sub(r"\n+(</b>|</i>|</blockquote>)", r"\1", texte)
    texte = re.sub(r"<(b|i)>\s*</\1>", "", texte)
    texte = re.sub(r"\n{3,}", "\n\n", texte).strip()
    return texte


def decouper(texte, longueur=LONGUEUR_MAX):
    """Morceaux de moins de « longueur » caractères, coupés entre deux lignes (ou deux mots) ; une balise ouverte
    à la coupure est fermée puis rouverte au morceau suivant."""
    morceaux, courant, ouvertes = [], "", []

    def fermer(ouv):
        return "".join(f"</{b}>" for b in reversed(ouv))

    def suivre(fragment, ouv):
        for m in BALISE.finditer(fragment):
            if m.group(1):
                if m.group(2) in ouv:
                    ouv.remove(m.group(2))
            else:
                ouv.append(m.group(2))
        return ouv

    unites = []
    for ligne in texte.split("\n"):
        if len(ligne) <= longueur // 2:
            unites.append(ligne + "\n")
            continue
        mots = ligne.split(" ")
        bout = ""
        for mot in mots:
            if len(bout) + len(mot) + 1 > longueur // 2 and bout:
                unites.append(bout)
                bout = ""
            while len(mot) > longueur // 2:                # mot géant (sans espace) : coupé net
                unites.append(mot[: longueur // 2])
                mot = mot[longueur // 2:]
            bout += mot + " "
        unites.append(bout.rstrip(" ") + "\n")
    debut_ouvertes = []
    for unite in unites:
        if len(courant) + len(unite) + 40 > longueur and courant.strip():
            morceaux.append(courant.rstrip("\n") + fermer(ouvertes))
            debut_ouvertes = list(ouvertes)
            courant = "".join(f"<{b}>" for b in debut_ouvertes)
        courant += unite
        ouvertes = suivre(unite, ouvertes)
    if courant.strip():
        morceaux.append(courant.rstrip("\n") + fermer(ouvertes))
    return [m for m in morceaux if re.sub(r"</?(b|i|blockquote)>", "", m).strip()]


# ---------- Brouillon de ticket ----------
TITRES_STATUT = {"en_attente": "📝 <b>Brouillon de ticket – en attente de votre validation</b>",
                 "cree": "✅ <b>Ticket créé</b>", "refuse": "🚫 <b>Brouillon refusé</b>",
                 "clos": "<b>Brouillon clos</b>"}


def texte_brouillon(b, message=""):
    """b : statut, equipment_id, titre, description, ticket_id (réponse de l'API). Contenu exact, échappé, non
    reformaté ; le numéro de ticket est celui renvoyé par le serveur de maintenance."""
    lignes = [TITRES_STATUT.get(b.get("statut"), TITRES_STATUT["en_attente"])]
    if b.get("statut") == "cree" and b.get("ticket_id"):
        lignes.append(f"Numéro : <b>{echapper(b['ticket_id'])}</b> (donné par le serveur de maintenance)")
    if b.get("creation_non_confirmee") and b.get("statut") == "en_attente":
        lignes.append("⚠ Création non confirmée par le serveur de maintenance : approuvez de nouveau pour vérifier "
                      "son résultat (même clé, aucun doublon possible).")
    lignes += ["", f"Équipement : <b>{echapper(b['equipment_id'])}</b>", f"Titre : <b>{echapper(b['titre'])}</b>",
               "Description :", f"<blockquote>{echapper(b['description'])}</blockquote>"]
    if b.get("statut") == "en_attente":
        lignes.append("<i>Aucun ticket n'a été créé. Vérifiez ce contenu exact avant de l'approuver.</i>")
    elif b.get("statut") == "refuse":
        lignes.append("<i>Aucun ticket n'a été créé ; ce brouillon est clos.</i>")
    if message:
        lignes += ["", echapper(message)]
    return "\n".join(lignes)
