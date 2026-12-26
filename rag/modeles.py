"""Chargement des modèles open source : LLM et embeddings (Ollama), CLIP (open_clip)."""
import base64
from functools import lru_cache

import torch
from langchain_core.messages import HumanMessage
from langchain_ollama import ChatOllama
from llama_index.embeddings.ollama import OllamaEmbedding
from PIL import Image

from rag import config


@lru_cache
def llm(temperature=0.0):
    """Modèle texte qui rédige les réponses (OLLAMA_LLM_TEXTE dans .env). Température 0 : réponses
    factuelles et reproductibles. Contexte de 4096 tokens : assez pour 5 extraits réduits, et moins de mémoire."""
    return ChatOllama(model=config.LLM_TEXTE, base_url=config.OLLAMA_URL, temperature=temperature,
                      num_ctx=4096, num_predict=500, repeat_penalty=1.15)  # évite les phrases répétées


@lru_cache
def llm_vision(temperature=0.0):
    """Modèle de vision Qwen3-VL (OLLAMA_LLM dans .env) : descriptions des images à l'indexation."""
    return ChatOllama(model=config.LLM, base_url=config.OLLAMA_URL, temperature=temperature,
                      num_ctx=8192, num_predict=600, repeat_penalty=1.15)


@lru_cache
def embeddings_texte():
    """Modèle d'embedding texte open source (nomic-embed-text, vecteurs de 768 dimensions).

    nomic-embed-text est entraîné avec un préfixe de tâche : « search_document: » devant les textes
    indexés et « search_query: » devant les questions. Sans eux, la recherche est moins précise.
    Changer ces préfixes impose de réindexer."""
    return OllamaEmbedding(model_name=config.EMBED, base_url=config.OLLAMA_URL,
                           text_instruction="search_document:", query_instruction="search_query:")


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
    """CLIP ViT-B-32 : texte et images projetés dans le même espace (512 dimensions)."""
    import open_clip
    modele, _, pretraitement = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k")
    tokenizer = open_clip.get_tokenizer("ViT-B-32")
    modele.eval()
    return modele, pretraitement, tokenizer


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


def decrire_image(chemin_image, legende=""):
    """Description textuelle d'une image par le modèle vision (pour l'indexer comme du texte)."""
    image = Image.open(chemin_image)
    image.thumbnail((640, 640))                       # plus petit = plus rapide sur CPU
    chemin_reduit = str(chemin_image).replace(".png", "_mini.png")
    image.save(chemin_reduit)
    image_b64 = base64.b64encode(open(chemin_reduit, "rb").read()).decode()
    message = HumanMessage(content=[
        {"type": "text", "text": "Décris précisément cette figure d'un document technique en 3 à 5 phrases, en "
                                 f"français : éléments, flèches, étapes et relations. Légende : {legende}"},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
    ])
    return llm_vision().invoke([message]).content
