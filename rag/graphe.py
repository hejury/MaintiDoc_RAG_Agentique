"""Workflow LangGraph de MaintiDoc (étape 3, livrables L3.1, L3.3, L3.4). Documentation : docs/workflow.md.

  verifier_acces → analyser_demande → rechercher_sources → consulter_historique → verifier_preuves → repondre
  → preparer_ticket → attendre_approbation (interrupt) → creer_ticket

- L'agent LangChain et l'analyse de photo existants (rag/agent.py, rag/photo.py) sont appelés tels quels par
  l'étape « rechercher_sources » (AgentMaintiDoc.demander) : ils ne sont pas réécrits.
- Transitions décidées par le code : une question documentaire simple n'appelle pas MCP ; une photo seule ne crée
  pas de brouillon ; un brouillon seulement si l'utilisateur le demande.
- Équipement : « POMPE-001 » est relié à son modèle (PMP301) et donc à son manuel par l'annuaire des équipements
  (lecture seule, même filtre d'accès que le serveur MCP). Modèle seul et plusieurs équipements : le code demande
  lequel. Aucun identifiant n'est jamais inventé.
- Client MCP (rag/client_mcp.py) : jeton de l'utilisateur connecté, passé dans le CONTEXTE d'exécution (jamais dans
  l'état enregistré). Serveur arrêté : réponse des manuels et « historique indisponible ».
- Brouillon de ticket construit par le code à partir des faits vérifiés ; un ticket ouvert semblable est signalé au
  lieu d'un doublon ; le brouillon attend l'approbation (interrupt). Rien n'est écrit dans les tickets avant.
- Limites appliquées par le code : 3 appels MCP, 6 appels au modèle, 12 étapes ; durée mesurée et comparée à 60 s.
- État durable dans PostgreSQL (schéma « graphe ») : un brouillon en attente survit au redémarrage de l'API ; il
  n'est lu que pour son auteur. Aucun jeton ni secret dans l'état.
- Le texte des manuels, des photos et des réponses MCP est une donnée : les réponses MCP ne sont jamais données au
  modèle ; elles sont affichées échappées et citées dans le brouillon.
"""
import hashlib
import json
import operator
import threading
import os
import re
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

from rag.acces import PROFILS, visible
from rag.client_mcp import ClientMCP, LimiteMcp, McpIndisponible, McpRefus
from rag.limites import LIMITE_MODELE, LimiteModele, compter_appels

LIMITE_MCP = 3
LIMITE_ETAPES = 12
LIMITE_DUREE_S = 60.0
SANS_PROFIL = "Connectez-vous : sans profil, aucun document n'est accessible."
EQUIPEMENT = re.compile(r"\b(MOTEUR|POMPE)-(\d{3})\b", re.IGNORECASE)
MODELE = re.compile(r"\b((?:MTR|PMP)\d{3})\b", re.IGNORECASE)
VEUT_TICKET = re.compile(
    r"\b(?:pr[ée]par|cr[ée]|ouvr|r[ée]dig|fai|[ée]tabli|propos|d[ée]clar)\w*(?:[\s-]+(?:moi|nous))?\s+(?:un|une|le|la)\s+"
    r"(?:brouillon\s+de\s+)?(?:ticket|demande\s+d'intervention|bon\s+de\s+travail)", re.IGNORECASE)
VEUT_HISTORIQUE = re.compile(
    r"historique|interventions?|d[ée]j[àa]\s+(?:[ée]t[ée]\s+)?(?:fait|r[ée]par|chang|remplac)|"
    r"derni[èe]r\w*\s+(?:entretien|r[ée]paration|maintenance|visite)", re.IGNORECASE)
VEUT_TICKETS_OUVERTS = re.compile(r"tickets?\s+(?:d[ée]j[àa]\s+)?(?:ouverts?|en\s+cours)", re.IGNORECASE)
MOTS_VIDES = set("avec dans pour sans plus moins tres sur sous une des les aux est sont the and from with this".split())


# ---------- État (enregistré dans PostgreSQL) et contexte (jamais enregistré) ----------
class Etat(TypedDict, total=False):
    auteur: str
    profil: str
    conversation: str
    question: str
    photo: bool
    source: str | None
    demande: dict
    equipement: dict | None
    clarification: dict | None
    resultat: dict
    historique: dict
    preuves: dict
    brouillon: dict | None
    doublon: dict | None
    note_ticket: str | None
    decision: str | None
    ticket: dict | None
    approbation: dict | None            # clé (approval_id), empreinte approuvée, statut ; jamais le jeton
    etapes: Annotated[list[str], operator.add]


@dataclass
class Contexte:
    """Objets de la demande en cours, jamais enregistrés : l'agent, le jeton de l'utilisateur (pour MCP), la photo."""
    agent: Any = None
    jeton: str | None = field(default=None, repr=False)
    chemin_photo: Any = None
    client: ClientMCP | None = field(default=None, repr=False)
    annuaire: Any = None
    jeton_approbation: str | None = field(default=None, repr=False)     # tâche suivante : fourni par l'API


