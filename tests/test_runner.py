import subprocess
import sys

import pytest

from agent.config import Settings
from agent.errors import ModelError, NotIndexedError
from agent.indexing import index_snapshot
from agent.repository import RepoSnapshot, sync_repository
from agent.runner import run_onboarding_query
from agent.vector_store import InMemoryVectorStore
from tests.fakes import FakeEmbedder, ScriptedModel, call

READ = call("read_file_range", file_path="src/greeter.py", start_line=3, end_line=4)
GOOD = "It returns a greeting for the name [src/greeter.py:3-4]"
BAD = "It returns a greeting for the name [src/greeter.py:90-99]"


@pytest.fixture
def ask(snapshot, store, repos_dir):
    def ask(*replies, **settings):
        model = ScriptedModel(*replies)
        result = run_onboarding_query(
            "What does greet do?", snapshot.repo_id, snapshot.commit_sha,
            settings=Settings(repos_dir=repos_dir, **settings),
            llm=model, store=store, embedder=FakeEmbedder(),
        )
        return result, model

    return ask


def test_answer_with_trace_and_usage(ask, snapshot):
    result, model = ask(call("semantic_search", query="greet"), READ, GOOD)
    assert result.answer == GOOD and not result.abstained
    assert result.citations[0].snippet.startswith("def greet(name):")
    assert [e.tool_name for e in result.tool_trace] == ["semantic_search", "read_file_range"]
    assert result.tool_trace[1].args["start_line"] == 3
    assert result.token_usage == {"input_tokens": 30, "output_tokens": 6, "total_tokens": 36}
    assert result.commit_sha == snapshot.commit_sha
    assert [choice for _, choice in model.requests] == ["required", "auto", "auto"]


def test_agent_can_abstain(ask):
    result, _ = ask(
        call("search_symbol_or_text", pattern="kafka"),
        "INSUFFICIENT_EVIDENCE: No Kafka code was found.",
    )
    assert result.abstained and result.stop_reason == "insufficient_evidence"
    assert result.answer == "No Kafka code was found." and result.citations == []


@pytest.mark.parametrize("ending", [".", " regarding Kafka."])
def test_refusal_does_not_start_in_the_middle_of_a_sentence(ask, ending):
    search = call("search_symbol_or_text", pattern="kafka")
    result, _ = ask(search, f"I found no Kafka code, so INSUFFICIENT_EVIDENCE{ending}")
    assert result.abstained and result.answer.startswith("I could not find enough evidence")


def test_bad_citation_is_corrected_once(ask):
    result, model = ask(READ, BAD, GOOD)
    assert result.answer == GOOD
    assert "src/greeter.py:90-99" in model.requests[-1][0][-1]["content"]


def test_repeated_bad_citations_abstain(ask):
    result, _ = ask(READ, BAD)
    assert result.abstained and result.stop_reason == "unverified_citations"
    assert "90-99" not in result.answer and result.steps == 4


def test_invalid_paragraph_is_removed_only_after_two_retries(ask):
    mixed = f"{GOOD}\n\nIt also logs every single call [src/greeter.py:90-99]"
    result, model = ask(READ, mixed)
    assert result.answer == GOOD and not result.abstained
    assert result.steps == 4 and [c.end_line for c in result.citations] == [4]
    assert "(you have seen lines 3-4)" in model.requests[-1][0][-1]["content"]


def test_agent_is_shown_the_functions_it_did_not_read(upstream, repos_dir):
    helper = "\n" * 100 + "def polish_text(text):\n    return text.strip()\n"
    upstream.commit("Add shout", {"src/shout.py": "def shout(text):\n    return polish_text(text)\n" + helper})
    sha = sync_repository(upstream.ref, repos_dir)
    store = InMemoryVectorStore()
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        index_snapshot(snap, store, FakeEmbedder())
    first = "It returns the polished text [src/shout.py:1-2]"
    full = "It strips the text before returning it [src/shout.py:103-104]"
    model = ScriptedModel(
        call("read_file_range", file_path="src/shout.py", start_line=1, end_line=2), first,
        call("read_file_range", file_path="src/shout.py", start_line=100, end_line=104), full,
    )
    result = run_onboarding_query(
        "What does shout do?", upstream.ref.repo_id, sha, settings=Settings(repos_dir=repos_dir),
        llm=model, store=store, embedder=FakeEmbedder(),
    )
    prompt = model.requests[2][0][-1]["content"]
    assert "src/shout.py:103: def polish_text(text):" in prompt and "What does shout do?" in prompt
    assert result.answer == full and result.steps == 4


