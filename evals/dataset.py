"""The question set, and a check of its ground truth against the pinned commits."""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from agent.repository import RepoSnapshot

QUESTIONS_FILE = Path(__file__).with_name("questions.json")


class Anchor(BaseModel):
    """Text that must appear in a file for the reference answer to hold."""

    file_path: str
    text: str


class Question(BaseModel):
    """Dev questions guided changes to the agent. Held-out questions never did.

    New repos are projects and languages the agent had not seen. Their results then led to a
    second round of changes, and fresh questions were written before that round to measure it.
    """

    id: str
    repo_id: str
    commit_sha: str
    split: Literal["dev", "held_out", "new_repos", "fresh"]
    category: str
    query: str
    answerable: bool
    key_facts: list[str] = Field(default_factory=list)
    evidence: list[Anchor] = Field(default_factory=list)
    evidence_commit: str | None = None
    absent_pattern: str | None = None


def load_questions() -> list[Question]:
    data = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    return [Question(**q, commit_sha=data["commits"][q["repo_id"]]) for q in data["questions"]]


def find_problems(question: Question, snapshot: RepoSnapshot) -> list[str]:
    """Explain why a question's ground truth does not match its commit, if it does not."""
    problems = []
    for anchor in question.evidence:
        text = "\n".join(snapshot.read_lines(anchor.file_path) or [])
        if anchor.text not in text:
            problems.append(f"{anchor.file_path} does not contain {anchor.text!r}")
    if question.evidence_commit:
        history = snapshot.commits(limit=100_000)
        if not any(c.sha.startswith(question.evidence_commit) for c in history):
            problems.append(f"commit {question.evidence_commit} is not in the history")
    if question.absent_pattern:
        matches = snapshot.grep(f"(?i){question.absent_pattern}")
        problems += [f"{m.path}:{m.line} matches the absent pattern" for m in matches[:3]]
    return problems