# ---------- Aides ----------
def _donnee(valeur):
    """Copie JSON (l'état enregistré ne garde que des types simples)."""
    return json.loads(json.dumps(valeur, ensure_ascii=False, default=str))


def _sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFD", texte or "") if unicodedata.category(c) != "Mn").lower()


def _mots(texte):
    return {m for m in re.findall(r"[a-z0-9]{3,}", _sans_accents(texte)) if m not in MOTS_VIDES}


def _resultat_simple(reponse, type_, choix):
    return {"reponse": reponse, "sources": [], "citations": [], "figures": [], "type": type_, "choix": choix,
            "extrait_direct": False, "valeurs_non_verifiees": [], "avertissement": "", "figures_incertaines": False}


def analyser(question, photo=False):
    """Ce que demande l'utilisateur, lu par le code (jamais par le modèle)."""
    equipements = list(dict.fromkeys(f"{a.upper()}-{b}" for a, b in EQUIPEMENT.findall(question or "")))
    modeles = list(dict.fromkeys(m.upper() for m in MODELE.findall(question or "")))
    veut_ticket = bool(VEUT_TICKET.search(question or ""))
    veut_historique = bool(VEUT_HISTORIQUE.search(question or ""))
    veut_tickets_ouverts = bool(VEUT_TICKETS_OUVERTS.search(question or ""))
    # partie documentaire : les phrases qui ne sont pas seulement une demande d'historique ou de ticket
    phrases = [p.strip() for p in re.split(r"(?<=[.?!;])\s+", (question or "").strip()) if p.strip()]
    documentaire = [VEUT_TICKET.sub("", p).strip(" ,:;") if VEUT_TICKET.search(p) else p for p in phrases if not ((VEUT_TICKET.search(p) or VEUT_HISTORIQUE.search(p)
                                                or VEUT_TICKETS_OUVERTS.search(p)) and len(_mots(p) - _mots(
        " ".join(equipements) + " consulte consultez dernieres derniers interventions prepare preparez ticket "
        "historique tickets ouverts quelles quels sont")) <= 1)]
    return {"equipements": equipements, "modeles": modeles, "veut_ticket": veut_ticket,
            "veut_historique": veut_historique or veut_ticket, "veut_tickets_ouverts": veut_tickets_ouverts or veut_ticket,
            "question_documentaire": " ".join(documentaire), "photo": bool(photo)}


# ---------- Étapes ----------
def verifier_acces(etat: Etat, runtime: Runtime[Contexte]):
    if etat.get("profil") not in PROFILS or not etat.get("auteur"):
        return {"resultat": _resultat_simple(SANS_PROFIL, "sans profil", "graphe : sans profil"),
                "etapes": ["verifier_acces"]}
    return {"etapes": ["verifier_acces"]}


def analyser_demande(etat: Etat, runtime: Runtime[Contexte]):
    demande = analyser(etat["question"], etat.get("photo"))
    profil, annuaire = etat["profil"], runtime.context.annuaire
    besoin = demande["veut_historique"] or demande["veut_ticket"] or demande["veut_tickets_ouverts"]
    equipement, clarification = None, None
    try:
        if len(demande["equipements"]) > 1:
            clarification = {"type": "ambigu", "texte": "Votre demande cite plusieurs équipements ("
                             + ", ".join(demande["equipements"]) + "). Lequel concerne-t-elle ?"}
        elif demande["equipements"]:
            trouves = annuaire.annuaire(profil, equipment_id=demande["equipements"][0]) if annuaire else []
            if trouves:
                equipement = {**trouves[0], "deduit_du_modele": False}
            else:                                   # inexistant ou interdit : la même réponse
                clarification = {"type": "introuvable", "texte": f"Je ne trouve pas l'équipement "
                                 f"{demande['equipements'][0]} parmi ceux accessibles avec votre compte."}
        elif len(demande["modeles"]) == 1 and besoin and annuaire:
            trouves = annuaire.annuaire(profil, modele=demande["modeles"][0])
            if len(trouves) == 1:
                equipement = {**trouves[0], "deduit_du_modele": True}
            elif len(trouves) > 1:
                clarification = {"type": "ambigu", "texte": f"Plusieurs équipements correspondent au modèle "
                                 f"{demande['modeles'][0]} : " + ", ".join(t["equipment_id"] for t in trouves)
                                 + ". Lequel est concerné ?"}
        if besoin and equipement is None and clarification is None:
            clarification = {"type": "ambigu", "texte": "Pour l'historique ou un ticket, j'ai besoin de "
                             "l'équipement. Quel est son identifiant (MOTEUR-… ou POMPE-…) ?"}
    except Exception:                               # annuaire indisponible : pas d'identifiant deviné
        if besoin:
            clarification = {"type": "indisponible", "texte": "L'annuaire des équipements est indisponible : "
                             "je ne peux pas relier votre demande à un équipement."}
    source = etat.get("source")
    if equipement and not source and visible(profil, f"{equipement['document_id']}.pdf"):
        source = f"{equipement['document_id']}.pdf"
    return {"demande": demande, "equipement": equipement, "clarification": clarification, "source": source,
            "etapes": ["analyser_demande"]}


