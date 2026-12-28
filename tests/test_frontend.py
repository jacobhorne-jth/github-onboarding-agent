import importlib
import json

import pytest
import requests
import streamlit as st
from streamlit.testing.v1 import AppTest

from agent.demos import load_demos
from agent.repository import RepoRef
from frontend.formatting import brief_markdown, event_line, link_citations, numbered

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
EVENT = {"type": "tool_finished", "step": 1, "result": RESULT["tool_trace"][0]}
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


BRIEF = {
    "repo_id": "acme_demo",
    "commit_sha": SHA,
    "facts": {"last_commit_date": "2026-01-02", "total_commits": 1200, "commits_last_year": 30,
              "authors_last_year": 4, "source_files": 9, "test_files": 5, "license_file": None},
    "sections": [
        {"key": "purpose", "title": "Purpose", "result": RESULT, "error": None},
        {"key": "license", "title": "License", "error": None,
         "result": {**RESULT, "abstained": True, "answer": "No license.", "citations": []}},
        {"key": "risks", "title": "Risks", "result": None, "error": "Model down."},
    ],
    "verdict": "adopt_with_care",
    "reasons": [{"text": "It works", "section": "purpose"}],
    "total_latency_ms": 9000,
    "token_usage": {"total_tokens": 5000},
}


def test_brief_markdown_keeps_links_and_gaps():
    text = brief_markdown(BRIEF)
    assert "## Adopt with care" in text and "- It works (Purpose)" in text
    assert URL in text and "none found" in text
    assert "Not enough evidence. No license." in text and "could not be checked: Model down." in text


def test_live_trace_lines():
    line = event_line(EVENT)
    assert "**read_file_range** `file_path='src/a.py'`" in line and "3 ms" in line
    tricky = {**EVENT["result"], "args": {"pattern": "`a`\n# b"}, "ok": False}
    assert "\n" not in event_line({**EVENT, "result": tricky})
    assert event_line({"type": "thinking", "step": 0}) is None


def test_demo_file_is_valid():
    demos = load_demos()
    assert len({demo.repo_id for demo in demos}) == len(demos) >= 2
    for demo in demos:
        assert RepoRef.from_id(demo.repo_id) and len(demo.commit_sha) == 40
        assert 3 <= len(demo.prompts) <= 4


@pytest.fixture
def app(monkeypatch):
    monkeypatch.delenv("UI_SECRET", raising=False)
    replies = {
        "/health": {"public_ingest": True},
        "/demos": [{"repo_id": "acme_demo", "commit_sha": SHA, "description": "Demo",
                    "prompts": ["How does it work?"], "ready": True}],
        "/stream": [{"type": "event", "data": EVENT}, {"type": "result", "data": RESULT}],
    }

    class Response:
        def __init__(self, body):
            self.ok, self.status_code, self._body = "error" not in body, 502, body

        def json(self):
            return self._body

        def iter_lines(self):
            return (json.dumps(line).encode() for line in self._body)

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            pass

    sent = []

    def request(method, url, headers, **_kwargs):
        sent.append(headers)
        reply = replies["/" + url.rsplit("/", 1)[-1]]
        if isinstance(reply, Exception):
            raise reply
        return Response(reply)

    monkeypatch.setattr(requests, "request", request)
    monkeypatch.syspath_prepend("frontend")
    app = AppTest.from_file("../frontend/streamlit_app.py", default_timeout=20)
    app.replies, app.sent = replies, sent
    st.cache_data.clear()
    return app


def test_starter_prompt_shows_answer_sources_and_trace(app):
    app.run()
    next(b for b in app.button if b.label == "How does it work?").click().run()
    assert not app.exception
    assert any(URL in m.value for m in app.markdown)
    labels = {e.label for e in app.expander}
    assert {"Agent reasoning & tool calls (1)", "Verified sources (1)"} <= labels


def test_abstention_is_visible(app):
    result = {**RESULT, "abstained": True, "answer": "No Kafka.", "citations": []}
    app.replies["/stream"] = [{"type": "result", "data": result}]
    app.run().chat_input[0].set_value("Kafka?").run()
    assert "No Kafka." in app.warning[0].value


