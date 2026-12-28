import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from agent.config import get_settings
from agent.embeddings import get_embedder
from agent.errors import AgentError

from .routers import brief, chat, demos, ingest

logger = logging.getLogger(__name__)

_STATUS = {
    "invalid_repository": 400,
    "not_indexed": 409,
    "repository_too_large": 413,
    "not_configured": 503,
}


def _warm_up() -> None:
    try:
        get_embedder(get_settings().embed_model)
    except Exception:
        logger.exception("The embedding model could not be preloaded")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    threading.Thread(target=_warm_up, daemon=True).start()
    yield


app = FastAPI(title="GitHub Onboarding Agent", lifespan=lifespan)
app.include_router(ingest.router)
app.include_router(chat.router)
app.include_router(brief.router)
app.include_router(demos.router)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


@app.exception_handler(AgentError)
def handle_agent_error(_request: Request, exc: AgentError):
    logger.warning("%s: %s", exc.code, exc, exc_info=exc.__cause__)
    return _error(_STATUS.get(exc.code, 502), exc.code, str(exc))


@app.exception_handler(HTTPException)
def handle_http_error(_request: Request, exc: HTTPException):
    return _error(exc.status_code, "http_error", str(exc.detail))


@app.exception_handler(RequestValidationError)
def handle_validation_error(_request: Request, exc: RequestValidationError):
    first = exc.errors()[0]
    field = ".".join(str(part) for part in first["loc"][1:])
    return _error(422, "invalid_request", f"{field}: {first['msg']}" if field else first["msg"])


@app.exception_handler(Exception)
def handle_unexpected_error(_request: Request, _exc: Exception):
    return _error(500, "internal_error", "Something went wrong on the server.")


@app.get("/health")
def health():
    """Liveness, plus whether the required keys are set."""
    settings = get_settings()
    return {
        "ok": True,
        "pinecone_configured": bool(settings.pinecone_api_key),
        "openai_configured": bool(settings.openai_api_key),
    }