def rechercher_sources(etat: Etat, runtime: Runtime[Contexte]):
    """L'agent existant (et l'analyse de photo) répond à la partie documentaire, avec le manuel de l'équipement."""
    ctx, demande = runtime.context, etat["demande"]
    question = demande["question_documentaire"] or etat["question"]
    fil = f"{etat['auteur']}:{etat['conversation']}"
    try:
        r = ctx.agent.demander(question, fil, chemin_photo=ctx.chemin_photo, source=etat.get("source"),
                               profil=etat["profil"])
    except LimiteModele:
        r = _resultat_simple(f"Limite de {LIMITE_MODELE} appels au modèle atteinte pour cette demande : la réponse "
                             "n'a pas pu être rédigée.", "limite", "graphe : limite des appels au modèle")
    r, eq = _donnee(r), etat.get("equipement")
    if eq and (r.get("photo") or {}).get("observations"):   # l'équipement est nommé par son identifiant
        r["photo"]["observations"] = [f"Équipement nommé : {eq['equipment_id']} ({eq['modele']})."
                                      if o == "Aucun équipement nommé." else o for o in r["photo"]["observations"]]
    return {"resultat": r, "etapes": ["rechercher_sources"]}


def consulter_historique(etat: Etat, runtime: Runtime[Contexte]):
    """Appels MCP décidés par le code, avec l'identité de l'utilisateur (jeton du contexte)."""
    client, demande, eq = runtime.context.client, etat["demande"], etat["equipement"]["equipment_id"]
    historique = {"equipment_id": eq, "statut": "ok", "interventions": [], "tickets_ouverts": None, "message": ""}
    try:
        if demande["veut_historique"]:
            h = client.appeler("get_equipment_history", equipment_id=eq)
            historique["interventions"] = h.get("interventions", [])[:5]
            historique["equipement"] = h.get("equipement", {})
        if demande["veut_tickets_ouverts"]:
            historique["tickets_ouverts"] = client.appeler("get_open_tickets", equipment_id=eq).get("tickets", [])
    except McpIndisponible:
        historique.update(statut="indisponible", message="Historique indisponible : le serveur de maintenance ne "
                                                         "répond pas. La réponse vient des manuels seulement.")
    except McpRefus as refus:
        historique.update(statut="refus", message=str(refus))
    except LimiteMcp:
        historique.update(statut="limite", message=f"Limite de {LIMITE_MCP} appels MCP atteinte.")
    return {"historique": _donnee(historique), "etapes": ["consulter_historique"]}


def verifier_preuves(etat: Etat, runtime: Runtime[Contexte]):
    """Faits vérifiés : extraits du manuel effectivement cités (avec page), observations, historique lu."""
    from rag.documents import sans_contexte
    from rag.recherche import citation
    from rag.sortie import citations_du_texte
    r = etat.get("resultat") or {}
    manuel, observations = [], []
    photo = r.get("photo") or {}
    if photo.get("status") == "answered":
        for source, ligne in photo.get("citations", []):
            manuel.append({"citation": citation(source), "extrait": ligne})
        observations = [o for o in photo.get("observations", []) if not o.startswith(("Question écrite",
                                                                                       "Équipement nommé"))]
    elif r.get("sources") and r.get("type") not in ("hors sujet", "ambigu", "versions", "limite"):
        cites = citations_du_texte(r.get("reponse", ""), r["sources"]) or r["sources"][:1]
        for s in cites[:2]:
            extrait = " ".join(sans_contexte(s.get("texte", "")).split())
            manuel.append({"citation": citation(s), "extrait": extrait[:240] + (" …" if len(extrait) > 240 else "")})
    h = etat.get("historique") or {}
    return {"preuves": {"manuel": manuel, "observations": observations, "historique_lu": h.get("statut") == "ok",
                        "reponse_sourcee": bool(manuel)},
            "etapes": ["verifier_preuves"]}


def repondre(etat: Etat, runtime: Runtime[Contexte]):
    """Réponse finale ou clarification (pas de nouvel appel au modèle : la rédaction a eu lieu dans l'agent)."""
    if etat.get("resultat") and etat["resultat"].get("type") == "sans profil":
        return {"etapes": ["repondre"]}
    c = etat.get("clarification")
    if c:
        type_ = "ambigu" if c["type"] == "ambigu" else "équipement introuvable"
        return {"resultat": _resultat_simple(c["texte"], type_, f"graphe : {c['type']}"), "etapes": ["repondre"]}
    if (etat.get("demande") or {}).get("veut_ticket") and a_clarifier(etat.get("resultat")):
        return {"note_ticket": "Brouillon non préparé : répondez d'abord à la question ci-dessus, le ticket doit "
                               "reposer sur des faits vérifiés.", "etapes": ["repondre"]}
    if not etat.get("resultat"):                    # historique seul, sans question sur les manuels
        h = etat.get("historique") or {}
        texte = (f"Historique de {h.get('equipment_id')} : {len(h.get('interventions') or [])} dernières "
                 "interventions, ci-dessous." if h.get("statut") == "ok" else h.get("message") or "")
        return {"resultat": _resultat_simple(texte, "historique", "graphe : historique"), "etapes": ["repondre"]}
    return {"etapes": ["repondre"]}


