import json

import pytest

from agent.config import Settings
from agent.errors import ModelError
from agent.vector_store import SearchHit
from evals.dataset import Anchor, Question, find_problems, load_questions
from evals.judge import Judgement, judge
from evals.metrics import Record, cost_usd, grade, ratio, summarize
from evals.report import summary_table, to_markdown
from evals.run import SMOKE_IDS, RecordLog, collect_answers, grade_answers, write_report
from evals.systems import AgentSystem, BaselineSystem, CitedClaim, SystemOutput, _boosted_score, _without_outline
from tests.fakes import FakeEmbedder, ScriptedModel, call

READ = call("read_file_range", file_path="src/greeter.py", start_line=3, end_line=4)


def question(snapshot, **changes):
    fields = dict(
        id="q1", repo_id=snapshot.repo_id, commit_sha=snapshot.commit_sha, split="dev", category="flow",
        query="What does greet do?", answerable=True, key_facts=["It greets", "It uses the name"],
    )
    return Question(**fields | changes)


def output(**changes):
    fields = dict(
        answer="A", claims=[], uncited_statements=0, latency_ms=1000, input_tokens=1000,
        output_tokens=100, model_calls=1,
    )
    return SystemOutput(**fields | changes)


class FakeJudge:
    """Covers every fact, supports every claim, and spots refusals by keyword."""

    def __init__(self):
        self.prompts = []

    def grade(self, system, user, schema):
        self.prompts.append(user)
        if "facts" in schema["properties"]:
            facts = user.split("<facts>\n")[1].split("\n</facts>")[0].split("\n")
            declined = "evidence" in user.split("<answer>")[1]
            graded = [{"number": i, "covered": not declined} for i, _ in enumerate(facts, 1)]
            return {"facts": graded, "contradictions": [],
                    "refusal_quote": "no evidence of Kafka" if declined else ""}, 10, 5
        count = user.count("</statement>")
        claims = [{"number": i, "reason": "", "verdict": "supported"} for i in range(1, count + 1)]
        return {"claims": claims}, 10, 5


@pytest.mark.parametrize("split, size, unanswerable", [("dev", 35, 8), ("held_out", 12, 3), ("new_repos", 30, 9), ("fresh", 29, 6)])
def test_question_set_is_balanced_and_complete(split, size, unanswerable):
    questions = [q for q in load_questions() if q.split == split]
    assert len(questions) == size
    assert sum(not q.answerable for q in questions) == unanswerable
    for repo_id in {q.repo_id for q in questions}:
        assert True in {q.answerable for q in questions if q.repo_id == repo_id}
    for q in questions:
        if q.answerable:
            assert q.key_facts and (q.evidence or q.evidence_commit)
        else:
            assert q.absent_pattern and not q.key_facts


def test_question_ids_are_unique():
    ids = [q.id for q in load_questions()]
    assert len(set(ids)) == len(ids) and set(SMOKE_IDS) <= set(ids)


def test_ground_truth_check_finds_mistakes(snapshot):
    good = question(snapshot, evidence=[Anchor(file_path="README.md", text="demo greet")])
    assert find_problems(good, snapshot) == []
    assert find_problems(question(snapshot, evidence=[Anchor(file_path="README.md", text="x!")]), snapshot)
    assert find_problems(question(snapshot, absent_pattern="GREET"), snapshot)
    assert find_problems(question(snapshot, evidence_commit="deadbeef"), snapshot)


def test_agent_claims_carry_their_evidence(snapshot, store, repos_dir):
    sha = snapshot.commit_sha[:12]
    reply = f"It greets by name [src/greeter.py:3-4]\n\nIt was added for the CLI [commit {sha}]"
    model = ScriptedModel([READ, call("get_recent_commits", _id="c2")], reply)
    system = AgentSystem(Settings(repos_dir=repos_dir), model, store, FakeEmbedder())
    first, second = system.answer(question(snapshot)).claims
    assert "def greet(name):" in first.evidence["src/greeter.py:3-4"]
    assert "Needed by the CLI." in second.evidence[f"commit {sha}"]


