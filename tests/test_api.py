import asyncio
import gc
import json
import threading
import time
from collections import OrderedDict
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from agent import runner
from agent.brief import AdoptionBrief, BriefSection
from agent.config import Settings
from agent.demos import load_demos
from agent.errors import ModelError, VectorStoreError
from agent.indexing import namespace_for
from agent.models import AgentEvent
from agent.repository import RepoRef
from agent.vector_store import InMemoryVectorStore
from backend.app import access, jobs, streaming
from backend.app.main import app
from backend.app.routers import brief, chat, demos
from tests.fakes import FakeEmbedder, ScriptedModel, call

client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def limits(monkeypatch):
    """Everything is allowed, and nothing depends on the local .env file."""
    monkeypatch.setattr(access, "limiter", access.RateLimiter())

    def use(**values):
        settings = Settings(**{"allow_public_ingest": True, "rate_limit_per_hour": 0} | values)
        monkeypatch.setattr(access, "get_settings", lambda: settings)

    use()
    return use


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
    assert [d["ready"] for d in client.get("/demos").json()] == [True] + [False] * (len(demos.load_demos()) - 1)


def test_brief_is_saved_unless_a_section_failed(monkeypatch):
    calls = []

    def generate(repo_id, commit_sha, on_event):
        calls.append(repo_id)
        failed = BriefSection(key="risks", title="Risks", error="down" if repo_id == "a_bad" else None)
        facts = dict(last_commit_date="x", total_commits=1, commits_last_year=1, authors_last_year=1,
                     source_files=1, test_files=1, license_file=None)
        return AdoptionBrief(repo_id=repo_id, commit_sha=commit_sha, facts=facts, sections=[failed],
                             verdict="not_enough_evidence", total_latency_ms=1, token_usage={})

    monkeypatch.setattr(brief, "generate_adoption_brief", generate)
    monkeypatch.setattr(brief, "_saved", OrderedDict())
    for repo_id, refresh in [("a_ok", False), ("a_ok", False), ("a_ok", True), ("a_bad", False), ("a_bad", False)]:
        body = {"repo_id": repo_id, "commit_sha": "a" * 40, "refresh": refresh}
        assert json.loads(client.post("/brief/stream", json=body).text)["type"] == "result"
    assert calls == ["a_ok", "a_ok", "a_bad", "a_bad"]


def test_public_server_only_serves_the_demos(limits, monkeypatch):
    limits(allow_public_ingest=False)
    monkeypatch.setattr(jobs, "start", lambda *_: pytest.fail("Nothing may be indexed"))
    refused = client.post("/ingest", json={"repo_url": "https://github.com/acme/demo"})
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "not_allowed"

    asked = []
    monkeypatch.setattr(chat, "run_onboarding_query", lambda query, repo_id, sha: asked.append(repo_id))
    demo = load_demos()[0]
    other = {"repo_id": "acme_demo", "commit_sha": "a" * 40}
    for repo in (other, {"repo_id": demo.repo_id, "commit_sha": "a" * 40}):
        assert ask(repo).status_code == 403
        assert client.post("/chat/stream", json=repo | {"query": "x"}).status_code == 403
        assert client.post("/brief/stream", json=repo).status_code == 403
    ask(demo.model_dump())
    assert asked == [demo.repo_id]


def test_questions_and_briefs_share_an_hourly_limit(limits, monkeypatch):
    limits(rate_limit_per_hour=2)
    now = [1000.0]
    monkeypatch.setattr(access.time, "monotonic", lambda: now[0])
    repo = {"repo_id": "a_b", "commit_sha": "a" * 40}
    request = SimpleNamespace(headers={}, client=SimpleNamespace(host="1.1.1.1"))
    access.check_query(request, **repo)
    now[0] += 600
    access.check_query(request, **repo)
    with pytest.raises(HTTPException) as refused:
        access.check_query(request, **repo)
    assert refused.value.headers == {"Retry-After": "3001"} and "51 minutes" in refused.value.detail
    request.client.host = "2.2.2.2"
    access.check_query(request, **repo)
    request.client.host = "1.1.1.1"
    now[0] += 3000
    access.check_query(request, **repo)


def test_every_paid_endpoint_is_limited(limits, monkeypatch):
    limits(rate_limit_per_hour=1)
    monkeypatch.setattr(access.limiter, "wait_time", lambda *_: 30)
    body = {"repo_id": "a_b", "commit_sha": "a" * 40, "query": "x"}
    for path in ("/chat", "/chat/stream", "/brief/stream"):
        response = client.post(path, json=body)
        assert response.status_code == 429 and response.headers["retry-after"] == "31"
        assert response.json()["error"]["code"] == "rate_limited"
        assert "in 1 minute." in response.json()["error"]["message"]


@pytest.mark.parametrize("headers, settings, expected", [
    ({"x-forwarded-for": "6.6.6.6"}, {}, "9.9.9.9"),  # not behind a proxy, so it is made up
    ({"x-forwarded-for": "6.6.6.6, 1.2.3.4"}, {"trusted_proxies": 1}, "1.2.3.4"),
    ({"x-forwarded-for": "6.6.6.6, 1.2.3.4, 10.0.0.1"}, {"trusted_proxies": 2}, "1.2.3.4"),
    ({"x-visitor-chain": "1.2.3.4"}, {}, "9.9.9.9"),
    ({"x-visitor-chain": "1.2.3.4", "x-ui-secret": "wrong"}, {"ui_secret": "s"}, "9.9.9.9"),
    ({"x-visitor-chain": "1.2.3.4", "x-ui-secret": ""}, {"ui_secret": ""}, "9.9.9.9"),
    ({"x-visitor-chain": "6.6.6.6, 1.2.3.4, 10.0.0.1", "x-ui-secret": "s"},
     {"ui_secret": "s", "ui_trusted_proxies": 1}, "1.2.3.4"),
    ({"x-forwarded-for": "2001:db8:1:2:3::4"}, {"trusted_proxies": 1}, "2001:db8:1:2::/64"),
    ({"x-forwarded-for": "::ffff:1.2.3.4"}, {"trusted_proxies": 1}, "1.2.3.4"),
    ({"x-forwarded-for": "nonsense"}, {"trusted_proxies": 1}, "unknown"),
])
def test_visitors_cannot_fake_their_address(headers, settings, expected):
    request = SimpleNamespace(headers=headers, client=SimpleNamespace(host="9.9.9.9"))
    assert access.visitor(request, Settings(**settings)) == expected


def test_old_addresses_are_forgotten(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(access, "MAX_TRACKED", 3)
    monkeypatch.setattr(access.time, "monotonic", lambda: now[0])
    limiter = access.RateLimiter()
    for key in "abc":
        limiter.wait_time(key, 5)
    now[0] = 4000
    limiter.wait_time("d", 5)
    assert list(limiter._seen) == ["d"]