def test_answer_from_docs_alone_is_sent_back_once(ask):
    docs = call("read_file_range", file_path="README.md", start_line=1, end_line=3)
    from_docs = "It is a demo project with a command [README.md:1-3]"
    result, model = ask(docs, from_docs, READ, GOOD)
    assert result.answer == GOOD
    assert "not read the implementation" in model.requests[2][0][-1]["content"]
    result, _ = ask(docs, from_docs)
    assert result.answer == from_docs and result.steps == 3


def test_quick_refusal_is_sent_back_once(ask):
    refusal = "INSUFFICIENT_EVIDENCE: Nothing found."
    result, model = ask(call("search_symbol_or_text", pattern="kafka"), refusal)
    assert result.abstained and result.steps == 3
    assert "only made a few searches" in model.requests[-1][0][-1]["content"]


def test_uncited_summary_is_removed_without_a_retry(ask):
    result, _ = ask(READ, f"{GOOD}\n\nIt is also very fast in production.")
    assert result.answer == GOOD and result.steps == 2


def test_uncited_statement_is_removed_after_two_retries(ask):
    result, _ = ask(READ, f"{GOOD}\n\nIt is also very fast in production.\n\n{GOOD}")
    assert result.answer == f"{GOOD}\n\n{GOOD}" and result.steps == 4


@pytest.mark.parametrize("max_steps", [1, 2, 3, 8])
def test_endless_tool_calls_stop_at_the_cap(ask, max_steps):
    result, model = ask(READ, max_steps=max_steps)
    assert result.abstained and result.steps <= max_steps
    assert len(model.requests) == result.steps


def test_time_limit(ask):
    result, model = ask(READ, max_run_seconds=0)
    assert result.abstained and result.stop_reason == "time_limit" and not model.requests


def test_malformed_and_excess_tool_calls_do_not_crash(ask):
    from agent.llm import ToolCall

    broken = [ToolCall("a", "read_file_range", "{oops"), ToolCall("b", "nope", "[]")]
    flood = [call("list_repo_tree", _id=str(i)) for i in range(9)]
    result, model = ask(broken, flood, READ, GOOD)
    assert result.answer == GOOD
    assert [e.ok for e in result.tool_trace] == [False, False] + [True] * 6
    messages = model.requests[-1][0]
    called = [c["id"] for m in messages for c in m.get("tool_calls", [])]
    assert called == [m["tool_call_id"] for m in messages if m["role"] == "tool"]


def test_events_follow_the_run(snapshot, store, repos_dir):
    def run(on_event):
        return run_onboarding_query(
            "What does greet do?", snapshot.repo_id, snapshot.commit_sha,
            settings=Settings(repos_dir=repos_dir), llm=ScriptedModel(READ, BAD, GOOD),
            store=store, embedder=FakeEmbedder(), on_event=on_event,
        )

    events = []
    result = run(events.append)
    assert [e.type for e in events] == [
        "thinking", "tool_started", "tool_finished", "thinking", "verifying", "revising",
        "thinking", "verifying",
    ]
    assert events[2].result == result.tool_trace[0]

    def stop(_event):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(stop)


def test_model_errors_reach_the_caller(ask):
    with pytest.raises(ModelError):
        ask(ModelError("down"))


def test_unindexed_commit_is_reported(snapshot, repos_dir):
    with pytest.raises(NotIndexedError):
        run_onboarding_query(
            "x", snapshot.repo_id, snapshot.commit_sha, settings=Settings(repos_dir=repos_dir),
            llm=ScriptedModel(GOOD), store=InMemoryVectorStore(), embedder=FakeEmbedder(),
        )


def test_core_does_not_import_the_api_or_ui():
    code = "import sys, agent.runner; print({'fastapi', 'streamlit', 'backend'} & set(sys.modules))"
    assert subprocess.check_output([sys.executable, "-c", code], text=True).strip() == "set()"