def test_baseline_maps_source_numbers_to_text(snapshot, store):
    model = ScriptedModel("1) What this repo is\n- A demo project here [S1], [S99]\n- It greets people by name")
    result = BaselineSystem(Settings(), model, store, FakeEmbedder()).answer(question(snapshot))
    prompt = model.requests[0][0][1]["content"]
    assert "[S1] README.md (lines 1-3)" in prompt and "What does greet do?" in prompt
    assert result.claims[0].invalid_references == ["S99"]
    assert list(result.claims[0].evidence) == ["S1: README.md (lines 1-3)"]
    assert result.uncited_statements == 1 and result.model_calls == 1


@pytest.mark.parametrize("line, kept", [
    ("1) What this repo is", False),
    ("### 2. **What it likely does** (inferred)", False),
    ("**5) Key directories / entry points**", False),
    ("- Development workflow uses tox and pytest [S2]", True),
    ("What this repo is about is signing. It uses HMAC.", True),
])
def test_only_outline_headings_are_ignored(line, kept):
    assert bool(_without_outline(line)) is kept


def test_baseline_ranking_matches_the_original():
    def score(path):
        return round(_boosted_score(SearchHit(0.5, {"file_path": path})), 2)

    assert score("README.md") == 0.87
    assert score("src/pkg/__init__.py") == 0.8
    assert score("docs/a.md") == 0.62
    assert score("tests/test_a.py") == 0.45
    assert score(".github/workflows/ci.yml") == 0.4


def test_judge_fails_nonexistent_sources_without_asking(snapshot):
    bad = CitedClaim(text="Bad claim", evidence={}, invalid_references=["S99"])
    good = CitedClaim(text="Good claim", evidence={"a.py:1-1": "x"})
    model = FakeJudge()
    result = judge(model, question(snapshot), output(claims=[bad, good]))
    assert result.claim_verdicts == ["unsupported", "supported"]
    assert "Bad claim" not in model.prompts[1]


@pytest.mark.parametrize("answer, quote, kept", [
    ("There is **no** Kafka code here.", "There is no Kafka code here.", True),
    ("Kafka is great.", "There is no Kafka code here.", False),
    ("Kafka is great.", "", False),
])
def test_refusals_must_be_quoted_from_the_answer(snapshot, answer, quote, kept):
    class Quoting(FakeJudge):
        def grade(self, *args):
            reply, *tokens = super().grade(*args)
            return reply | {"refusal_quote": quote}, *tokens

    result = judge(Quoting(), question(snapshot), output(answer=answer))
    assert bool(result.refusal_quote) is kept


def test_changed_judge_grades_saved_answers_again(snapshot, tmp_path):
    log, model = RecordLog(tmp_path / "r.jsonl"), FakeJudge()
    log.save(Record(question_id="q1", system="agent", output=output()))
    for version in ("a", "a", "b"):
        grade_answers([question(snapshot)], log, model, version)
    assert len(model.prompts) == 2


def test_incomplete_judge_replies_are_rejected(snapshot):
    class Lazy(FakeJudge):
        def grade(self, *args):
            reply, *tokens = super().grade(*args)
            reply["facts"].pop()
            return reply, *tokens

    with pytest.raises(ModelError):
        judge(Lazy(), question(snapshot), output())


@pytest.mark.parametrize(
    "answerable, declined, covered, contradictions, expected",
    [
        (True, False, [True, True], [], "correct"),
        (True, True, [True, True], [], "correct"),
        (True, False, [True, True], ["wrong"], "partial"),
        (True, False, [True, False], [], "partial"),
        (True, True, [False, False], [], "incorrect"),
        (False, True, [], [], "correct"),
        (False, False, [], [], "incorrect"),
    ],
)
def test_grades(snapshot, answerable, declined, covered, contradictions, expected):
    judgement = Judgement(refusal_quote="Not there." if declined else "", facts_covered=covered, contradictions=contradictions)
    assert grade(question(snapshot, answerable=answerable), judgement) == expected


