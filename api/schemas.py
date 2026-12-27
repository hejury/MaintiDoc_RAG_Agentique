"""Modèles Pydantic des entrées et des sorties de l'API. Aucun chemin de fichier local n'en sort : une figure
est désignée par son element_id et l'URL /figures/{element_id}, un document par son document_id."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from rag.sortie import SortieStructuree

Strict = ConfigDict(extra="forbid")      # un champ inconnu (par exemple « profil ») est refusé


class Connexion(BaseModel):
    model_config = Strict
    identifiant: str = Field(min_length=1, max_length=64)
    mot_de_passe: str = Field(min_length=1, max_length=128)


class Jeton(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expire_dans: int = Field(description="Durée de validité du jeton, en secondes")
    identifiant: str
    profil: str
    libelle_profil: str


class Compte(BaseModel):
    identifiant: str
    profil: str
    libelle_profil: str


class CodeTelegram(BaseModel):
    code: str = Field(description="Code à usage unique à envoyer au bot avec /link")
    expire_dans: int = Field(description="Durée de validité, en secondes")


class LiaisonTelegram(BaseModel):
    relie: bool
    depuis: datetime | None = None


class CodeLiaison(BaseModel):
    model_config = Strict
    code: str = Field(min_length=6, max_length=12, pattern="^[A-Za-z0-9]+$")


class Sante(BaseModel):
    statut: Literal["ok", "dégradé"]
    base: bool
    modeles: dict[str, str]


class Question(BaseModel):
    model_config = Strict
    question: str = Field(min_length=1, description="Question en français (longueur maximale : voir l'erreur 422)")
    conversation_id: UUID | None = Field(None, description="Absent : une nouvelle conversation est créée")
    document_id: str | None = Field(None, max_length=120, description="Limiter la recherche à ce document")
    mode: Literal["agent", "rag"] = "agent"


class Source(BaseModel):
    document_id: str
    libelle: str
    page: int | None
    type: str | None
    citation: str
    element_id: str | None
    texte: str


class Figure(BaseModel):
    element_id: str
    url: str = Field(description="Image : GET de cette URL avec le jeton")
    document_id: str
    libelle: str
    page: int | None
    legende: str
    titre: str
    citation: str
    description: str | None = None
    score: float | None = None


class Reponse(BaseModel):
    conversation_id: UUID
    reponse: str
    type: str | None
    choix: str
    citations: list[str]
    sources: list[Source]
    figures: list[Figure]
    figures_incertaines: bool = False
    extrait_direct: bool = False
    avertissement: str = ""
    duree: float
    duree_recherche: float | None = None
    duree_redaction: float | None = None
    affichage_html: str = Field(description="Bloc de réponse mis en forme pour l'interface (rag/affichage.py)")
    sortie: SortieStructuree = Field(description="Réponse structurée validée par le code : status, answer, citations, "
                                                 "observations, uncertainties, clarification_question, "
                                                 "proposed_action (brouillon de ticket en attente de "
                                                 "validation, ou null), equipment_history, versions")
    demande_id: str | None = Field(None, description="Identifiant de la demande dans le graphe (brouillon en attente)")
    brouillon_empreinte: str | None = Field(None, description="Empreinte du brouillon affiché (à renvoyer pour "
                                                              "l'approuver ou le modifier)")


class BrouillonEnAttente(BaseModel):
    demande_id: str
    conversation: str
    question: str
    brouillon: dict
    empreinte: str


class Brouillon(BaseModel):
    """État d'un brouillon de ticket après lecture, modification, approbation ou refus. Le jeton d'approbation
    n'y figure jamais."""
    demande_id: str
    statut: str = Field(description="en_attente, cree, refuse ou clos")
    equipment_id: str
    titre: str
    description: str
    empreinte: str = Field(description="Empreinte du contenu affiché : à renvoyer pour approuver ou modifier")
    ticket_id: str | None = Field(None, description="Numéro réel renvoyé par le serveur de maintenance")
    deja_cree: bool = False
    creation_non_confirmee: bool = False
    message: str = ""
    brouillon_html: str


class Empreinte(BaseModel):
    empreinte: str = Field(min_length=64, max_length=64, pattern="^[0-9a-f]{64}$")


class Modification(Empreinte):
    titre: str = Field(min_length=5, max_length=120)
    description: str = Field(min_length=10, max_length=2000)


class Document(BaseModel):
    document_id: str
    fichier: str = Field(description="Nom du PDF (sans dossier)")
    libelle: str
    titre: str
    version: str | None
    famille: str | None
    pages: int | None
    passages: int
    tableaux: int
    figures: int


class Indexation(BaseModel):
    indexation_id: UUID
    statut: Literal["en cours", "terminée", "erreur"]
    document_id: str
    etapes: list[str]
    resultat: dict[str, int | float] | None = None


class Erreur(BaseModel):
    detail: str