def a_clarifier(r):
    """La partie documentaire attend une précision (photo, voyant, équipement ou version à préciser) ?"""
    r = r or {}
    return (r.get("photo") or {}).get("status") == "needs_clarification" or r.get("type") in ("ambigu", "versions")


def _titre_du_brouillon(etat):
    from rag import photo
    question = etat["question"]
    r = etat.get("resultat") or {}
    couleur, codes = photo._couleur_demandee(question), photo.codes_ecrits(question)
    if not couleur and r.get("photo"):
        vues = [o for o in r["photo"].get("observations", []) if o.startswith("Voyant indiqué") or "allumé" in o]
        couleur = next((c for c in ("vert", "orange", "rouge") if any(c in o for o in vues)), None)
    if couleur:
        etat_voyant = photo._etat_demande(question)
        return f"Voyant {couleur}{' ' + photo.ETAT_FR[etat_voyant.lower()] if etat_voyant else ''}"
    if codes:
        return f"Alarme {codes[0]}"
    documentaire = etat["demande"]["question_documentaire"] or question
    premiere = re.split(r"(?<=[.?!])\s+", documentaire.strip())[0].rstrip(" ?.!")
    return (premiere[:80].rsplit(" ", 1)[0] + " …") if len(premiere) > 80 else (premiere or "Demande d'intervention")


def semblable(titre, tickets):
    """Ticket ouvert dont le titre recouvre celui du brouillon (mêmes mots importants), ou None."""
    mots = _mots(titre)
    for t in tickets or []:
        autres = _mots(t.get("titre", ""))
        if mots and autres and len(mots & autres) / len(mots | autres) >= 0.5:
            return t
    return None


def preparer_ticket(etat: Etat, runtime: Runtime[Contexte]):
    """Brouillon construit par le code à partir des faits vérifiés ; jamais écrit dans les tickets ici."""
    eq, h, preuves = etat["equipement"], etat.get("historique") or {}, etat.get("preuves") or {}
    if h.get("statut") != "ok" or h.get("tickets_ouverts") is None:
        return {"brouillon": None, "note_ticket": "Brouillon non préparé : les tickets ouverts n'ont pas pu être "
                "vérifiés (serveur de maintenance indisponible), un doublon ne peut donc pas être exclu.",
                "etapes": ["preparer_ticket"]}
    titre_court = _titre_du_brouillon(etat)
    double = semblable(titre_court, h["tickets_ouverts"])
    if double:
        return {"brouillon": None, "doublon": {**double, "equipment_id": eq["equipment_id"]}, "note_ticket":
                f"Un ticket ouvert semblable existe déjà : {double['ticket_id']} « {double['titre']} » "
                f"({double['statut']}, créé le {str(double.get('cree_le', ''))[:10]}). Je ne propose pas de doublon.",
                "etapes": ["preparer_ticket"]}
    lignes = [f"Demande de l'utilisateur : « {etat['question'].strip()[:400]} »",
              f"Équipement : {eq['equipment_id']} ({eq['modele']}, {eq.get('site', '')})"
              + (" — déduit du modèle cité, seul équipement correspondant" if eq.get("deduit_du_modele") else "")]
    if preuves.get("observations"):
        lignes.append("Observation : " + " ".join(preuves["observations"])[:300])
    if preuves.get("manuel"):
        lignes += [f"Manuel {m['citation']} : « {m['extrait']} »" for m in preuves["manuel"][:2]]
    else:
        lignes.append("Manuel : aucun extrait vérifié pour cette demande.")
    if h.get("interventions"):
        d = h["interventions"][0]
        lignes.append(f"Dernière intervention ({d['date_intervention']}, {d['type']}) : « {d['resume'][:200]} »")
    lignes.append("Tickets ouverts sur l'équipement : " + (", ".join(
        f"{t['ticket_id']} « {t['titre']} »" for t in h["tickets_ouverts"]) or "aucun") + " (aucun semblable).")
    lignes.append("Brouillon préparé par MaintiDoc à partir des faits ci-dessus ; à valider par l'utilisateur.")
    description = "\n".join(lignes)[:2000]
    brouillon = {"type": "create_ticket", "status": "awaiting_approval", "equipment_id": eq["equipment_id"],
                 "title": f"{titre_court} – {eq['equipment_id']}"[:120], "description": description,
                 "evidence": [m["citation"] for m in preuves.get("manuel", [])], "auteur": etat["auteur"]}
    return {"brouillon": brouillon, "etapes": ["preparer_ticket"]}


def empreinte_brouillon(b):
    """Empreinte du contenu affiché (équipement, titre, description exacts) : l'approbation porte sur elle."""
    contenu = [b.get("equipment_id"), b.get("title"), b.get("description")] if b else None
    return hashlib.sha256(json.dumps(contenu, ensure_ascii=False).encode("utf-8")).hexdigest()


