"""The two systems under test, behind one interface."""

import re
import time

from pydantic import BaseModel, Field

from agent.config import Settings
from agent.embeddings import Embedder
from agent.errors import NotIndexedError
from agent.grounding import find_references, needs_citation, split_blocks
from agent.indexing import namespace_for
from agent.llm import ChatModel
from agent.repository import RepoRef, RepoSnapshot
from agent.runner import run_onboarding_query
from agent.vector_store import SearchHit, VectorStore

from .dataset import Question


_OUTLINE_HEADING = re.compile(
    r"^[\s#*]*(?:\d[.)]\s*)?[\s*]*(?:What this repo is|What it likely does|How to run it locally"
    r"|Development workflow|Key directories|Suggested first tasks)[^.\[]*$",
    re.IGNORECASE,
)


class CitedClaim(BaseModel):
    """A statement and the text of everything it cites."""

    text: str
    evidence: dict[str, str]
    invalid_references: list[str] = Field(default_factory=list)


class SystemOutput(BaseModel):
    answer: str
    claims: list[CitedClaim]
    uncited_statements: int
    latency_ms: float
    input_tokens: int
    output_tokens: int
    model_calls: int
    tool_calls: int = 0
    stop_reason: str | None = None


class AgentSystem:
    """The tool-using agent, called through its public entry point."""

    name = "agent"

    def __init__(self, settings: Settings, llm: ChatModel, store: VectorStore, embedder: Embedder):
        self._settings = settings
        self._services = {"llm": llm, "store": store, "embedder": embedder}

    def answer(self, question: Question) -> SystemOutput:
        result = run_onboarding_query(
            question.query, question.repo_id, question.commit_sha,
            settings=self._settings, **self._services,
        )
        claims, uncited = [], 0
        if not result.abstained:
            snippets = {
                (c.file_path, c.start_line, c.end_line): c.snippet for c in result.citations
            }
            commits = self._commit_texts(question, [c.sha for c in result.commit_citations])
            for block in split_blocks(result.answer):
                files, shas = find_references(block)
                evidence = {f"{p}:{s}-{e}": snippets[p, s, e] for p, s, e in files}
                evidence |= {
                    f"commit {sha}": text
                    for sha in shas
                    for full, text in commits.items()
                    if full.startswith(sha)
                }
                if evidence:
                    claims.append(CitedClaim(text=block.strip(), evidence=evidence))
                elif needs_citation(block):
                    uncited += 1
        return SystemOutput(
            answer=result.answer,
            claims=claims,
            uncited_statements=uncited,
            latency_ms=result.total_latency_ms,
            input_tokens=result.token_usage["input_tokens"],
            output_tokens=result.token_usage["output_tokens"],
            model_calls=result.steps,
            tool_calls=len(result.tool_trace),
            stop_reason=result.stop_reason,
        )

    def _commit_texts(self, question: Question, shas: list[str]) -> dict[str, str]:
        if not shas:
            return {}
        ref = RepoRef.from_id(question.repo_id)
        with RepoSnapshot.open(ref, question.commit_sha, self._settings.repos_dir) as snapshot:
            return {
                c.sha: f"{c.date} by {c.author}: {c.subject}\n{c.body}"
                for c in snapshot.commits(limit=100_000)
                if c.sha in shas
            }


