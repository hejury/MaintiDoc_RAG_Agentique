"""Chargement des modèles open source : LLM et embeddings (Ollama), CLIP (open_clip)."""
import base64
from functools import lru_cache

import torch
from langchain_core.messages import HumanMessage
from langchain_ollama import ChatOllama
from llama_index.embeddings.ollama import OllamaEmbedding
from PIL import Image

from rag import config, prompts


NUM_CTX_TEXTE = 4096


@lru_cache
def llm(temperature=0.0):
    """Modèle texte qui rédige les réponses (OLLAMA_LLM_TEXTE dans .env). Température 0 : réponses
    factuelles et reproductibles. Contexte de 4096 tokens : assez pour 5 extraits réduits, et moins de mémoire."""
    return ChatOllama(model=config.LLM_TEXTE, base_url=config.OLLAMA_URL, temperature=temperature,
                      num_ctx=NUM_CTX_TEXTE, num_predict=500, repeat_penalty=1.15,  # évite les phrases répétées
                      keep_alive=config.OLLAMA_KEEP_ALIVE)


@lru_cache
def llm_vision(temperature=0.0, num_predict=600):
    """Modèle de vision Qwen3-VL (OLLAMA_LLM dans .env) : descriptions des images à l'indexation et des photos.
    num_predict ne change pas le contexte : Ollama ne recharge pas le modèle quand seul ce réglage change.
    Même contexte que le modèle de rédaction (4096 : la photo compte environ 1 250 tokens) : quand les deux noms
    désignent le même modèle, Ollama ne le recharge pas entre la photo et la question suivante."""
    return ChatOllama(model=config.LLM, base_url=config.OLLAMA_URL, temperature=temperature,
                      num_ctx=NUM_CTX_TEXTE, num_predict=num_predict, repeat_penalty=1.15,
                      keep_alive=config.OLLAMA_KEEP_ALIVE)


@lru_cache
def embeddings_texte():
    """Modèle d'embedding texte open source (nomic-embed-text, vecteurs de 768 dimensions).

    nomic-embed-text est entraîné avec un préfixe de tâche : « search_document: » devant les textes
    indexés et « search_query: » devant les questions. Sans eux, la recherche est moins précise.
    Changer ces préfixes impose de réindexer."""
    return OllamaEmbedding(model_name=config.EMBED, base_url=config.OLLAMA_URL,
                           text_instruction="search_document:", query_instruction="search_query:",
                           keep_alive=config.OLLAMA_KEEP_ALIVE)


@lru_cache(maxsize=512)
def _embedding_requete(texte):
    return tuple(embeddings_texte().get_query_embedding(texte))


def embedding_requete(texte):
    """Vecteur d'une question : gardé en mémoire, car la même formulation est cherchée plusieurs fois par
    question (pertinence, outil de l'agent, figures)."""
    return list(_embedding_requete(texte))