def attendre_approbation(etat: Etat, runtime: Runtime[Contexte]):
    """Pause durable (interrupt) : le brouillon attend la décision de son auteur. Une approbation ne vaut que pour
    l'empreinte du contenu qu'il a vu : si le brouillon a changé, elle est ignorée et la pause reprend."""
    decision = interrupt({"type": "approbation_ticket", "brouillon": etat["brouillon"],
                          "empreinte": empreinte_brouillon(etat["brouillon"])})
    choix = decision.get("decision") if isinstance(decision, dict) else None
    if choix == "approuve" and decision.get("empreinte") != empreinte_brouillon(etat["brouillon"]):
        choix = "perimee"
    return {"decision": choix if choix in ("approuve", "refuse", "perimee") else "refuse",
            "etapes": ["attendre_approbation"]}


def creer_ticket(etat: Etat, runtime: Runtime[Contexte]):
    """Création par MCP avec le jeton d'approbation de l'API (contexte, jamais dans l'état). La clé de
    l'approbation (approval_id) est enregistrée AVANT l'appel : après un serveur arrêté ou une réponse perdue, le
    nouvel essai renvoie la même clé, et le serveur rend le ticket déjà créé au lieu d'un doublon."""
    b, ctx, approbation = etat["brouillon"], runtime.context, dict(etat.get("approbation") or {})
    if not ctx.jeton_approbation:
        return {"ticket": {"statut": "non créé", "raison": "approbation", "message": "Approbation absente."},
                "etapes": ["creer_ticket"]}
    try:
        t = ctx.client.appeler("create_ticket", equipment_id=b["equipment_id"], title=b["title"],
                               description=b["description"], approval_token=ctx.jeton_approbation)
        ticket = {"statut": "créé", "ticket_id": t.get("ticket_id"), "deja_cree": bool(t.get("deja_cree")),
                  "equipment_id": b["equipment_id"]}
        approbation["statut"] = "terminee"
    except McpIndisponible:                          # arrêté, ou réponse perdue : peut-être créé, jamais affirmé
        ticket = {"statut": "incertain", "raison": "indisponible",
                  "message": "Le serveur de maintenance n'a pas confirmé la création."}
        approbation["statut"] = "incertain"
    except McpRefus as refus:
        raison = "acces" if str(refus) == "Équipement introuvable." else "approbation"
        ticket = {"statut": "non créé", "raison": raison, "message": str(refus)}
        approbation["statut"] = "refusee"
    except LimiteMcp:
        ticket = {"statut": "non créé", "raison": "limite", "message": f"Limite de {LIMITE_MCP} appels MCP atteinte."}
        approbation["statut"] = "refusee"
    return {"ticket": ticket, "approbation": approbation, "etapes": ["creer_ticket"]}


# ---------- Transitions (code) ----------
def apres_acces(etat):
    return "repondre" if etat.get("resultat") else "analyser_demande"


def apres_analyse(etat):
    if etat.get("clarification"):
        return "repondre"
    d = etat["demande"]
    if d["question_documentaire"] or d["photo"] or not etat.get("equipement"):
        return "rechercher_sources"
    return "consulter_historique"                       # historique seul : pas de recherche dans les manuels


def apres_recherche(etat):
    d = etat["demande"]
    besoin = d["veut_historique"] or d["veut_ticket"] or d["veut_tickets_ouverts"]
    return "consulter_historique" if besoin and etat.get("equipement") else "verifier_preuves"


def apres_reponse(etat):
    d = etat.get("demande") or {}
    if (etat.get("clarification") or not d.get("veut_ticket") or not etat.get("equipement")
            or a_clarifier(etat.get("resultat"))):
        return END                                      # pas de demande de ticket : pas de brouillon
    return "preparer_ticket"


def apres_brouillon(etat):
    return "attendre_approbation" if etat.get("brouillon") else END


def apres_approbation(etat):
    decision = etat.get("decision")
    if decision == "perimee":
        return "attendre_approbation"              # brouillon changé : nouvelle validation demandée
    return "creer_ticket" if decision == "approuve" else END


def apres_creation(etat):
    """Créé : fin. Non créé ou incertain : le brouillon reste en attente (nouvel essai avec la même clé)."""
    return END if (etat.get("ticket") or {}).get("statut") == "créé" else "attendre_approbation"


