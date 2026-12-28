"""Entry point for asking a question about an indexed commit."""

import time
from collections.abc import Callable

from .config import Settings, get_settings
from .embeddings import Embedder, get_embedder
from .errors import NotIndexedError
from .graph import Limits, build_graph, initial_state
from .indexing import namespace_for
from .llm import ChatModel, OpenAIChatModel
from .models import AgentEvent, AgentResult
from .repository import RepoRef, RepoSnapshot
from .tools import Toolbox
from .vector_store import VectorStore, get_store


def run_onboarding_query(
    query: str,
    repo_id: str,
    commit_sha: str,
    *,
    settings: Settings | None = None,
    llm: ChatModel | None = None,
    store: VectorStore | None = None,
    embedder: Embedder | None = None,
    on_event: Callable[[AgentEvent], None] | None = None,
    require_code: bool = True,
) -> AgentResult:
    """Answer a question using only the given commit of the given repository.

    An unanswerable question returns a result with abstained=True. Failures of
    configuration, GitHub, Pinecone or the model raise a subclass of AgentError.
    The keyword arguments replace the default services, for tests and evaluation.
    on_event is called with each step as it happens. Raising from it stops the run.
    Set require_code=False when documents answer the question, so the agent is not
    asked to read an implementation first.
    """
    started = time.perf_counter()
    settings = settings or get_settings()
    ref = RepoRef.from_id(repo_id)
    llm = llm or OpenAIChatModel(settings.openai_api_key, settings.openai_model)
    store = store or get_store(settings.pinecone_api_key, settings.pinecone_index)

    with RepoSnapshot.open(
        ref, commit_sha, settings.repos_dir, settings.git_timeout_s
    ) as snapshot:
        if store.read_manifest(namespace_for(repo_id, snapshot.commit_sha)) is None:
            raise NotIndexedError("This commit has not been indexed yet.")
        toolbox = Toolbox(snapshot, store, embedder or get_embedder(settings.embed_model))
        limits = Limits(settings.max_steps, settings.max_run_seconds)
        state = build_graph(llm, toolbox, snapshot, limits, on_event, require_code).invoke(
            initial_state(query, snapshot), {"recursion_limit": 3 * settings.max_steps + 10}
        )

        answered = state["stop_reason"] == "answered"
        report = state["report"] if answered else None
        return AgentResult(
            answer=state["answer"],
            citations=report.citations if report else [],
            commit_citations=report.commit_citations if report else [],
            tool_trace=state["trace"],
            abstained=not answered,
            stop_reason=state["stop_reason"],
            steps=state["steps"],
            total_latency_ms=round((time.perf_counter() - started) * 1000, 1),
            token_usage={
                "input_tokens": state["input_tokens"],
                "output_tokens": state["output_tokens"],
                "total_tokens": state["input_tokens"] + state["output_tokens"],
            },
            repo_id=repo_id,
            commit_sha=snapshot.commit_sha,
        )
