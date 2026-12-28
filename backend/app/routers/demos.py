from fastapi import APIRouter

from agent.config import get_settings
from agent.demos import load_demos
from agent.indexing import namespace_for
from agent.vector_store import get_store

from ..schemas import DemoStatus

router = APIRouter(prefix="/demos", tags=["demos"])


@router.get("", response_model=list[DemoStatus])
def list_demos():
    """Demo repositories, and whether each one is indexed and ready to query."""
    settings = get_settings()
    store = get_store(settings.pinecone_api_key, settings.pinecone_index)
    return [
        DemoStatus(
            **demo.model_dump(),
            ready=store.read_manifest(namespace_for(demo.repo_id, demo.commit_sha)) is not None,
        )
        for demo in load_demos()
    ]