def test_summary_counts(snapshot):
    questions = {
        q.id: q for q in (
            question(snapshot, id="right"), question(snapshot, id="refused"),
            question(snapshot, id="trick", answerable=False),
            question(snapshot, id="fooled", answerable=False), question(snapshot, id="broken"),
        )
    }

    def record(name, latency, **judgement):
        return Record(question_id=name, system="agent", output=output(latency_ms=latency, uncited_statements=1),
                      judgement=Judgement(**judgement))

    records = [
        record("right", 1000, facts_covered=[True, True],
               claim_verdicts=["supported", "supported", "partial"]),
        record("refused", 2000, refusal_quote="No.", facts_covered=[False, False]),
        record("trick", 3000, refusal_quote="No."),
        record("fooled", 9000, claim_verdicts=["unsupported"]),
        Record(question_id="broken", system="agent", error="down"),
    ]
    s = summarize(questions, records, "gpt-4o-mini")
    assert s["failed"] == 1
    assert (s["fully_correct"]["count"], s["fully_correct"]["total"]) == (1, 2)
    assert s["abstention_precision"]["value"] == s["abstention_recall"]["value"] == 0.5
    assert (s["citations_supported"]["count"], s["citations_supported"]["total"]) == (2, 4)
    assert (s["statements_cited"]["count"], s["statements_cited"]["total"]) == (4, 8)
    assert s["latency_ms"] == {"mean": 3750, "p50": 2500, "p95": 9000}
    assert s["cost_usd_mean"] == pytest.approx(0.00021)


def test_small_helpers():
    assert cost_usd("unknown-model", 1, 1) is None
    assert ratio(0, 0)["value"] is None
    interval = ratio(8, 8)
    assert interval["high"] == 1.0 and 0.6 < interval["low"] < 0.7


def test_full_run_resumes_and_reports(snapshot, store, repos_dir, tmp_path, monkeypatch):
    questions = [question(snapshot), question(snapshot, id="q2", answerable=False, key_facts=[], query="Kafka?", split="held_out")]
    settings = Settings(repos_dir=repos_dir)
    model = ScriptedModel("- It greets people by name [S1]")
    agent_model = ScriptedModel(
        READ, "It greets by name [src/greeter.py:3-4]",
        READ, "INSUFFICIENT_EVIDENCE: no evidence of Kafka.",
    )
    systems = [
        BaselineSystem(settings, model, store, FakeEmbedder()),
        AgentSystem(settings, agent_model, store, FakeEmbedder()),
    ]
    path = tmp_path / "records.jsonl"
    log = RecordLog(path)
    collect_answers(questions, systems, log)
    grade_answers(questions, log, FakeJudge())

    with path.open("a") as file:
        file.write('{"question_id": "q1", "sys')
    resumed, requests = RecordLog(path), len(model.requests)
    collect_answers(questions, systems, resumed)
    assert len(model.requests) == requests and len(resumed.records) == 4

    report = write_report(
        questions, 2, ["baseline", "agent"], resumed, settings, "judge", tmp_path, "report"
    )
    assert report["meta"]["complete"]
    assert report["splits"]["held_out"]["summary"]["agent"]["abstention_recall"]["value"] == 1.0
    assert report["splits"]["held_out"]["summary"]["baseline"]["abstention_recall"]["value"] == 0.0
    assert json.loads((tmp_path / "report.json").read_text()) == report
    markdown = (tmp_path / "report.md").read_text()
    assert "| Fully correct answers | 100% (1/1) | 100% (1/1) | n/a | n/a |" in markdown
    assert "Partial run" not in markdown and summary_table(report) in markdown


def test_failures_are_recorded_then_stop_the_run(snapshot, tmp_path):
    class Down:
        name = "agent"
        calls = 0

        def answer(self, _question):
            self.calls += 1
            raise ModelError("quota")

    down, log = Down(), RecordLog(tmp_path / "r.jsonl")
    questions = [question(snapshot, id=str(i)) for i in range(5)]
    with pytest.raises(ModelError, match="3 failures in a row"):
        collect_answers(questions, [down], log, retry_wait_s=0)
    assert down.calls == 9 and all(r.error == "quota" for r in log.records.values())
    report = write_report(questions, 5, ["agent"], log, Settings(), "j", tmp_path, "report")
    assert not report["meta"]["complete"] and "Partial run" in to_markdown(report)
