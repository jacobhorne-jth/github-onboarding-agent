from fastapi import APIRouter, HTTPException

from agent.config import get_settings
from agent.embeddings import get_embedder
from agent.errors import AgentError, ConfigurationError, InvalidRepositoryError
from agent.indexing import index_snapshot, namespace_for
from agent.repository import RepoRef, RepoSnapshot, sync_repository
from agent.vector_store import get_store

from ..models.schemas import IngestRequest, IngestResponse

router = APIRouter(prefix="/ingest", tags=["ingest"])


@router.post("", response_model=IngestResponse)
def ingest(req: IngestRequest):
    settings = get_settings()
    try:
        ref = RepoRef.from_url(req.repo_url)
        store = get_store(settings.pinecone_api_key, settings.pinecone_index)
        sha = sync_repository(ref, settings.repos_dir, req.branch, settings.git_timeout_s)
        with RepoSnapshot.open(ref, sha, settings.repos_dir) as snapshot:
            result = index_snapshot(snapshot, store, get_embedder(settings.embed_model))
    except InvalidRepositoryError as e:
        raise HTTPException(400, str(e))
    except ConfigurationError as e:
        raise HTTPException(503, str(e))
    except AgentError as e:
        raise HTTPException(502, str(e))

    if not result.chunks:
        raise HTTPException(400, "No indexable text or code files found.")

    return IngestResponse(
        repo_id=ref.repo_id,
        commit_sha=sha,
        namespace=namespace_for(ref.repo_id, sha),
        files_indexed=result.files,
        chunks_indexed=result.chunks,
        reused=result.reused,
        repo_url=ref.url,
    )
