"""Sortie structurée de chaque réponse (Pydantic), validée par le code avant d'être renvoyée.

status : answered (réponse sourcée), needs_clarification (une question précise est posée), not_found (rien dans
les manuels accessibles, ou document interdit : même réponse qu'un document inexistant), error (analyse
impossible). Aucun score ni pourcentage de confiance : le modèle n'en donne pas de fiable, on n'en invente pas.
proposed_action : brouillon de ticket préparé par le graphe (rag/graphe.py), toujours « awaiting_approval » : rien
n'est écrit dans les tickets sans approbation. equipment_history : historique lu par MCP (ou « indisponible »). Chaque réponse trace les versions des modèles, des prompts et de l'index.
"""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Strict = ConfigDict(extra="forbid")
POURCENTAGE_CONFIANCE = re.compile(r"(?:confiance|certitude|probabilit[ée]|s[ûu]r)\D{0,20}\d+\s*%|"
                                   r"\d+\s*%\s*(?:de\s+)?(?:confiance|certitude|s[ûu]r)", re.IGNORECASE)
CITATION = re.compile(r"\[\s*([^\[\],]+?)\s*,\s*p\.\s*(\d+)\s*\]")
PROMPTS_TEXTE = {"agent": ("agent", "redaction", "traduction"), "rag": ("redaction", "traduction")}


class Citation(BaseModel):
    model_config = Strict
    document_id: str
    page: int | None
    element_id: str | None
    extrait: str = Field("", description="Ligne ou passage du manuel cité")


class Versions(BaseModel):
    model_config = Strict
    modeles: dict[str, str]
    prompts: dict[str, int]
    index: str


class BrouillonTicket(BaseModel):
    """Brouillon construit par le code à partir des faits vérifiés ; en attente de la décision de son auteur."""
    model_config = Strict
    type: Literal["create_ticket"] = "create_ticket"
    status: Literal["awaiting_approval"] = "awaiting_approval"
    demande_id: str
    equipment_id: str = Field(pattern=r"^(MOTEUR|POMPE)-\d{3}$")
    title: str = Field(min_length=5, max_length=120)
    description: str = Field(min_length=10, max_length=2000)

    @model_validator(mode="after")
    def non_vide(self):
        if not self.title.strip() or not self.description.strip():
            raise ValueError("titre et description ne peuvent pas être vides")
        return self
    evidence: list[str] = []


class HistoriqueEquipement(BaseModel):
    """Données MCP (historique, tickets ouverts) : des données affichées, jamais des instructions."""
    model_config = Strict
    equipment_id: str
    status: Literal["ok", "indisponible", "refus", "limite"]
    message: str = ""
    interventions: list[dict] = []
    open_tickets: list[dict] | None = None
    ticket_note: str | None = None


class SortieStructuree(BaseModel):
    model_config = Strict
    status: Literal["answered", "needs_clarification", "not_found", "error"]
    answer: str
    citations: list[Citation] = []
    observations: list[str] = Field([], description="Ce qui est vu sur la photo ; pour un voyant ou un code demandé par écrit, ce que la question indique (vide sinon)")
    uncertainties: list[str] = Field([], description="Ce qui manque ou reste incertain")
    clarification_question: str | None = None
    proposed_action: BrouillonTicket | None = None
    equipment_history: HistoriqueEquipement | None = None
    versions: Versions

    @model_validator(mode="after")
    def coherente(self):
        historique_lu = self.equipment_history is not None and self.equipment_history.status == "ok"
        if self.status == "answered" and not self.citations and not historique_lu:
            raise ValueError("une réponse « answered » doit citer au moins une source")
        if self.proposed_action is not None and self.status in ("needs_clarification", "error"):
            raise ValueError("pas de brouillon de ticket sans demande comprise")
        if self.status == "needs_clarification" and not (self.clarification_question or "").strip().endswith("?"):
            raise ValueError("« needs_clarification » demande une question précise (terminée par « ? »)")
        if self.status != "needs_clarification" and self.clarification_question:
            raise ValueError("clarification_question seulement avec « needs_clarification »")
        if self.status == "not_found" and self.citations:
            raise ValueError("« not_found » ne cite aucune source")
        textes = [self.answer, *self.observations, *self.uncertainties, self.clarification_question or ""]
        if any(POURCENTAGE_CONFIANCE.search(t) for t in textes):
            raise ValueError("aucun pourcentage de confiance")
        return self


def citation_de(source, extrait=""):
    from rag.documents import fiche
    try:
        page = int(source.get("page"))
    except (TypeError, ValueError):
        page = None
    return Citation(document_id=fiche(source.get("source"))["document_id"], page=page,
                    element_id=source.get("element_id"), extrait=extrait)


def citations_du_texte(reponse, sources):
    """Citations « [manuel, p. N] » du texte rattachées aux extraits consultés (les autres sont ignorées)."""
    from rag.recherche import resoudre_citation
    trouvees = {}
    for m in CITATION.finditer(reponse or ""):
        s = resoudre_citation(m.group(1), m.group(2), sources)
        if s is not None:
            trouvees.setdefault((s.get("source"), s.get("page"), s.get("element_id")), s)
    return list(trouvees.values())


