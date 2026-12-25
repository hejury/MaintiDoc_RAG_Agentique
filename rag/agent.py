"""Étape 4 — Question-réponse.

1. repondre_rag() : pipeline RAG classique (recherche puis génération), pour comparer.
2. Agent LangChain : le RAG devient des outils ; l'agent choisit quoi chercher (passages, tableaux,
   figures), peut chercher plusieurs fois, garde l'historique (mémoire) et cite les manuels et les pages.

Plusieurs manuels sont indexés : chaque extrait est étiqueté [nom du manuel, p. N] à partir de ses
métadonnées, et les sources renvoyées à l'interface viennent de ces métadonnées, pas du texte du LLM.
Le paramètre « source » (nom du PDF) limite la recherche à un seul manuel.
"""
import re
import time

from langchain.agents import create_agent
from langchain.messages import HumanMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from rag import modeles
from rag.garde_fou import avertissement, verifier
from rag.glossaire import consigne_traduction, enrichir
from rag.recherche import citation, citations, figures_par_photo, figures_par_texte, rechercher

# Aucune conversion d'unité : le petit modèle ajoute des conversions fausses (« 2,0 quarts (7,6 litres) »,
# « 30 ft (9 m) ») que l'utilisateur ne peut pas distinguer des valeurs du manuel.
SANS_CONVERSION = ("N'écris aucune conversion d'unité, même entre parenthèses : pas de mètres pour des pieds, "
                   "pas de litres pour des quarts ou des gallons, pas de millimètres pour des pouces, pas de °C "
                   "pour des °F. N'écris aucun nombre qui n'est pas dans les extraits.")

CONSIGNE = (
    "Tu es MaintiDoc, un assistant documentaire technique. Réponds en français, de façon précise, "
    "uniquement à partir des extraits fournis. Chaque extrait commence par son origine [nom du manuel, p. N] : "
    "cite chaque information exactement sous cette forme, par exemple [MN403, p. 9]. "
    "N'invente jamais de nom de manuel ni de numéro de page. "
    "Le N de « p. N » est le numéro de page de l'extrait, pas un numéro de figure ou de tableau. "
    "Recopie chaque valeur avec l'unité de l'extrait. " + SANS_CONVERSION + " "
    "Si l'information n'est pas dans les extraits, réponds « Je ne trouve pas cette information dans les manuels »."
)

# Consigne système de l'agent, en anglais et sans la phrase de repli : avec qwen3-vl:2b, la phrase
# « Je ne trouve pas… » dans la consigne système (ou une consigne d'outil en français) fait répondre le
# modèle tout de suite, sans appeler d'outil. Les règles de réponse sont donc ajoutées au résultat des outils.
CONSIGNE_AGENT = (
    "You are MaintiDoc, a technical documentation assistant for maintenance manuals. "
    "You do not know the manuals by heart: always call a search tool before answering, with an English query. "
    "Use chercher_passages for explanations and procedures, chercher_tableaux for numerical values, "
    "chercher_figures for diagrams and figures. For a compound question, search once per part. "
    "Then answer in French, precisely, using only the excerpts returned by the tools. "
    "Never convert units: copy each value with the unit written in the excerpt."
)

REGLES_REPONSE = (
    "\n\nRègles : réponds en français uniquement à partir de ces extraits. Cite chaque information "
    "exactement sous la forme [nom du manuel, p. N] de l'extrait d'où elle vient, par exemple [MN403, p. 9]. "
    "N'invente jamais de nom de manuel ni de numéro de page : le N de « p. N » est le numéro de page de "
    "l'extrait, pas un numéro de figure ou de tableau. Recopie chaque valeur avec l'unité de l'extrait. "
    + SANS_CONVERSION + " Si ces extraits ne contiennent pas l'information, réponds "
    "« Je ne trouve pas cette information dans les manuels »."
)


MOTS_VIDES = set("what which when where does have with from that this many much should must into about "
                 "quelle quel quels quelles comment combien faut pour dans avec sont est".split())


def mots_requete(*requetes):
    """Mots significatifs (4 lettres ou plus) des formulations de la question, pour choisir la fenêtre d'extrait."""
    mots = {m for r in requetes if r for m in re.findall(r"[a-z0-9][a-z0-9-]{3,}", enrichir(r).lower())}
    return mots - MOTS_VIDES


