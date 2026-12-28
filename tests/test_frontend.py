import pytest
from streamlit.testing.v1 import AppTest

from agent.demos import load_demos
from agent.repository import RepoRef
from frontend.formatting import link_citations, numbered

SHA = "a" * 40
CITATION = {"file_path": "src/a.py", "start_line": 9, "end_line": 10, "snippet": "x = 1\ny = 2"}
RESULT = {
    "answer": "It works [src/a.py:9-10].",
    "citations": [CITATION],
    "commit_citations": [],
    "tool_trace": [
        {"tool_name": "read_file_range", "args": {"file_path": "src/a.py"}, "latency_ms": 3.2,
         "result_summary": "src/a.py:9-10", "ok": True}
    ],
    "abstained": False,
    "steps": 2,
    "total_latency_ms": 1500,
    "token_usage": {"total_tokens": 1234},
    "repo_id": "acme_demo",
    "commit_sha": SHA,
}
URL = f"https://github.com/acme/demo/blob/{SHA}/src/a.py?plain=1#L9-L10"


def test_only_verified_citations_become_links():
    assert link_citations(RESULT) == f"It works [`src/a.py:9-10`]({URL})."
    other = "See [src/b.py:1-2], [docs](http://x.y) and items[0]."
    assert link_citations({**RESULT, "answer": other}) == other


def test_commit_links():
    commit = {"sha": "b" * 40}
    result = {**RESULT, "answer": "Added [commit bbbbbbbbbbbb].", "commit_citations": [commit]}
    assert f"[`bbbbbbb`](https://github.com/acme/demo/commit/{'b' * 40})" in link_citations(result)


def test_snippets_keep_their_line_numbers():
    assert numbered(CITATION) == " 9  x = 1\n10  y = 2"


def test_demo_file_is_valid():
    demos = load_demos()
    assert len(demos) == 2
    for demo in demos:
        assert RepoRef.from_id(demo.repo_id) and len(demo.commit_sha) == 40
        assert 3 <= len(demo.prompts) <= 4


@pytest.fixture
def app(monkeypatch):
    import requests

    replies = {
        "/demos": [{"repo_id": "acme_demo", "commit_sha": SHA, "description": "Demo",
                    "prompts": ["How does it work?"], "ready": True}],
        "/chat": RESULT,
    }

    class Response:
        def __init__(self, body):
            self.ok, self.status_code, self._body = "error" not in body, 502, body

        def json(self):
            return self._body

    def request(method, url, **_kwargs):
        reply = replies["/" + url.rsplit("/", 1)[-1]]
        if isinstance(reply, Exception):
            raise reply
        return Response(reply)

    monkeypatch.setattr(requests, "request", request)
    monkeypatch.syspath_prepend("frontend")
    app = AppTest.from_file("../frontend/streamlit_app.py", default_timeout=20)
    app.replies = replies
    import streamlit

    streamlit.cache_data.clear()
    return app


def test_starter_prompt_shows_answer_sources_and_trace(app):
    app.run()
    next(b for b in app.button if b.label == "How does it work?").click().run()
    assert not app.exception
    assert any(URL in m.value for m in app.markdown)
    labels = {e.label for e in app.expander}
    assert {"Agent reasoning & tool calls (1)", "Verified sources (1)"} <= labels


def test_abstention_is_visible(app):
    app.replies["/chat"] = {**RESULT, "abstained": True, "answer": "No Kafka.", "citations": []}
    app.run().chat_input[0].set_value("Kafka?").run()
    assert "No Kafka." in app.warning[0].value


def test_chat_errors_are_readable(app):
    app.replies["/chat"] = {"error": {"code": "model_unavailable", "message": "Model down."}}
    app.run().chat_input[0].set_value("x").run()
    assert app.error[0].value == "Model down." and not app.exception


def test_offline_backend_does_not_crash_the_page(app):
    import requests

    app.replies["/demos"] = requests.ConnectionError()
    app.run()
    assert "not reachable" in app.warning[0].value and not app.exception