def construire(checkpointer=None):
    g = StateGraph(Etat, context_schema=Contexte)
    for nom, etape in [("verifier_acces", verifier_acces), ("analyser_demande", analyser_demande),
                       ("rechercher_sources", rechercher_sources), ("consulter_historique", consulter_historique),
                       ("verifier_preuves", verifier_preuves), ("repondre", repondre),
                       ("preparer_ticket", preparer_ticket), ("attendre_approbation", attendre_approbation),
                       ("creer_ticket", creer_ticket)]:
        g.add_node(nom, etape)
    g.add_edge(START, "verifier_acces")
    g.add_conditional_edges("verifier_acces", apres_acces, ["analyser_demande", "repondre"])
    g.add_conditional_edges("analyser_demande", apres_analyse,
                            ["rechercher_sources", "consulter_historique", "repondre"])
    g.add_conditional_edges("rechercher_sources", apres_recherche, ["consulter_historique", "verifier_preuves"])
    g.add_edge("consulter_historique", "verifier_preuves")
    g.add_edge("verifier_preuves", "repondre")
    g.add_conditional_edges("repondre", apres_reponse, ["preparer_ticket", END])
    g.add_conditional_edges("preparer_ticket", apres_brouillon, ["attendre_approbation", END])
    g.add_conditional_edges("attendre_approbation", apres_approbation,
                            ["creer_ticket", "attendre_approbation", END])
    g.add_conditional_edges("creer_ticket", apres_creation, ["attendre_approbation", END])
    return g.compile(checkpointer=checkpointer)


# ---------- État durable (PostgreSQL) ----------
def checkpointer_postgres(schema=None):
    """PostgresSaver dans un schéma séparé (« graphe » par défaut) de la base du projet."""
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool
    from sqlalchemy import text

    from mcp_maintenance.base import moteur
    from mcp_maintenance.reglages import SCHEMA_VALIDE
    from rag import config
    schema = schema or os.getenv("MAINTIDOC_GRAPHE_SCHEMA", "graphe")
    if not SCHEMA_VALIDE.fullmatch(schema):
        raise ValueError("nom de schéma refusé")
    with moteur().begin() as c:
        c.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
    conninfo = (f"host={config.PG_HOST} port={config.PG_PORT} dbname={config.PG_DB} user={config.PG_USER} "
                f"password={config.PG_PASSWORD} options='-c search_path={schema}'")
    pool = ConnectionPool(conninfo, min_size=1, max_size=4, open=True,
                          kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0})
    saver = PostgresSaver(pool)
    saver.setup()
    return saver


# ---------- Règle 4 : une demande d'historique ou de ticket ne commence pas par « Je ne trouve pas… » ----------
MOTS_DE_DEMANDE = _mots("montre moi donne affiche liste voir quelles quels quel quelle ont deja ete faites faite fait "
                        "derniere dernieres dernier derniers intervention interventions historique ticket tickets "
                        "ouvert ouverts cree creer cree prepare preparer ouvre ouvrir redige etablis propose declare "
                        "consulte consultez sont equipement")


def annoncer_historique(r, final, brouillon):
    """Si la partie « manuels » n'a rien trouvé alors que l'historique, les tickets ouverts ou le brouillon ont été
    obtenus (ou leur échec expliqué), la réponse commence par ce qui a été fait ; « rien dans les manuels » n'est
    ajouté que si la demande contenait vraiment une question sur les manuels (plus que « montre-moi », « crée »)."""
    from rag.agent import PHRASE_VIDE
    h, demande = final.get("historique") or {}, final.get("demande") or {}
    if not h or (r.get("reponse") or "").strip() != PHRASE_VIDE:
        return r
    eq = h.get("equipment_id")
    phrases = []
    if h.get("statut") != "ok":
        phrases.append(h.get("message") or "Historique indisponible.")
    else:
        if demande.get("veut_historique") and not demande.get("veut_ticket"):
            phrases.append(f"Historique de {eq} : {len(h.get('interventions') or [])} dernières interventions, "
                           "ci-dessous.")
        if h.get("tickets_ouverts") is not None and not demande.get("veut_ticket"):
            ouverts = h["tickets_ouverts"]
            phrases.append(f"Tickets ouverts sur {eq} : " + (", ".join(t["ticket_id"] for t in ouverts) or "aucun") + ".")
    if brouillon:
        phrases.append(f"Brouillon de ticket préparé pour {eq} : vérifiez-le, puis approuvez-le ou refusez-le.")
    elif final.get("note_ticket"):
        phrases.append(final["note_ticket"])
    reste = _mots(demande.get("question_documentaire") or "") - MOTS_DE_DEMANDE - _mots(eq or "")
    if len(reste) >= 2:
        phrases.append(f"Partie documentaire : aucun extrait des manuels ne répond à « "
                       f"{demande['question_documentaire'].strip()} ».")
    if not phrases:
        return r
    return {**r, "reponse": "\n\n".join(phrases), "type": "historique",
            "choix": f"{r.get('choix', '')} ; historique annoncé (manuels sans résultat)".lstrip(" ;")}