def _fenetre(texte, mots, taille):
    """Extrait d'au plus « taille » caractères. Un passage plus long n'est plus coupé à son début : on garde
    la fenêtre (commençant à une ligne ou à une phrase) qui contient le plus de mots de la question."""
    if len(texte) <= taille:
        return texte
    debuts = [0] + [m.end() for m in re.finditer(r"\n|(?<=[.;:])\s", texte)]
    meilleur = max(debuts, key=lambda d: (sum(m in texte[d:d + taille].lower() for m in mots), -d))
    return ("… " if meilleur else "") + texte[meilleur:meilleur + taille].strip() \
        + (" …" if meilleur + taille < len(texte) else "")


def _contexte(resultats, mots=(), taille_max=1600):
    """Extraits étiquetés [manuel, p. N], réduits à la partie utile pour ne pas dépasser le contexte du modèle."""
    return "\n\n".join(f"{citation(r)} ({r['type']}) {_fenetre(r['texte'], mots, taille_max)}" for r in resultats)


def requete_anglaise(question):
    """Les manuels sont en anglais : on traduit la question pour une recherche plus précise.
    Les termes du glossaire de maintenance trouvés dans la question sont imposés au traducteur."""
    termes = consigne_traduction(question)
    return modeles.llm().invoke(
        "Traduis cette question en anglais pour une recherche dans une documentation technique. "
        + (f"Utilise ces termes techniques : {termes}. " if termes else "")
        + f"Donne uniquement la traduction.\nQuestion : {question}").content.strip()


def _verifier(resultat, question):
    """Garde-fou : valeurs chiffrées de la réponse absentes des extraits fournis au modèle.
    Si le garde-fou en trouve, la réponse est régénérée une seule fois, à partir des mêmes extraits, avec
    l'interdiction de convertir les unités et la liste des valeurs absentes. Si une valeur absente reste,
    l'avertissement est conservé."""
    douteuses = verifier(resultat["reponse"], resultat["sources"])
    regeneree = False
    if douteuses:
        sources = list({(r.get("source"), r.get("page"), r["texte"]): r for r in resultat["sources"]}.values())
        prompt = (f"{CONSIGNE}\n\nExtraits :\n{_contexte(sources, mots_requete(question), 1000)}\n\n"
                  f"Question : {question}\n\nRéponse précédente : {resultat['reponse']}\n\n"
                  "Cette réponse contient des valeurs absentes des extraits : "
                  + ", ".join(f"« {v} »" for v in douteuses)
                  + ". Réécris la réponse sans ces valeurs. " + SANS_CONVERSION)
        resultat = {**resultat, "reponse": modeles.llm().invoke(prompt).content,
                    "reponse_initiale": resultat["reponse"]}
        douteuses, regeneree = verifier(resultat["reponse"], resultat["sources"]), True
    return {**resultat, "valeurs_non_verifiees": douteuses, "avertissement": avertissement(douteuses),
            "regeneree": regeneree}


MOTS_VISUELS = ("schéma", "schema", "figure", "diagramme", "image", "montre", "photo", "illustration")


def _figures(resultats, requete, question, source=None):
    """Figures à afficher : celles retrouvées dans les sources, sinon la plus proche avec CLIP
    si la question demande quelque chose de visuel."""
    figures = {r["chemin_image"]: r for r in resultats if r.get("chemin_image")}
    if not figures and any(mot in question.lower() for mot in MOTS_VISUELS):
        figures = {f["chemin_image"]: f for f in figures_par_texte(requete, k=1, source=source)}
    return list(figures.values())


# ---------- 1. RAG classique ----------
def repondre_rag(question, k=6, prioritaires=None, source=None):
    """prioritaires : extraits à placer en tête du contexte (par exemple la figure reconnue sur une photo).
    source : nom du PDF pour chercher dans un seul manuel (None = tous les manuels)."""
    debut = time.time()
    requete = requete_anglaise(question)
    prioritaires = prioritaires or []
    resultats = prioritaires + rechercher(requete, k=k - len(prioritaires), source=source, autres=(question,))
    prompt = f"{CONSIGNE}\n\nExtraits :\n{_contexte(resultats, mots_requete(requete, question))}\n\nQuestion : {question}"
    reponse = modeles.llm().invoke(prompt).content
    resultat = _verifier({"reponse": reponse, "sources": resultats, "citations": citations(resultats),
                          "figures": _figures(resultats, requete, question, source)}, question)
    return {**resultat, "duree": round(time.time() - debut, 1)}


