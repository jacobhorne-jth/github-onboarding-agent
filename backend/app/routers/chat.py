from fastapi import APIRouter

from agent.models import AgentResult
from agent.runner import run_onboarding_query

from ..schemas import ChatRequest

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=AgentResult)
def chat(req: ChatRequest):
    return run_onboarding_query(req.query, req.repo_id, req.commit_sha)