def test_chat_errors_are_readable(app):
    error = {"code": "model_unavailable", "message": "Model down."}
    replies = {
        "Model down.": [{"type": "event", "data": EVENT}, {"type": "error", "data": error}],
        "Refused.": {"error": {"code": "x", "message": "Refused."}},
        "The server stopped before finishing. Try again.": [{"type": "event", "data": EVENT}],
    }
    app.run()
    for message, reply in replies.items():
        app.replies["/stream"] = reply
        app.chat_input[0].set_value("x").run()
        assert app.error[0].value == message and not app.exception


def test_offline_backend_does_not_crash_the_page(app):
    import requests

    app.replies["/demos"] = requests.ConnectionError()
    app.run()
    assert "not reachable" in app.warning[0].value and not app.exception


def test_brief_page(app):
    progress = {"type": "section_finished", "title": "Purpose", "done": 1, "total": 6, "has_evidence": True}
    app.replies["/stream"] = [{"type": "event", "data": progress}, {"type": "result", "data": BRIEF}]
    app.run()
    app.segmented_control[0].set_value("Adoption brief").run()
    next(b for b in app.button if b.label == "Write the brief").click().run()
    assert not app.exception
    assert "Adopt with care" in app.warning[0].value and "It works" in app.warning[0].value
    assert [m.value for m in app.metric] == ["2026-01-02", "30", "4", "5 / 9"]
    assert any("Model down." in i.value for i in app.info)


def test_evaluation_page_works_without_the_api(app, monkeypatch, tmp_path):
    evaluation = importlib.import_module("evaluation")  # the name the app imports it by
    before = json.loads((evaluation.RESULTS_DIR / "before-fixes.json").read_text())
    split = {"summary": before["summary"], "questions": before["questions"]}
    report = {"meta": before["meta"], "splits": {"dev": split, "held_out": split}}
    (tmp_path / "report.json").write_text(json.dumps(report))
    (tmp_path / "before-fixes.json").write_text(json.dumps(before))
    monkeypatch.setattr(evaluation, "RESULTS_DIR", tmp_path)
    app.replies["/demos"] = requests.ConnectionError()
    app.run()
    app.segmented_control[0].set_value("Evaluation").run()
    assert not app.exception
    table = app.table[0].value
    assert list(table.columns)[-1] == "Dev: agent before fixes" and len(table) == 8
    assert "67% (18/27)" in table.to_string()
    assert len(app.expander) > 30
    everything = len(app.expander)

    added = {"meta": before["meta"], "splits": {"new_repos": split}}
    (tmp_path / "report-new-repos.json").write_text(json.dumps(added))
    app.run()
    assert not app.exception
    assert list(app.table[0].value.columns)[1:] == ["New repos: baseline", "New repos: agent"]
    assert list(app.table[1].value.columns)[-1] == "Dev: agent before fixes"

    app.toggle[0].set_value(True).run()
    assert not app.exception and len(app.expander) < everything


def test_indexing_is_hidden_when_the_server_does_not_allow_it(app):
    app.run()
    assert any(e.label == "Index another repository" for e in app.expander)
    app.replies["/health"] = {"public_ingest": False}
    st.cache_data.clear()
    app.run()
    assert not app.exception
    assert not any(e.label == "Index another repository" for e in app.expander)


def test_visitor_address_is_sent_only_with_a_secret(app, monkeypatch):
    app.run()
    assert app.sent and not any(app.sent)
    monkeypatch.setenv("UI_SECRET", "s")
    context = type(st.context)
    monkeypatch.setattr(context, "headers", property(lambda _: {"X-Forwarded-For": "1.2.3.4"}))
    monkeypatch.setattr(context, "ip_address", property(lambda _: "10.0.0.1"))
    app.run()
    next(b for b in app.button if b.label == "How does it work?").click().run()
    assert app.sent[-1] == {"X-UI-Secret": "s", "X-Visitor-Chain": "1.2.3.4, 10.0.0.1"}