class BaselineSystem:
    """The original single-shot pipeline: fixed queries, path boosts, one prompt.

    The queries, ranking, prompt and source count are those of the first version.
    It searches the current index, which helps it: the first version truncated
    chunks when embedding and storing them.
    """

    name = "baseline"

    def __init__(self, settings: Settings, llm: ChatModel, store: VectorStore, embedder: Embedder):
        self._llm, self._store, self._embedder = llm, store, embedder

    def answer(self, question: Question) -> SystemOutput:
        started = time.perf_counter()
        hits = self._retrieve(namespace_for(question.repo_id, question.commit_sha), question.query)
        if not hits:
            raise NotIndexedError(f"{question.repo_id} has not been indexed yet.")
        sources = hits[:14]
        reply = self._llm.complete(
            [
                {"role": "system", "content": BASELINE_SYSTEM},
                {"role": "user", "content": _baseline_prompt(question.query, sources)},
            ],
            [], "none", 90.0,
        )
        latency_ms = (time.perf_counter() - started) * 1000

        claims, uncited = [], 0
        for block in split_blocks(_without_outline(reply.text)):
            numbers = _source_numbers(block)
            if numbers:
                claims.append(_baseline_claim(block, numbers, sources))
            elif needs_citation(block):
                uncited += 1
        return SystemOutput(
            answer=reply.text,
            claims=claims,
            uncited_statements=uncited,
            latency_ms=round(latency_ms, 1),
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            model_calls=1,
        )

    def _retrieve(self, namespace: str, question: str) -> list[SearchHit]:
        queries = [
            question,
            f"{question}\nFind the purpose/overview/description of the project.",
            f"{question}\nFind how to run/install/setup this project.",
            f"{question}\nFind how to test/lint/format and dev workflow.",
            "Project purpose module docstring overview package description __init__",
            "Entry points main app create_app cli console_scripts",
            "src/ package architecture key modules",
        ]
        hits: dict[tuple, SearchHit] = {}
        for query in queries:
            for hit in self._store.query(namespace, self._embedder.embed_query(query), 18):
                hits.setdefault((hit.metadata["file_path"], int(hit.metadata["start_line"])), hit)
        return sorted(hits.values(), key=_boosted_score, reverse=True)[:18]


def _label(hit: SearchHit) -> str:
    meta = hit.metadata
    return f"{meta['file_path']} (lines {int(meta['start_line'])}-{int(meta['end_line'])})"


def _without_outline(answer: str) -> str:
    """Blank out the headings the prompt demands, which are not statements."""
    return "\n".join(
        "" if _OUTLINE_HEADING.match(line) else line for line in answer.split("\n")
    )


def _source_numbers(text: str) -> list[int]:
    groups = re.findall(r"\[([^\[\]\n]*)\]", text)
    return sorted({int(n) for group in groups for n in re.findall(r"\bS(\d+)\b", group)})


def _baseline_claim(block: str, numbers: list[int], sources: list[SearchHit]) -> CitedClaim:
    valid = [n for n in numbers if 1 <= n <= len(sources)]
    return CitedClaim(
        text=block.strip(),
        evidence={f"S{n}: {_label(sources[n - 1])}": sources[n - 1].metadata["text"] for n in valid},
        invalid_references=[f"S{n}" for n in numbers if n not in valid],
    )


def _boosted_score(hit: SearchHit) -> float:
    path = hit.metadata["file_path"].lower()
    name = path.rsplit("/", 1)[-1]
    is_readme = name in {"readme.md", "readme.rst", "readme.txt"}
    score = hit.score
    if path.startswith("src/"):
        score += 0.20
    if name == "__init__.py":
        score += 0.10
    if path.startswith(("flask/", "app/", "backend/")):
        score += 0.05
    if is_readme:
        score += 0.25
    if is_readme or path.startswith(("docs/", "doc/")):
        score += 0.12
    if path in {"pyproject.toml", "setup.cfg", "setup.py"}:
        score += 0.10
    if path.startswith((".devcontainer/", ".github/", ".circleci/", ".gitlab/", "devcontainer/")):
        score -= 0.10
    if path.startswith(("tests/", ".repos/")):
        score -= 0.05
    return score


BASELINE_SYSTEM = "You are a GitHub repo onboarding assistant. Use only provided sources."


def _baseline_prompt(question: str, sources: list[SearchHit]) -> str:
    context = "\n\n".join(
        f"[S{i}] {_label(hit)}\n{hit.metadata['text'].strip()}"
        for i, hit in enumerate(sources, start=1)
    )
    return f"""You are a GitHub repo onboarding assistant.

Goal: Answer the user question using the repository contents, even if there is no README.

Use ONLY the sources below. Do not ask the user to read the README; if README content is present in sources, summarize it.

User question: {question}

Sources:
{context}

Output format (use these headings):
1) What this repo is
2) What it likely does (inferred from code/config if no explicit description)
3) How to run it locally (only if present in sources)
4) Development workflow (tests/lint/format/CI if present)
5) Key directories / entry points (prioritize src/ and package code, not tooling folders)
6) Suggested first tasks for a new contributor (3 bullets)

Rules:
- If you infer something, say \u201cLikely:\u201d and cite the source(s) that support the inference.
- Cite sources like [S1], [S2] at the end of each statement/bullet.
- Prefer core code paths (src/, package modules) over tooling (devcontainer, CI) unless asked.
"""