# ---------- 2. RAG agentique ----------
class AgentMaintiDoc:
    def __init__(self):
        self.sources, self.figures, self.source, self.requete_en, self.question = [], [], None, "", ""

        def chercher(requete, k, type_):
            """Trois formulations fusionnées par RRF : la question traduite en anglais (les manuels sont en
            anglais), la question d'origine et la requête écrite par l'agent (souvent en français avec ce
            petit modèle). Le glossaire ajoute les termes anglais aux formulations en français."""
            return rechercher(self.requete_en or requete, k=k, type_=type_, source=self.source,
                              autres=(self.question, requete))

        @tool
        def chercher_passages(requete: str) -> str:
            """Chercher dans les manuels : passages de texte (explications, procédures), tableaux et
            descriptions de figures. Écris la requête en anglais : les manuels sont en anglais."""
            resultats = chercher(requete, 6, None)    # tous les types : le petit modèle appelle surtout cet outil
            self.sources += resultats
            return _contexte(resultats, mots_requete(self.requete_en, self.question, requete)) + REGLES_REPONSE

        @tool
        def chercher_tableaux(requete: str) -> str:
            """Chercher dans les tableaux des manuels (valeurs chiffrées, scores, paramètres, comparaisons).
            Écris la requête en anglais."""
            resultats = chercher(requete, 3, "tableau")
            self.sources += resultats
            return _contexte(resultats, mots_requete(self.requete_en, self.question, requete)) + REGLES_REPONSE

        @tool
        def chercher_figures(requete: str) -> str:
            """Chercher les figures et schémas des manuels (architecture, diagrammes) et leur description.
            Écris la requête en anglais."""
            resultats = chercher(requete, 3, "image")
            vues = {r["chemin_image"] for r in resultats}
            resultats += [f | {"texte": f["legende"], "type": "image"}
                          for f in figures_par_texte(self.requete_en or requete, k=1, source=self.source)
                          if f["chemin_image"] not in vues]
            self.sources += resultats
            self.figures += [r for r in resultats if r.get("chemin_image")]
            return _contexte(resultats, mots_requete(self.requete_en, self.question, requete)) + REGLES_REPONSE

        self.agent = create_agent(
            model=modeles.llm(),
            tools=[chercher_passages, chercher_tableaux, chercher_figures],
            system_prompt=CONSIGNE_AGENT,
            checkpointer=InMemorySaver(),
        )

    def demander(self, question, thread_id="session", chemin_photo=None, source=None):
        """Poser une question (éventuellement avec une photo), dans un manuel (source) ou dans tous (None).
        Renvoie réponse, sources, citations, figures, outils, durée."""
        debut = time.time()
        self.sources, self.figures, self.source = [], [], source
        self.requete_en = requete_anglaise(question)       # traduction utilisée par les outils
        self.question = question
        photo_reconnue = []
        if chemin_photo:                                   # question multimodale : la photo est comparée aux figures
            proches = figures_par_photo(chemin_photo, k=1, source=source)
            self.figures += proches
            photo_reconnue = [f | {"type": "image", "texte": f"{f['legende']}\n{f.get('description', '')}"}
                              for f in proches]
            question += "\n(Photo jointe : elle correspond à " + ", ".join(
                f"« {f['legende']} » {citation(f)}" for f in proches) + ". Réponds à propos de cette figure.)"

        resultat = self.agent.invoke({"messages": [HumanMessage(question)]},
                                     config={"configurable": {"thread_id": thread_id}})
        messages = resultat["messages"]
        dernier_humain = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
        outils = [f"{a['name']}({a['args'].get('requete', '')})"
                  for m in messages[dernier_humain:] for a in getattr(m, "tool_calls", [])]

        if not outils:                                     # repli : le petit modèle n'a appelé aucun outil
            secours = repondre_rag(question, prioritaires=photo_reconnue, source=source)
            figures = list({f["chemin_image"]: f for f in self.figures + secours["figures"]}.values())
            return {**secours, "figures": figures, "outils": ["repli : RAG classique"],
                    "duree": round(time.time() - debut, 1)}

        figures = list({f["chemin_image"]: f for f in self.figures}.values())
        sources = photo_reconnue + self.sources
        resultat = _verifier({"reponse": messages[-1].content, "sources": sources, "citations": citations(sources),
                              "figures": figures, "outils": outils}, self.question)
        return {**resultat, "duree": round(time.time() - debut, 1)}
