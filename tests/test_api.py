import asyncio
import gc
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from agent import runner
from agent.config import Settings
from agent.errors import ModelError, VectorStoreError
from agent.indexing import namespace_for
from agent.models import AgentEvent
from agent.repository import RepoRef
from agent.vector_store import InMemoryVectorStore
from backend.app import jobs, streaming
from backend.app.main import app
from backend.app.routers import demos
from tests.fakes import FakeEmbedder, ScriptedModel, call

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def services(monkeypatch, upstream, repos_dir):
    """Replace GitHub, Pinecone, the embedder and the model with local fakes."""
    store = InMemoryVectorStore()
    model = ScriptedModel(
        call("read_file_range", file_path="README.md", start_line=1, end_line=3),
        "This is a demo project [README.md:1-3]",
    )
    settings = Settings(repos_dir=repos_dir)
    for module in (jobs, runner):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
        monkeypatch.setattr(module, "get_store", lambda *_: store)
        monkeypatch.setattr(module, "get_embedder", lambda *_: FakeEmbedder())
    monkeypatch.setattr(runner, "OpenAIChatModel", lambda *_: model)
    monkeypatch.setattr(RepoRef, "from_url", classmethod(lambda cls, url: upstream.ref))
    return model


def ingest(**body):
    job = client.post("/ingest", json={"repo_url": "https://github.com/acme/demo", **body}).json()
    deadline = time.monotonic() + 10
    while job["status"] not in {"done", "failed"} and time.monotonic() < deadline:
        time.sleep(0.02)
        job = client.get(f"/ingest/{job['job_id']}").json()
    return job


def ask(repo, **changes):
    body = {"repo_id": repo["repo_id"], "commit_sha": repo["commit_sha"], "query": "What is it?"}
    return client.post("/chat", json=body | changes)


def test_ingest_then_chat(services):
    job = ingest()
    assert job["status"] == "done" and job["chunks_done"] == job["chunks_total"] > 0
    body = ask(job["result"]).json()
    assert body["citations"][0]["file_path"] == "README.md"
    assert body["tool_trace"][0]["tool_name"] == "read_file_range"
    assert ingest()["result"]["reused"]


def stream(repo):
    body = {"repo_id": repo["repo_id"], "commit_sha": repo["commit_sha"], "query": "What is it?"}
    response = client.post("/chat/stream", json=body)
    assert response.status_code == 200
    return [json.loads(line) for line in response.text.splitlines()]


def test_stream_sends_steps_then_the_result(services):
    lines = stream(ingest()["result"])
    assert [line["type"] for line in lines[:-1]] == ["event"] * (len(lines) - 1)
    assert "tool_finished" in [line["data"]["type"] for line in lines[:-1]]
    assert lines[-1]["type"] == "result" and lines[-1]["data"]["citations"]


def test_stream_reports_errors_without_leaking(services):
    repo = ingest()["result"]
    services.replies = [ModelError("Model down.")]
    assert stream(repo)[-1] == {
        "type": "error", "data": {"code": "model_unavailable", "message": "Model down."}
    }
    services.replies = [RuntimeError("secret detail")]
    assert stream(repo)[-1]["data"]["code"] == "internal_error"


def test_stream_stops_working_when_the_client_leaves():
    stopped = threading.Event()

    def work(emit):
        try:
            for step in range(1000):
                emit(AgentEvent(type="thinking", step=step))
                time.sleep(0.01)
        finally:
            stopped.set()

    async def leave_after_one_line():
        body = streaming.stream(work).body_iterator
        await anext(body)
        await body.aclose()

    asyncio.run(leave_after_one_line())
    gc.collect()
    assert stopped.wait(5)


def test_failed_job_reports_why(services):
    job = ingest(branch="nope")
    assert job["status"] == "failed" and "nope" in job["error"]["message"]


@pytest.mark.parametrize("error", [ModelError("Model down."), VectorStoreError("Store down.")])
def test_upstream_failures_are_readable(services, error):
    repo = ingest()["result"]
    services.replies = [error]
    response = ask(repo)
    assert response.status_code == 502
    assert response.json() == {"error": {"code": error.code, "message": str(error)}}


def test_unexpected_errors_do_not_leak(services):
    repo = ingest()["result"]
    services.replies = [RuntimeError("secret detail")]
    response = ask(repo)
    assert response.status_code == 500 and "secret" not in response.text


def test_client_errors(services, upstream):
    repo = {"repo_id": "acme_demo", "commit_sha": "zz"}
    assert ask(repo).status_code == 400
    assert ask(repo, query="").status_code == 422
    assert client.get("/ingest/unknown").json()["error"]["message"].startswith("Unknown job")


def test_bad_url_is_rejected_before_queueing():
    response = client.post("/ingest", json={"repo_url": "https://gitlab.com/a/b"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_repository"


def test_missing_keys_are_explained(monkeypatch):
    monkeypatch.setattr(runner, "get_settings", Settings)
    response = ask({"repo_id": "acme_demo", "commit_sha": "a" * 40})
    assert response.status_code == 503
    assert response.json()["error"]["message"] == "OPENAI_API_KEY is not set."


def test_demos_report_readiness(monkeypatch):
    store = InMemoryVectorStore()
    first = demos.load_demos()[0]
    store.write_manifest(namespace_for(first.repo_id, first.commit_sha), {"chunks": 1, "files": 1})
    monkeypatch.setattr(demos, "get_store", lambda *_: store)
    assert [d["ready"] for d in client.get("/demos").json()] == [True, False]
