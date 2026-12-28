from fastapi import APIRouter, HTTPException

from agent.repository import RepoRef

from .. import jobs
from ..access import require_public_ingest
from ..schemas import IngestJob, IngestRequest

router = APIRouter(prefix="/ingest", tags=["ingest"])


@router.post("", response_model=IngestJob, status_code=202)
def start_ingest(req: IngestRequest):
    """Start indexing in the background. Poll the returned job for progress."""
    require_public_ingest()
    return jobs.start(RepoRef.from_url(req.repo_url), req.branch)


@router.get("/{job_id}", response_model=IngestJob)
def get_ingest(job_id: str):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Unknown job. The server may have restarted.")
    return job
