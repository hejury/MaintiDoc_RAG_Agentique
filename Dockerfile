# syntax=docker/dockerfile:1
# Image Python commune aux services MaintiDoc (serveur MCP, API, Streamlit, bot Telegram) : docker-compose.yml.
# - torch en version CPU (index PyTorch CPU pour Linux dans pyproject.toml) : pas de paquets CUDA ;
# - aucun secret, aucun manuel, aucun modèle dans l'image : .env est lu au démarrage (env_file), les manuels
#   (data/), le reranker (.cache/reranker) et les modèles Hugging Face sont montés en volumes ;
# - utilisateur non root.
FROM python:3.11-slim

# opencv (RapidOCR) a besoin de libGL et de GLib
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    HF_HOME=/home/app/.cache/huggingface \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

WORKDIR /app

# Dépendances d'abord (couche réutilisée tant que pyproject.toml et uv.lock ne changent pas)
COPY pyproject.toml uv.lock README.md ./
# cache de construction : une reprise après une coupure réseau ne retélécharge pas ce qui est déjà là
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_HTTP_TIMEOUT=300 UV_CONCURRENT_DOWNLOADS=4 uv sync --frozen --no-dev --no-install-project

COPY .streamlit ./.streamlit
COPY prompts ./prompts
COPY rag ./rag
COPY api ./api
COPY mcp_maintenance ./mcp_maintenance
COPY bot_telegram ./bot_telegram
COPY app.py ./

RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/.cache/tmp /app/.cache/bot_telegram /app/data /home/app/.cache/huggingface \
    && chown -R app:app /app/.cache /app/data /home/app/.cache
USER app

CMD ["python", "-m", "api"]
