FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home app

WORKDIR /app
RUN chown app /app
USER app
ENV PATH=/home/app/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    REPOS_DIR=/app/.repos \
    FASTEMBED_CACHE_PATH=/app/.models

COPY requirements.txt constraints.txt ./
RUN pip install --user --no-cache-dir -r requirements.txt

COPY agent agent
COPY scripts scripts
COPY demo_repos.json .

# Ship the embedding model and the demo clones, so the first request is fast.
RUN python -c "from agent.config import Settings; from agent.embeddings import get_embedder; get_embedder(Settings().embed_model)" \
    && python -m scripts.index_demos --clone-only

COPY backend backend

EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
