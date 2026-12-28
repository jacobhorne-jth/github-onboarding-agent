import json
from datetime import date

import pytest

from agent import brief as brief_module
from agent.brief import SECTIONS, _query, collect_facts, generate_adoption_brief
from agent.config import Settings
from agent.errors import ModelError
from agent.llm import ModelReply, ToolCall
from agent.repository import RepoSnapshot, sync_repository
from tests.fakes import FakeEmbedder, call

READ = call("read_file_range", file_path="src/greeter.py", start_line=3, end_line=4)
GOOD = "It returns a greeting for the name [src/greeter.py:3-4]"


class BriefModel:
    """Answers every section, except those listed as failing or without evidence."""

    def __init__(self, failing=(), empty=(), reasons=(("Clear purpose", "purpose"),) * 2):
        self.failing, self.empty, self.reasons = failing, empty, reasons
        self.verdict_input = None

    def complete(self, messages, tools, tool_choice, timeout_s):
        if tools[0]["name"] == "submit_verdict":
            self.verdict_input = json.loads(messages[1]["content"])
            reasons = [{"text": text, "section": section} for text, section in self.reasons]
            args = json.dumps({"verdict": "good_candidate", "reasons": reasons})
            return ModelReply("", [ToolCall("v", "submit_verdict", args)], 10, 2)
        key = next(k for k, s in SECTIONS.items() if messages[1]["content"].startswith(s.query))
        if key in self.failing:
            raise ModelError("Model down.")
        if len(messages) == 2:
            return ModelReply("", [READ], 10, 2)
        text = "INSUFFICIENT_EVIDENCE: Nothing found." if key in self.empty else GOOD
        return ModelReply(text, [], 10, 2)


@pytest.fixture
def write(snapshot, store, repos_dir):
    def write(model, on_event=None):
        return generate_adoption_brief(
            snapshot.repo_id, snapshot.commit_sha, settings=Settings(repos_dir=repos_dir),
            llm=model, store=store, embedder=FakeEmbedder(), on_event=on_event,
        )

    return write


def test_complete_brief(write):
    events = []
    brief = write(BriefModel(), events.append)
    assert [s.key for s in brief.sections] == list(SECTIONS)
    assert all(s.result.citations for s in brief.sections)
    assert brief.verdict == "good_candidate" and brief.reasons[0].section == "purpose"
    assert brief.token_usage["total_tokens"] == 6 * 24 + 12
    finished = [e for e in events if e.type == "section_finished"]
    assert [e.done for e in finished] == [1, 2, 3, 4, 5, 6] and events[-1].type == "writing_verdict"


def test_gaps_are_shown_and_kept_out_of_the_verdict(write):
    model = BriefModel(failing=["risks"], empty=["license"], reasons=[("No license", "license"), ("Useful", "purpose")])
    brief = write(model)
    sections = {s.key: s for s in brief.sections}
    assert sections["risks"].error == "Model down." and sections["license"].result.abstained
    assert set(model.verdict_input["findings"]) == {"purpose", "maturity", "testing", "activity"}
    assert [r.section for r in brief.reasons] == ["purpose"]


def test_no_verdict_without_enough_findings(write):
    model = BriefModel(empty=["purpose", "maturity", "testing"])
    assert write(model).verdict == "not_enough_evidence" and model.verdict_input is None


def test_verdict_with_only_unsupported_reasons_is_dropped(write):
    brief = write(BriefModel(reasons=[("Invented", "security"), ("Invented", "speed")]))
    assert brief.verdict == "not_enough_evidence" and not brief.reasons


def test_total_failure_is_raised(write):
    with pytest.raises(ModelError):
        write(BriefModel(failing=list(SECTIONS)))


def test_facts_are_counted_from_git(upstream, repos_dir):
    upstream.commit("Add tests", {"tests/test_greeter.py": "x = 1\n", "LICENSE": "MIT\n"})
    sha = sync_repository(upstream.ref, repos_dir)
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        facts = collect_facts(snap)
    assert (facts.total_commits, facts.commits_last_year, facts.authors_last_year) == (2, 2, 1)
    assert (facts.source_files, facts.test_files, facts.license_file) == (1, 1, "LICENSE")


def test_an_old_last_commit_overrules_the_verdict(write, monkeypatch):
    class Later(date):
        @classmethod
        def today(cls):
            return cls(date.today().year + 3, 1, 1)

    monkeypatch.setattr(brief_module, "date", Later)
    model = BriefModel(reasons=[("Clear purpose", "purpose"), ("Very active", "activity")])
    brief = write(model)
    assert brief.verdict == "adopt_with_care"
    assert [r.section for r in brief.reasons] == ["activity", "purpose"]
    assert "more than a year ago" in brief.reasons[0].text
    assert "commits_last_year" not in model.verdict_input["numbers"]


def test_changelog_without_dates_points_to_the_newest_version(upstream, repos_dir):
    log = "# Changelog\n\n## 5.0.0 (unreleased)\n\n* 3.11 support\n\n## 4.25.0\n\n## 4.24.0\n\n* a\n* b\n* c\n* Moved on 2024-01-02\n"
    upstream.commit("Add log", {"CHANGELOG.md": log, "lib/demo/version.rb": "x\n", "lib/conversion.rb": "x\n"})
    sha = sync_repository(upstream.ref, repos_dir)
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        hint = _query(SECTIONS["maturity"], snap).partition("Start by reading: ")[2]
    assert hint.startswith("CHANGELOG.md, lib/demo/version.rb\nCHANGELOG.md has no release dates.")
    assert "on line 7." in hint


def test_questions_name_the_files_that_exist(upstream, repos_dir):
    upstream.commit("Add files", {"CHANGES.md": "2.0\nUnreleased\n1.0\nReleased 2026-01-02\n", "pyproject.toml": "x\n", "uv.lock": "x\n",
                                  "docs/api.md": "x\n", ".github/workflows/tests.yaml": "x\n"})
    sha = sync_repository(upstream.ref, repos_dir)
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        hints = {key: _query(s, snap).partition("Start by reading: ")[2] for key, s in SECTIONS.items()}
    assert hints["maturity"].startswith("CHANGES.md, pyproject.toml\nThe first date in CHANGES.md is on line 4.")
    assert hints["risks"] == "CHANGES.md"
    assert hints["license"] == "pyproject.toml" and hints["activity"] == ""
    assert hints["testing"] == ".github/workflows/ci.yml, .github/workflows/tests.yaml, pyproject.toml"
