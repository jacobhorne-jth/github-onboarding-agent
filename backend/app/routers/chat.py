from fastapi import APIRouter, Request

from agent.models import AgentResult
from agent.runner import run_onboarding_query

from ..access import check_query
from ..schemas import ChatRequest
from ..streaming import stream

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=AgentResult)
def chat(req: ChatRequest, request: Request):
    check_query(request, req.repo_id, req.commit_sha)
    return run_onboarding_query(req.query, req.repo_id, req.commit_sha)


@router.post("/stream")
def chat_stream(req: ChatRequest, request: Request):
    """Like POST /chat, but sends every agent step as a JSON line while it runs."""
    check_query(request, req.repo_id, req.commit_sha)
    return stream(
        lambda emit: run_onboarding_query(req.query, req.repo_id, req.commit_sha, on_event=emit)
    )
