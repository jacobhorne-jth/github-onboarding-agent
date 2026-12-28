"""Read-only code navigation tools bound to one repository commit.

The repository and commit are fixed when the toolbox is created and are not tool
arguments, so a tool call cannot reach another repository or commit.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import get_close_matches

from pydantic import BaseModel, Field, ValidationError

from .embeddings import Embedder
from .errors import AgentError
from .indexing import namespace_for
from .repository import CommitInfo, RepoSnapshot
from .vector_store import SearchHit, VectorStore

MIN_READ_LINES = 80
MAX_READ_LINES = 200
MAX_LINE_CHARS = 400
MAX_TREE_ENTRIES = 150
MAX_MATCHES = 40
MAX_BODY_CHARS = 500
MAX_OUTPUT_CHARS = 20_000


class SemanticSearchArgs(BaseModel):
    query: str = Field(min_length=1, description="What the code or documentation does or explains.")
    top_k: int = Field(6, ge=1, le=12)


class ReadFileRangeArgs(BaseModel):
    file_path: str = Field(description="Path from the repository root.")
    start_line: int = Field(ge=0)
    end_line: int = Field(
        ge=0,
        description=f"Short ranges are extended to {MIN_READ_LINES} lines, long ones cut at {MAX_READ_LINES}.",
    )


class ListRepoTreeArgs(BaseModel):
    path: str = Field("", description="Directory from the repository root. Empty for the root.")
    max_depth: int = Field(2, ge=1, le=6)


class SearchSymbolOrTextArgs(BaseModel):
    pattern: str = Field(min_length=1, max_length=300, description="Regular expression.")


class GetRecentCommitsArgs(BaseModel):
    file_path: str | None = Field(None, description="Only commits that touched this file or directory.")
    limit: int = Field(5, ge=1, le=20)


@dataclass
class ToolOutput:
    """What the model reads, plus the evidence it was shown."""

    content: str
    summary: str
    ok: bool = True
    lines: dict[str, set[int]] = field(default_factory=lambda: defaultdict(set))
    commits: list[CommitInfo] = field(default_factory=list)


def _failure(message: str) -> ToolOutput:
    return ToolOutput(content=f"Error: {message}", summary=message, ok=False)


def _plural(count: int, noun: str) -> str:
    if count == 1:
        return f"1 {noun}"
    return f"{count} {noun}{'es' if noun.endswith('ch') else 's'}"


def _clip(text: str, limit: int = MAX_LINE_CHARS) -> str:
    return text if len(text) <= limit else f"{text[:limit]} [cut]"


def is_test(path: str) -> bool:
    return bool(re.search(r"(^|/)(tests?|testing|__tests__|spec)/|(^|/)test_|[._](test|spec)\.", path))


def is_implementation(path: str) -> bool:
    """Whether a path is source code rather than documentation, tests or examples."""
    is_doc = path.lower().endswith((".md", ".rst", ".txt"))
    return not is_doc and not is_test(path) and not re.match(r"(docs?|examples?)/", path)


def _prefer_implementation(hits: list[SearchHit], top_k: int) -> list[SearchHit]:
    """Take the best hits, reserving half for code, which prose often outranks."""
    code = [h for h in hits if is_implementation(h.metadata["file_path"])][: (top_k + 1) // 2]
    others = [h for h in hits if h not in code][: top_k - len(code)]
    return sorted(code + others, key=lambda h: h.score, reverse=True)


class Toolbox:
    def __init__(self, snapshot: RepoSnapshot, store: VectorStore, embedder: Embedder):
        self._snapshot = snapshot
        self._store = store
        self._embedder = embedder
        self._tools = {
            "semantic_search": (self.semantic_search, SemanticSearchArgs),
            "read_file_range": (self.read_file_range, ReadFileRangeArgs),
            "list_repo_tree": (self.list_repo_tree, ListRepoTreeArgs),
            "search_symbol_or_text": (self.search_symbol_or_text, SearchSymbolOrTextArgs),
            "get_recent_commits": (self.get_recent_commits, GetRecentCommitsArgs),
        }

    def specs(self) -> list[dict]:
        """Name, description and JSON schema of each tool."""
        return [
            {"name": name, "description": tool.__doc__, "parameters": args.model_json_schema()}
            for name, (tool, args) in self._tools.items()
        ]

    def run(self, name: str, args: dict) -> ToolOutput:
        """Run a tool. Failures come back as output so the agent can adapt."""
        if name not in self._tools:
            return _failure(f"Unknown tool '{name}'.")
        tool, schema = self._tools[name]
        try:
            return tool(**schema.model_validate(args).model_dump())
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in exc.errors()
            )
            return _failure(f"Invalid arguments. {problems}")
        except AgentError as exc:
            return _failure(str(exc))

    def semantic_search(self, query: str, top_k: int = 6) -> ToolOutput:
        """Find code and documentation by meaning. Best for concepts and behaviour.

        At least half of the results are implementation code when there is any.
        """
        namespace = namespace_for(self._snapshot.repo_id, self._snapshot.commit_sha)
        found = self._store.query(namespace, self._embedder.embed_query(query), top_k * 4)
        hits = _prefer_implementation(found, top_k)
        output = ToolOutput(content="", summary="")
        blocks = []
        for hit in hits:
            if sum(map(len, blocks)) > MAX_OUTPUT_CHARS:
                break
            meta = hit.metadata
            block = self._show(
                output, meta["file_path"], int(meta["start_line"]), int(meta["end_line"])
            )
            if block:
                blocks.append(block)
        output.content = "\n\n".join(blocks) or "No results."
        output.summary = f"{_plural(len(blocks), 'chunk')} from {_plural(len(output.lines), 'file')}"
        return output

    def read_file_range(self, file_path: str, start_line: int, end_line: int) -> ToolOutput:
        """Read exact lines of a file. Ask for 100 to 200 lines at once, since steps are limited."""
        lines = self._snapshot.read_lines(file_path)
        if lines is None:
            return _failure(self._missing(file_path))
        start_line = max(start_line, 1)
        if end_line < start_line:
            return _failure("end_line is before start_line.")
        if start_line > len(lines):
            return _failure(f"{file_path} has only {_plural(len(lines), 'line')}.")
        # Models ask for a few lines at a time, which wastes the limited steps.
        end = max(end_line, start_line + MIN_READ_LINES - 1)
        end = min(end, len(lines), start_line + MAX_READ_LINES - 1)
        output = ToolOutput(content="", summary="")
        output.content = self._show(output, file_path, start_line, end)
        end = max(output.lines[file_path])
        output.summary = f"{file_path}:{start_line}-{end}"
        if end < len(lines):
            output.content += f"\n[file continues to line {len(lines)}]"
        return output

    def list_repo_tree(self, path: str = "", max_depth: int = 2) -> ToolOutput:
        """List files and directories. Use it to get oriented."""
        root = path.strip().removeprefix("./").strip("/")
        root = "" if root == "." else root
        prefix = f"{root}/" if root else ""
        files: list[str] = []
        folders: dict[str, int] = defaultdict(int)
        for file_path in self._snapshot.files:
            if not file_path.startswith(prefix):
                continue
            parts = file_path[len(prefix):].split("/")
            if len(parts) <= max_depth:
                files.append(file_path)
            else:
                folders[prefix + "/".join(parts[:max_depth]) + "/"] += 1
        entries = sorted(files + [f"{d} ({_plural(n, 'file')})" for d, n in folders.items()])
        if not entries:
            return _failure(f"No directory '{path}' at this commit.")
        content = "\n".join(entries[:MAX_TREE_ENTRIES])
        if len(entries) > MAX_TREE_ENTRIES:
            content += f"\n[{len(entries) - MAX_TREE_ENTRIES} more entries; list a subdirectory]"
        return ToolOutput(content, f"{len(entries)} entries under {root or 'the root'}")

    def search_symbol_or_text(self, pattern: str) -> ToolOutput:
        """Search all files with a regular expression. Best for names and error messages.

        Case is ignored if there is no exact match.
        """
        found = self._snapshot.grep(pattern) or self._snapshot.grep(pattern, ignore_case=True)
        matches = sorted(found, key=lambda m: (not is_implementation(m.path), m.path, m.line))
        if not matches:
            return ToolOutput(
                "No matches in any file of the repository, even ignoring case. If the question "
                "is about something by this name, it does not exist at this commit.",
                "0 matches",
            )
        shown = matches[:MAX_MATCHES]
        output = ToolOutput(
            content="\n".join(f"{m.path}:{m.line}: {_clip(m.text)}" for m in shown),
            summary=f"{_plural(len(matches), 'match')} in "
            f"{_plural(len({m.path for m in matches}), 'file')}",
        )
        for match in shown:
            output.lines[match.path].add(match.line)
        if len(matches) > len(shown):
            output.content += f"\n[{len(matches) - len(shown)} more matches; use a narrower pattern]"
        return output

    def get_recent_commits(self, file_path: str | None = None, limit: int = 5) -> ToolOutput:
        """Show commit history, newest first. Use it for when or why something changed."""
        commits = self._snapshot.commits(file_path or None, limit)
        if not commits:
            return _failure(f"No commits touch '{file_path}'.")
        content = "\n\n".join(
            f"commit {c.sha[:12]} | {c.date} | {c.author}\n{c.subject}"
            + (f"\n{_clip(c.body, MAX_BODY_CHARS)}" if c.body else "")
            for c in commits
        )
        return ToolOutput(content, _plural(len(commits), "commit"), commits=commits)

    def _show(self, output: ToolOutput, path: str, start: int, end: int) -> str:
        """Format lines with their numbers and record them as seen."""
        lines = self._snapshot.read_lines(path)
        if lines is None:
            return ""
        body: list[str] = []
        size = 0
        for number in range(start, min(end, len(lines)) + 1):
            row = f"{number}: {_clip(lines[number - 1])}"
            size += len(row)
            if body and size > MAX_OUTPUT_CHARS:
                break
            body.append(row)
        if not body:
            return ""
        last = start + len(body) - 1
        output.lines[path].update(range(start, last + 1))
        return "\n".join([f"{path}:{start}-{last}", *body])

    def _missing(self, path: str) -> str:
        by_name: dict[str, list[str]] = defaultdict(list)
        for file_path in self._snapshot.files:
            by_name[file_path.rsplit("/", 1)[-1]].append(file_path)
        names = get_close_matches(path.rsplit("/", 1)[-1], by_name, n=3)
        similar = [p for name in names for p in by_name[name] if p != path][:3]
        hint = f" Similar paths: {', '.join(similar)}." if similar else ""
        return f"'{path}' is not a text file at this commit.{hint}"
