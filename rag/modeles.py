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
    """LLM local Qwen3-VL. Température 0 : réponses factuelles et reproductibles."""
    # num_ctx : fenêtre de contexte élargie (par défaut Ollama coupe vers 4096 tokens)
    return ChatOllama(model=config.LLM, base_url=config.OLLAMA_URL, temperature=temperature,
                      num_ctx=8192, num_predict=600, repeat_penalty=1.15)  # évite les phrases répétées


@lru_cache
def embeddings_texte():
    """Modèle d'embedding texte open source (nomic-embed-text, vecteurs de 768 dimensions)."""
    return OllamaEmbedding(model_name=config.EMBED, base_url=config.OLLAMA_URL)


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
    return llm().invoke([message]).content