# ---------- Exécution ----------
class Workflow:
    """Graphe compilé avec son état durable. Une demande = un fil (thread) « auteur::conversation::demande »."""

    def __init__(self, checkpointer, annuaire=None, url_mcp=None):
        self.checkpointer, self.graphe = checkpointer, construire(checkpointer)
        self.url_mcp = url_mcp
        self._verrous, self._verrous_lock = {}, threading.Lock()
        if annuaire is None:
            from mcp_maintenance.base import Base
            annuaire = Base(os.getenv("MAINTIDOC_MCP_SCHEMA", "maintenance"))
        self.annuaire = annuaire

    def demander(self, question, auteur, profil, conversation, agent, jeton=None, chemin_photo=None, source=None):
        """Résultat au format de l'API, avec « historique », « brouillon », « graphe » (étapes, limites, durée)."""
        debut = time.monotonic()
        demande_id = uuid.uuid4().hex
        config = {"configurable": {"thread_id": f"{auteur}::{conversation}::{demande_id}"},
                  "metadata": {"auteur": auteur, "conversation": str(conversation), "demande_id": demande_id},
                  "recursion_limit": LIMITE_ETAPES}
        client = ClientMCP(jeton, url=self.url_mcp, limite=LIMITE_MCP)
        contexte = Contexte(agent=agent, jeton=jeton, chemin_photo=chemin_photo, client=client, annuaire=self.annuaire)
        etat = {"auteur": auteur, "profil": profil, "conversation": str(conversation), "question": question,
                "photo": chemin_photo is not None, "source": source, "etapes": []}
        with compter_appels(LIMITE_MODELE) as compteur:
            final = self.graphe.invoke(etat, config, context=contexte)
        return self._resultat(final, demande_id, time.monotonic() - debut, compteur.appels, client.appels)

    def _resultat(self, final, demande_id, duree, appels_modele, appels_mcp):
        r = dict(final.get("resultat") or {})
        attente = bool(final.get("__interrupt__"))
        brouillon = final.get("brouillon") if attente else None
        r = annoncer_historique(r, final, brouillon)
        r.update({"historique": final.get("historique"), "brouillon": brouillon, "note_ticket": final.get("note_ticket"),
                  "doublon": final.get("doublon"), "equipement": final.get("equipement"), "demande_id": demande_id,
                  "graphe": {"etapes": final.get("etapes", []), "appels_modele": appels_modele,
                             "limite_modele": LIMITE_MODELE, "appels_mcp": [list(a) for a in appels_mcp],
                             "limite_mcp": LIMITE_MCP, "limite_etapes": LIMITE_ETAPES, "duree_s": round(duree, 1),
                             "limite_duree_s": LIMITE_DUREE_S, "duree_depassee": duree > LIMITE_DUREE_S}})
        r["duree"] = round(duree, 1)
        return r

    # ---------- Brouillons : lecture, modification, approbation, refus (seul l'auteur) ----------
    def _fil(self, auteur, demande_id):
        """Fil du brouillon de CET auteur, ou None (autre utilisateur ou inexistant : la même réponse)."""
        if not isinstance(demande_id, str) or not re.fullmatch(r"[0-9a-f]{32}", demande_id):
            return None
        for c in self.checkpointer.list(None, filter={"auteur": auteur, "demande_id": demande_id}, limit=1):
            fil = c.config["configurable"]["thread_id"]
            if fil.startswith(f"{auteur}::") and fil.endswith(f"::{demande_id}"):
                return fil
        return None

    def _verrou(self, fil):
        with self._verrous_lock:
            return self._verrous.setdefault(fil, threading.Lock())

    @staticmethod
    def _statut(etat):
        v = etat.values
        if (v.get("ticket") or {}).get("statut") == "créé":
            return "cree"
        if "attendre_approbation" in (etat.next or ()) and v.get("brouillon"):
            return "en_attente"
        return "refuse" if v.get("decision") == "refuse" else "clos"

    def _vue(self, fil):
        etat = self.graphe.get_state({"configurable": {"thread_id": fil}})
        v = etat.values
        if not v.get("brouillon"):
            return None
        approbation = v.get("approbation") or {}
        return {"demande_id": fil.rsplit("::", 1)[-1], "conversation": v.get("conversation"),
                "question": v.get("question"), "statut": self._statut(etat), "brouillon": v["brouillon"],
                "empreinte": empreinte_brouillon(v["brouillon"]), "ticket": v.get("ticket"),
                "creation_non_confirmee": approbation.get("statut") in ("en_cours", "incertain")}

    def brouillon(self, auteur, demande_id):
        fil = self._fil(auteur, demande_id)
        return self._vue(fil) if fil else None

    def brouillons_en_attente(self, auteur):
        """Brouillons en attente d'approbation de CET auteur (lus dans l'état durable, après un redémarrage aussi)."""
        fils = []
        for c in self.checkpointer.list(None, filter={"auteur": auteur}):
            fil = c.config["configurable"]["thread_id"]
            if fil.startswith(f"{auteur}::") and fil not in fils:
                fils.append(fil)
        vues = [self._vue(fil) for fil in fils]
        return [v for v in vues if v and v["statut"] == "en_attente"]

    def _ouvrir(self, auteur, demande_id, empreinte=None):
        """(fil, vue) d'un brouillon en attente de cet auteur ; sinon BrouillonIntrouvable ou BrouillonConflit."""
        fil = self._fil(auteur, demande_id)
        vue = self._vue(fil) if fil else None
        if vue is None:
            raise BrouillonIntrouvable()
        if vue["statut"] != "en_attente":
            raise BrouillonConflit(MESSAGES_STATUT[vue["statut"]], vue)
        if empreinte is not None and empreinte != vue["empreinte"]:
            raise BrouillonConflit("Le brouillon a changé depuis son affichage : vérifiez le nouveau contenu et "
                                   "validez de nouveau.", vue)
        return fil, vue

    def modifier(self, auteur, demande_id, empreinte, titre, description):
        """Nouveau titre et nouvelle description : toute approbation précédente est annulée."""
        from rag.sortie import BrouillonTicket
        fil = self._fil(auteur, demande_id) or ""
        with self._verrou(fil):
            fil, vue = self._ouvrir(auteur, demande_id, empreinte)
            if vue["creation_non_confirmee"]:
                raise BrouillonConflit(NON_CONFIRMEE, vue)
            titre, description = texte_saisi(titre), texte_saisi(description)
            nouveau = {**vue["brouillon"], "title": titre, "description": description}
            BrouillonTicket(demande_id=demande_id, equipment_id=nouveau["equipment_id"], title=titre,
                            description=description)                   # mêmes limites que le serveur MCP
            self.graphe.update_state({"configurable": {"thread_id": fil}},
                                     {"brouillon": nouveau, "approbation": None, "decision": None, "ticket": None},
                                     as_node="preparer_ticket")
            return self._vue(fil)

    def refuser(self, auteur, demande_id):
        """Aucun ticket ; le brouillon est clos."""
        fil = self._fil(auteur, demande_id) or ""
        with self._verrou(fil):
            fil, vue = self._ouvrir(auteur, demande_id)
            if vue["creation_non_confirmee"]:
                raise BrouillonConflit(NON_CONFIRMEE, vue)
            self.graphe.invoke(Command(resume={"decision": "refuse"}),
                               {"configurable": {"thread_id": fil}, "recursion_limit": LIMITE_ETAPES},
                               context=Contexte(annuaire=self.annuaire))
            return self._vue(fil)

    def approuver(self, auteur, profil, demande_id, empreinte, jeton, fabriquer_jeton):
        """Approbation de l'auteur pour le contenu d'empreinte donnée. fabriquer_jeton(cle, brouillon) : jeton
        d'approbation créé par l'API (secret côté API), passé au graphe dans le contexte seulement. Un brouillon
        déjà transformé en ticket renvoie ce ticket (double clic, deux onglets) : jamais un second ticket."""
        fil = self._fil(auteur, demande_id) or ""
        with self._verrou(fil):
            vue = self._vue(fil) if fil else None
            if vue is not None and vue["statut"] == "cree":
                return {**vue, "deja_traite": True}
            fil, vue = self._ouvrir(auteur, demande_id, empreinte)
            b = vue["brouillon"]
            if not self.annuaire.annuaire(profil, equipment_id=b["equipment_id"]):
                raise AccesRetire()                     # droits retirés depuis la préparation du brouillon
            etat = self.graphe.get_state({"configurable": {"thread_id": fil}}).values
            precedente = etat.get("approbation") or {}
            cle = precedente.get("cle") if precedente.get("empreinte") == empreinte else None
            cle = cle or uuid.uuid4().hex               # même contenu : même clé (nouvel essai sans doublon)
            config = {"configurable": {"thread_id": fil}, "recursion_limit": LIMITE_ETAPES}
            self.graphe.update_state(config, {"approbation": {"cle": cle, "empreinte": empreinte,
                                                              "statut": "en_cours"}},
                                     as_node="preparer_ticket")    # clé enregistrée AVANT l'appel MCP
            contexte = Contexte(jeton=jeton, client=ClientMCP(jeton, url=self.url_mcp, limite=LIMITE_MCP),
                                annuaire=self.annuaire, jeton_approbation=fabriquer_jeton(cle, b))
            self.graphe.invoke(Command(resume={"decision": "approuve", "empreinte": empreinte}), config,
                               context=contexte)
            return {**self._vue(fil), "deja_traite": False}


class BrouillonIntrouvable(Exception):
    """Inexistant ou d'un autre utilisateur : la même réponse."""


class BrouillonConflit(Exception):
    def __init__(self, message, vue=None):
        super().__init__(message)
        self.vue = vue


class AccesRetire(Exception):
    """L'utilisateur n'a plus accès à l'équipement du brouillon."""


NON_CONFIRMEE = ("Une création de ticket n'a pas été confirmée par le serveur de maintenance : approuvez de nouveau "
                 "pour vérifier son résultat (même clé, aucun doublon) avant de modifier ou refuser.")
MESSAGES_STATUT = {"cree": "Ce brouillon a déjà donné un ticket.", "refuse": "Ce brouillon a été refusé.",
                   "clos": "Ce brouillon est clos."}


def texte_saisi(texte):
    """Texte saisi dans l'interface : fins de ligne normalisées (\\r\\n → \\n), rien d'autre de modifié."""
    texte = (texte or "").replace("\r\n", "\n").replace("\r", "\n")
    if any(unicodedata.category(c) == "Cc" and c not in "\n\t" for c in texte):
        raise ValueError("caractères de contrôle refusés")
    return texte