def _question_posee(reponse):
    phrases = re.findall(r"[^.!?\n]*\?", reponse or "")
    return " ".join(phrases[-1].split()) if phrases else None


def versions(prompts_utilises, roles=None):
    from rag import modeles, prompts
    from rag.recherche import version_index
    try:
        index = version_index()
    except Exception:
        index = "indisponible"
    # roles = () : aucun modèle utilisé (voyant ou code demandé par écrit : tableau lu par le code)
    return Versions(modeles={} if roles == () else modeles.versions_modeles(*(roles or ())),
                    prompts=prompts.versions(*prompts_utilises) if prompts_utilises else {}, index=index)


def structurer(r, mode="agent"):
    """Sortie structurée, avec l'historique et le brouillon de ticket quand le résultat vient du graphe."""
    sortie = _structurer(r, mode)
    h, b = r.get("historique"), r.get("brouillon")
    if not h and not b:
        if r.get("note_ticket"):
            return sortie.model_copy(update={"uncertainties": [*sortie.uncertainties, r["note_ticket"]]})
        return sortie
    champs = sortie.model_dump()
    if h:
        champs["equipment_history"] = HistoriqueEquipement(
            equipment_id=h["equipment_id"], status=h["statut"], message=h.get("message", ""),
            interventions=h.get("interventions") or [], open_tickets=h.get("tickets_ouverts"),
            ticket_note=r.get("note_ticket")).model_dump()
        if h["statut"] != "ok":
            champs["uncertainties"] = [*champs["uncertainties"], h.get("message", "")]
        elif champs["status"] == "not_found" and r.get("type") == "historique":
            champs["status"] = "answered"                 # historique seul : la source est l'historique MCP
    if b:
        champs["proposed_action"] = BrouillonTicket(
            demande_id=r["demande_id"], equipment_id=b["equipment_id"], title=b["title"],
            description=b["description"], evidence=b.get("evidence", [])).model_dump()
    return SortieStructuree.model_validate(champs)


def _structurer(r, mode="agent"):
    """Sortie structurée d'un résultat de l'agent, du RAG classique ou de l'analyse de photo (r["photo"])."""
    from rag.agent import PHRASE_VIDE
    photo = r.get("photo")
    if photo:                                       # construite par rag/photo.py
        return SortieStructuree(
            status=photo["status"], answer=r["reponse"],
            citations=[citation_de(s, e) for s, e in photo["citations"]],
            observations=photo["observations"], uncertainties=photo["uncertainties"],
            clarification_question=photo.get("clarification_question"),
            versions=versions(photo["prompts"], photo.get("roles", ("vision", "embeddings", "ocr", "clip"))))

    reponse, sources, type_ = r.get("reponse", ""), r.get("sources") or [], r.get("type")
    incertitudes = []
    if r.get("extrait_direct"):
        incertitudes.append("La rédaction n'a pas pu être vérifiée : seul le passage du manuel est donné.")
    if r.get("valeurs_non_verifiees"):
        incertitudes.append("Valeurs non retrouvées dans les extraits : " + ", ".join(map(str, r["valeurs_non_verifiees"])))
    if r.get("avertissement"):
        incertitudes.append(r["avertissement"])
    prompts_utilises = PROMPTS_TEXTE.get(mode, PROMPTS_TEXTE["agent"])
    roles = ("redaction", "embeddings", "traduction")
    if r.get("sans_modele"):                        # ligne de tableau écrite par le code : aucun modèle, aucun prompt
        prompts_utilises, roles = (), ()

    question = _question_posee(reponse)
    if type_ in ("ambigu", "versions") or (r.get("figures_incertaines") and question):
        cites = citations_du_texte(reponse, sources)
        return SortieStructuree(status="needs_clarification", answer=reponse, clarification_question=question,
                                citations=[citation_de(s) for s in cites], uncertainties=incertitudes,
                                versions=versions(prompts_utilises, roles))
    if type_ == "limite":
        return SortieStructuree(status="error", answer=reponse, uncertainties=incertitudes,
                                versions=versions(prompts_utilises, roles))
    if type_ in ("hors sujet", "sans profil") or reponse.strip() == PHRASE_VIDE or not sources:
        return SortieStructuree(status="not_found", answer=reponse, uncertainties=incertitudes,
                                versions=versions(prompts_utilises, roles))
    cites = citations_du_texte(reponse, sources)
    if not cites:                                   # aucune citation rattachée : l'extrait consulté en premier
        cites = sources[:1]
        incertitudes.append("Citation déduite de l'extrait consulté : le texte n'en contenait pas de vérifiable.")
    return SortieStructuree(status="answered", answer=reponse, citations=[citation_de(s) for s in cites],
                            uncertainties=incertitudes, versions=versions(prompts_utilises, roles))
