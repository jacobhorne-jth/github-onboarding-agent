from fastapi import APIRouter

from agent.models import AgentResult
from agent.runner import run_onboarding_query

from ..schemas import ChatRequest
from ..streaming import stream

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=AgentResult)
def chat(req: ChatRequest):
    return run_onboarding_query(req.query, req.repo_id, req.commit_sha)


@router.post("/stream")
def chat_stream(req: ChatRequest):
    """Like POST /chat, but sends every agent step as a JSON line while it runs."""
    return stream(
        lambda emit: run_onboarding_query(req.query, req.repo_id, req.commit_sha, on_event=emit)
    )