def prechauffer():
    """Charger d'avance ce qu'une question utilise (appelé au démarrage de l'API) : le modèle qui rédige, avec
    le même contexte que ses appels (sinon Ollama le recharge), les embeddings et le reranker.
    Renvoie {étape: secondes} ; une étape en échec est notée sans arrêter les autres."""
    import json
    import time
    import urllib.request
    durees = {}

    def etape(nom, action):
        debut = time.perf_counter()
        try:
            action()
            durees[nom] = round(time.perf_counter() - debut, 1)
        except Exception as erreur:                          # Ollama absent, modèle manquant…
            durees[nom] = f"échec ({type(erreur).__name__})"

    def charger_llm():
        corps = {"model": config.LLM_TEXTE, "prompt": "", "keep_alive": config.OLLAMA_KEEP_ALIVE,
                 "options": {"num_ctx": NUM_CTX_TEXTE}}
        requete = urllib.request.Request(f"{config.OLLAMA_URL}/api/generate", data=json.dumps(corps).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(requete, timeout=300).read()

    from rag import reranker
    etape("redaction", charger_llm)
    etape("embeddings", lambda: embeddings_texte().get_query_embedding("pump"))
    etape("reranker", lambda: reranker.reclasser("pump pressure", [{"texte": "Maximum pressure 10 bar"}, {"texte": "Grease the bearings"}]))
    return durees


def decharger_ollama():
    """Libérer la mémoire des modèles Ollama (keep_alive=0) avant de charger CLIP ou l'OCR (PC de 8 Go)."""
    import json
    import urllib.request
    for modele in dict.fromkeys((config.LLM, config.LLM_TEXTE, config.EMBED)):
        requete = urllib.request.Request(f"{config.OLLAMA_URL}/api/generate", method="POST",
                                         data=json.dumps({"model": modele, "keep_alive": 0}).encode(),
                                         headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(requete, timeout=60).read()
        except OSError:
            pass


@lru_cache
def ocr():
    """OCR local léger (RapidOCR, modèles ONNX sur CPU) pour lire le texte des images (tableaux scannés)."""
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def lire_texte_image(chemin_image):
    """Lignes de texte lues par l'OCR dans l'image, de haut en bas."""
    resultat, _ = ocr()(str(chemin_image))
    return [ligne[1].replace("，", ",").strip() for ligne in (resultat or []) if ligne[1].strip()]


@lru_cache
def clip():
    """CLIP ViT-B-32 : texte et images projetés dans le même espace (512 dimensions).
    8 Go : le reranker est libéré avant (CLIP et le reranker ne sont jamais en mémoire ensemble)."""
    import open_clip
    from rag import reranker
    reranker.liberer()
    modele, _, pretraitement = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k")
    tokenizer = open_clip.get_tokenizer("ViT-B-32")
    modele.eval()
    return modele, pretraitement, tokenizer


def liberer_clip():
    """Retirer CLIP de la mémoire (avant de charger le reranker)."""
    if clip.cache_info().currsize:
        clip.cache_clear()
        import gc
        gc.collect()


@torch.no_grad()
def clip_image(chemin_image):
    modele, pretraitement, _ = clip()
    image = pretraitement(Image.open(chemin_image).convert("RGB")).unsqueeze(0)
    vecteur = modele.encode_image(image)
    return (vecteur / vecteur.norm(dim=-1, keepdim=True))[0].tolist()


@torch.no_grad()
def clip_texte(texte):
    modele, _, tokenizer = clip()
    vecteur = modele.encode_text(tokenizer([texte]))
    return (vecteur / vecteur.norm(dim=-1, keepdim=True))[0].tolist()


CLIP_NOM = "ViT-B-32 laion2b_s34b_b79k"
TRADUCTION_NOM = "Helsinki-NLP/opus-mt-en-fr"


@lru_cache
def _empreintes_ollama():
    """{modèle: début de son empreinte (digest)} lus sur Ollama (/api/tags) ; {} si Ollama ne répond pas."""
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(f"{config.OLLAMA_URL}/api/tags", timeout=5) as reponse:
            return {m["name"]: m.get("digest", "")[:12] for m in json.load(reponse).get("models", [])}
    except (OSError, ValueError):
        return {}


def versions_modeles(*roles):
    """Versions des modèles utilisés, tracées dans chaque réponse : nom Ollama et empreinte (le même nom peut
    désigner un autre fichier après un « ollama pull »), version de RapidOCR, poids de CLIP."""
    from importlib.metadata import PackageNotFoundError, version
    empreintes = _empreintes_ollama() or {}

    def ollama(nom):
        empreinte = empreintes.get(nom) or empreintes.get(f"{nom}:latest")
        return f"{nom}@{empreinte}" if empreinte else nom
    try:
        ocr_version = f"rapidocr-onnxruntime {version('rapidocr-onnxruntime')}"
    except PackageNotFoundError:
        ocr_version = "rapidocr-onnxruntime"
    from rag import reranker
    tous = {"redaction": ollama(config.LLM_TEXTE), "vision": ollama(config.LLM), "embeddings": ollama(config.EMBED),
            "traduction": TRADUCTION_NOM, "ocr": ocr_version, "clip": CLIP_NOM, "reranker": reranker.version()}
    return {r: tous[r] for r in roles} if roles else tous


def decrire_image(chemin_image, legende=""):
    """Description textuelle d'une image par le modèle vision (pour l'indexer comme du texte)."""
    image = Image.open(chemin_image)
    image.thumbnail((640, 640))                       # plus petit = plus rapide sur CPU
    chemin_reduit = str(chemin_image).replace(".png", "_mini.png")
    image.save(chemin_reduit)
    image_b64 = base64.b64encode(open(chemin_reduit, "rb").read()).decode()
    message = HumanMessage(content=[
        {"type": "text", "text": prompts.texte("description_figure", legende=legende)},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
    ])
    return llm_vision().invoke([message]).content
