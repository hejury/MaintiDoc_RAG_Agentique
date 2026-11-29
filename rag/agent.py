"""Étape 4 — Question-réponse.

1. repondre_rag() : pipeline RAG classique (recherche puis génération), pour comparer.
2. Agent LangChain : le RAG devient des outils ; l'agent choisit quoi chercher (passages, tableaux,
   figures), peut chercher plusieurs fois, garde l'historique (mémoire) et cite les pages.
"""
import time

from langchain.agents import create_agent
from langchain.messages import HumanMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from rag import modeles
from rag.recherche import figures_par_photo, figures_par_texte, rechercher

CONSIGNE = (
    "Tu es MaintiDoc, un assistant documentaire technique. Réponds en français, de façon précise, "
    "uniquement à partir des extraits fournis. Cite la page de chaque information sous la forme [p. N]. "
    "Si l'information n'est pas dans les extraits, réponds « Je ne trouve pas cette information dans le document »."
)


def _contexte(resultats, taille_max=1200):
    """Extraits numérotés par page, coupés pour ne pas dépasser le contexte du modèle."""
    return "\n\n".join(f"[p. {r['page']}] ({r['type']}) {r['texte'][:taille_max]}" for r in resultats)


def requete_anglaise(question):
    """Le document est en anglais : on traduit la question pour une recherche plus précise."""
    return modeles.llm().invoke(
        "Traduis cette question en anglais pour une recherche dans un article scientifique. "
        f"Donne uniquement la traduction.\nQuestion : {question}").content.strip()


MOTS_VISUELS = ("schéma", "schema", "figure", "diagramme", "image", "montre", "photo", "illustration")


def _figures(resultats, requete, question):
    """Figures à afficher : celles retrouvées dans les sources, sinon la plus proche avec CLIP
    si la question demande quelque chose de visuel."""
    figures = {r["chemin_image"]: r for r in resultats if r.get("chemin_image")}
    if not figures and any(mot in question.lower() for mot in MOTS_VISUELS):
        figures = {f["chemin_image"]: f for f in figures_par_texte(requete, k=1)}
    return list(figures.values())


# ---------- 1. RAG classique ----------
def repondre_rag(question, k=4, prioritaires=None):
    """prioritaires : extraits à placer en tête du contexte (par exemple la figure reconnue sur une photo)."""
    debut = time.time()
    requete = requete_anglaise(question)
    prioritaires = prioritaires or []
    resultats = prioritaires + rechercher(requete, k=k - len(prioritaires))
    prompt = f"{CONSIGNE}\n\nExtraits :\n{_contexte(resultats)}\n\nQuestion : {question}"
    reponse = modeles.llm().invoke(prompt).content
    return {"reponse": reponse, "sources": resultats, "figures": _figures(resultats, requete, question),
            "duree": round(time.time() - debut, 1)}


# ---------- 2. RAG agentique ----------
class AgentMaintiDoc:
    def __init__(self):
        self.sources, self.figures = [], []

        @tool
        def chercher_passages(requete: str) -> str:
            """Chercher des passages de texte dans le document (explications, définitions, procédures).
            Écris la requête en anglais : le document est en anglais."""
            resultats = rechercher(requete, k=4, type_="texte")
            self.sources += resultats
            return _contexte(resultats)

        @tool
        def chercher_tableaux(requete: str) -> str:
            """Chercher dans les tableaux du document (valeurs chiffrées, scores, paramètres, comparaisons).
            Écris la requête en anglais."""
            resultats = rechercher(requete, k=2, type_="tableau")
            self.sources += resultats
            return _contexte(resultats)

        @tool
        def chercher_figures(requete: str) -> str:
            """Chercher les figures et schémas du document (architecture, diagrammes) et leur description.
            Écris la requête en anglais."""
            resultats = rechercher(requete, k=2, type_="image")
            vues = {r["chemin_image"] for r in resultats}
            resultats += [f | {"texte": f["legende"], "type": "image"}
                          for f in figures_par_texte(requete, k=1) if f["chemin_image"] not in vues]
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

    def demander(self, question, thread_id="session", chemin_photo=None):
        """Poser une question (éventuellement avec une photo). Renvoie réponse, sources, figures, outils, durée."""
        debut = time.time()
        self.sources, self.figures = [], []
        photo_reconnue = []
        if chemin_photo:                                   # question multimodale : la photo est comparée aux figures
            proches = figures_par_photo(chemin_photo, k=1)
            self.figures += proches
            photo_reconnue = [f | {"type": "image", "texte": f"{f['legende']}\n{f.get('description', '')}"}
                              for f in proches]
            question += "\n(Photo jointe : elle correspond à " + ", ".join(
                f"« {f['legende']} » [p. {f['page']}]" for f in proches) + ". Réponds à propos de cette figure.)"

        resultat = self.agent.invoke({"messages": [HumanMessage(question)]},
                                     config={"configurable": {"thread_id": thread_id}})
        messages = resultat["messages"]
        dernier_humain = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
        outils = [f"{a['name']}({a['args'].get('requete', '')})"
                  for m in messages[dernier_humain:] for a in getattr(m, "tool_calls", [])]

        if not outils:                                     # repli : le petit modèle n'a appelé aucun outil
            secours = repondre_rag(question, prioritaires=photo_reconnue)
            figures = list({f["chemin_image"]: f for f in self.figures + secours["figures"]}.values())
            return {**secours, "figures": figures, "outils": ["repli : RAG classique"],
                    "duree": round(time.time() - debut, 1)}

        figures = list({f["chemin_image"]: f for f in self.figures}.values())
        return {"reponse": messages[-1].content, "sources": photo_reconnue + self.sources, "figures": figures,
                "outils": outils, "duree": round(time.time() - debut, 1)}
