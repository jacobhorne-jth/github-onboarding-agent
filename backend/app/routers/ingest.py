import os

from fastapi import APIRouter, HTTPException

from agent.errors import AgentError, InvalidRepositoryError
from agent.repository import RepoRef, RepoSnapshot, sync_repository

from ..config import settings
from ..models.schemas import IngestRequest, IngestResponse
from ..services.chunker import make_chunks
from ..services.embeddings import HFEmbedder
from ..services.pinecone_store import PineconeStore

router = APIRouter(prefix="/ingest", tags=["ingest"])


def _build_metadata(chunk) -> dict:
    md = dict(chunk.meta)
    path = md["path"]
    filename = os.path.basename(path).lower()
    is_readme = filename in {"readme.md", "readme.rst", "readme.txt"}
    md["filename"] = filename
    md["ext"] = os.path.splitext(filename)[1]
    md["is_readme"] = is_readme
    md["is_doc"] = is_readme or path.startswith(("docs/", "doc/"))
    md["text"] = chunk.text[:1200]
    return md


@router.post("", response_model=IngestResponse)
def ingest(req: IngestRequest):
    if not settings.pinecone_api_key:
        raise HTTPException(500, "Missing PINECONE_API_KEY")

    try:
        ref = RepoRef.from_url(req.repo_url)
        sha = sync_repository(ref, settings.repos_dir, req.branch)
        all_chunks = []
        with RepoSnapshot.open(ref, sha, settings.repos_dir) as snapshot:
            for path, lines in snapshot.iter_indexable():
                all_chunks.extend(make_chunks(path, "\n".join(lines)))
    except InvalidRepositoryError as e:
        raise HTTPException(400, str(e))
    except AgentError as e:
        raise HTTPException(502, str(e))

    repo_id = ref.repo_id
    namespace = f"{repo_id}:{sha[:12]}"

    embedder = HFEmbedder(settings.hf_embed_model)
    store = PineconeStore(settings.pinecone_api_key, settings.pinecone_index)

    if not all_chunks:
        raise HTTPException(400, "No indexable text/code files found.")

    # Embed
    texts = [c.text for c in all_chunks]
    vectors = embedder.embed_batch(texts)

    # Prepare upserts
    upserts = []
    for vec, c in zip(vectors, all_chunks):
        md = _build_metadata(c)
        upserts.append(
            {
                "id": f"{namespace}:{md['path']}:{md['chunk_index']}",
                "values": vec,
                "metadata": md,
            }
        )

    # Upsert in batches
    B = 100
    for i in range(0, len(upserts), B):
        store.upsert(namespace, upserts[i : i + B])

    return IngestResponse(
        repo_id=repo_id,
        namespace=namespace,
        files_indexed=len(all_chunks),
        repo_url=ref.url,
    )
