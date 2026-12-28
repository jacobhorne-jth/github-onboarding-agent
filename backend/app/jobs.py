"""Background indexing jobs, kept in memory for a single server process."""

import logging
import threading
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from agent.config import get_settings
from agent.embeddings import get_embedder
from agent.errors import AgentError
from agent.indexing import index_snapshot
from agent.repository import RepoRef, RepoSnapshot, sync_repository
from agent.vector_store import get_store

from .schemas import ErrorDetail, IndexedRepo, IngestJob

logger = logging.getLogger(__name__)

MAX_JOBS = 200

_jobs: OrderedDict[str, IngestJob] = OrderedDict()
_lock = threading.Lock()
# Embedding uses all cores, so running jobs side by side would only slow them down.
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingest")


def start(ref: RepoRef, branch: str | None) -> IngestJob:
    job = IngestJob(job_id=uuid.uuid4().hex)
    with _lock:
        _jobs[job.job_id] = job
        while len(_jobs) > MAX_JOBS:
            _jobs.popitem(last=False)
    _executor.submit(_run, job.job_id, ref, branch)
    return job


def get(job_id: str) -> IngestJob | None:
    with _lock:
        return _jobs.get(job_id)


def _update(job_id: str, **changes) -> None:
    with _lock:
        if job_id in _jobs:
            _jobs[job_id] = _jobs[job_id].model_copy(update=changes)


def _run(job_id: str, ref: RepoRef, branch: str | None) -> None:
    settings = get_settings()
    try:
        store = get_store(settings.pinecone_api_key, settings.pinecone_index)
        _update(job_id, status="fetching")
        sha = sync_repository(ref, settings.repos_dir, branch, settings.git_timeout_s)
        _update(job_id, status="indexing")
        with RepoSnapshot.open(ref, sha, settings.repos_dir) as snapshot:
            result = index_snapshot(
                snapshot,
                store,
                get_embedder(settings.embed_model),
                on_progress=lambda done, total: _update(
                    job_id, chunks_done=done, chunks_total=total
                ),
                max_chunks=settings.max_index_chunks,
            )
        indexed = IndexedRepo(
            repo_id=ref.repo_id,
            commit_sha=sha,
            files=result.files,
            chunks=result.chunks,
            reused=result.reused,
        )
        _update(job_id, status="done", result=indexed)
    except AgentError as exc:
        _update(job_id, status="failed", error=ErrorDetail(code=exc.code, message=str(exc)))
    except Exception:
        logger.exception("Indexing %s failed", ref.repo_id)
        error = ErrorDetail(code="internal_error", message="Indexing failed unexpectedly.")
        _update(job_id, status="failed", error=error)
