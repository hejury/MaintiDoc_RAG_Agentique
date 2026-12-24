"""Étape 4 — Question-réponse.

1. repondre_rag() : pipeline RAG classique (recherche puis génération), pour comparer.
2. Agent LangChain : le RAG devient des outils ; l'agent choisit quoi chercher (passages, tableaux,
   figures), peut chercher plusieurs fois, garde l'historique (mémoire) et cite les manuels et les pages.

Plusieurs manuels sont indexés : chaque extrait est étiqueté [nom du manuel, p. N] à partir de ses
métadonnées, et les sources renvoyées à l'interface viennent de ces métadonnées, pas du texte du LLM.
Le paramètre « source » (nom du PDF) limite la recherche à un seul manuel.
"""
import time

from langchain.agents import create_agent
from langchain.messages import HumanMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from rag import modeles
from rag.recherche import citation, citations, figures_par_photo, figures_par_texte, rechercher

CONSIGNE = (
    "Tu es MaintiDoc, un assistant documentaire technique. Réponds en français, de façon précise, "
    "uniquement à partir des extraits fournis. Chaque extrait commence par son origine [nom du manuel, p. N] : "
    "cite chaque information exactement sous cette forme, par exemple [MN403, p. 9]. "
    "N'invente jamais de nom de manuel ni de numéro de page. "
    "Si l'information n'est pas dans les extraits, réponds « Je ne trouve pas cette information dans les manuels »."
)


def _contexte(resultats, taille_max=1200):
    """Extraits étiquetés [manuel, p. N], coupés pour ne pas dépasser le contexte du modèle."""
    return "\n\n".join(f"{citation(r)} ({r['type']}) {r['texte'][:taille_max]}" for r in resultats)


def requete_anglaise(question):
    """Les manuels sont en anglais : on traduit la question pour une recherche plus précise."""
    return modeles.llm().invoke(
        "Traduis cette question en anglais pour une recherche dans une documentation technique. "
        f"Donne uniquement la traduction.\nQuestion : {question}").content.strip()


MOTS_VISUELS = ("schéma", "schema", "figure", "diagramme", "image", "montre", "photo", "illustration")


def _figures(resultats, requete, question, source=None):
    """Figures à afficher : celles retrouvées dans les sources, sinon la plus proche avec CLIP
    si la question demande quelque chose de visuel."""
    figures = {r["chemin_image"]: r for r in resultats if r.get("chemin_image")}
    if not figures and any(mot in question.lower() for mot in MOTS_VISUELS):
        figures = {f["chemin_image"]: f for f in figures_par_texte(requete, k=1, source=source)}
    return list(figures.values())


# ---------- 1. RAG classique ----------
def repondre_rag(question, k=4, prioritaires=None, source=None):
    """prioritaires : extraits à placer en tête du contexte (par exemple la figure reconnue sur une photo).
    source : nom du PDF pour chercher dans un seul manuel (None = tous les manuels)."""
    debut = time.time()
    requete = requete_anglaise(question)
    prioritaires = prioritaires or []
    resultats = prioritaires + rechercher(requete, k=k - len(prioritaires), source=source)
    prompt = f"{CONSIGNE}\n\nExtraits :\n{_contexte(resultats)}\n\nQuestion : {question}"
    reponse = modeles.llm().invoke(prompt).content
    return {"reponse": reponse, "sources": resultats, "citations": citations(resultats),
            "figures": _figures(resultats, requete, question, source), "duree": round(time.time() - debut, 1)}


# ---------- 2. RAG agentique ----------
class AgentMaintiDoc:
    def __init__(self):
        self.sources, self.figures, self.source = [], [], None

        @tool
        def chercher_passages(requete: str) -> str:
            """Chercher des passages de texte dans les manuels (explications, définitions, procédures).
            Écris la requête en anglais : les manuels sont en anglais."""
            resultats = rechercher(requete, k=4, type_="texte", source=self.source)
            self.sources += resultats
            return _contexte(resultats)

        @tool
        def chercher_tableaux(requete: str) -> str:
            """Chercher dans les tableaux des manuels (valeurs chiffrées, scores, paramètres, comparaisons).
            Écris la requête en anglais."""
            resultats = rechercher(requete, k=2, type_="tableau", source=self.source)
            self.sources += resultats
            return _contexte(resultats)

        @tool
        def chercher_figures(requete: str) -> str:
            """Chercher les figures et schémas des manuels (architecture, diagrammes) et leur description.
            Écris la requête en anglais."""
            resultats = rechercher(requete, k=2, type_="image", source=self.source)
            vues = {r["chemin_image"] for r in resultats}
            resultats += [f | {"texte": f["legende"], "type": "image"}
                          for f in figures_par_texte(requete, k=1, source=self.source) if f["chemin_image"] not in vues]
            self.sources += resultats
            self.figures += [r for r in resultats if r.get("chemin_image")]
            return _contexte(resultats)

        self.agent = create_agent(
            model=modeles.llm(),
            tools=[chercher_passages, chercher_tableaux, chercher_figures],
            system_prompt=CONSIGNE + (
                " Utilise toujours au moins un outil avant de répondre : chercher_passages pour les explications, "
                "chercher_tableaux pour les chiffres, chercher_figures pour les schémas. "
                "Pour une question composée, fais une recherche par partie."
            ),
            checkpointer=InMemorySaver(),
        )

    def demander(self, question, thread_id="session", chemin_photo=None, source=None):
        """Poser une question (éventuellement avec une photo), dans un manuel (source) ou dans tous (None).
        Renvoie réponse, sources, citations, figures, outils, durée."""
        debut = time.time()
        self.sources, self.figures, self.source = [], [], source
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
        return {"reponse": messages[-1].content, "sources": sources, "citations": citations(sources),
                "figures": figures, "outils": outils, "duree": round(time.time() - debut, 1)}
