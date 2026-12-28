"""Checks that an answer cites only evidence the tools actually returned.

This proves that a citation is real, not that it supports the statement.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field

from .models import Citation, CommitCitation
from .repository import CommitInfo, RepoSnapshot
from .tools import ToolOutput

# Allows one level of nested brackets for paths such as app/[id]/page.tsx.
_BRACKET = re.compile(r"\[((?:[^\[\]\n]|\[[^\[\]\n]*\])+)\]")
_FILE = re.compile(r"(?:^|[,;]\s*)([^,;\n]+?):(?:L)?(\d+)(?:\s*[-\u2013]\s*(?:L)?(\d+))?(?=\s*(?:[,;]|$))")
_COMMIT = re.compile(r"\bcommit\s+([0-9a-f]{7,40})\b")
_FENCE = re.compile(r"^\s*```.*?^\s*```[^\n]*$", re.DOTALL | re.MULTILINE)
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


@dataclass
class Evidence:
    """Every line and commit the tools have shown so far."""

    lines: dict[str, set[int]] = field(default_factory=lambda: defaultdict(set))
    commits: dict[str, CommitInfo] = field(default_factory=dict)

    def add(self, output: ToolOutput) -> None:
        for path, numbers in output.lines.items():
            self.lines[path] |= numbers
        self.commits.update({c.sha: c for c in output.commits})


@dataclass
class GroundingReport:
    citations: list[Citation]
    commit_citations: list[CommitCitation]
    invalid: list[str]
    uncited: list[str]

    @property
    def has_support(self) -> bool:
        return bool(self.citations or self.commit_citations) and not self.invalid


def normalize(answer: str) -> str:
    """Remove code formatting around citations so they are recognized."""
    answer = re.sub(r"`(\[[^`\n]+:\d+(?:-\d+)?\])`", r"\1", answer)
    return re.sub(r"\[`([^`\n]+)`\]", r"[\1]", answer).strip()


def find_references(text: str) -> tuple[list[tuple[str, int, int]], list[str]]:
    """Return the (path, start, end) and commit references cited in the text."""
    text = _INLINE_CODE.sub("", _FENCE.sub("", text))
    files, commits = [], []
    for group in _BRACKET.findall(text):
        commits += _COMMIT.findall(group)
        for path, start, end in _FILE.findall(group):
            files.append((path.strip(), int(start), int(end or start)))
    return files, commits


def split_blocks(answer: str) -> list[str]:
    """Split into paragraphs and list items. A code block joins the text before it."""
    blocks: list[str] = []
    fenced = after_blank = False
    for line in answer.split("\n"):
        is_fence = line.lstrip().startswith("```")
        if fenced or is_fence:
            fenced = fenced != is_fence
            joins = True
        else:
            joins = not (after_blank or _LIST_ITEM.match(line) or line.startswith("#"))
        if blocks and joins:
            blocks[-1] += f"\n{line}"
        else:
            blocks.append(line)
        after_blank = not fenced and not line.strip()
        if blocks[-1].startswith("#") and not is_fence:
            after_blank = True
    return blocks


def needs_citation(block: str) -> bool:
    """Whether a block makes a statement, unlike a heading or a lead-in."""
    text = _FENCE.sub("", block).strip()
    if not text or text.startswith("#") or text.endswith(":"):
        return False
    is_bold_heading = re.fullmatch(r"(?:\d+[.)]\s+)?\*\*[^*]+\*\*", text)
    return not is_bold_heading and len(text.split()) > 3


def _is_supported(evidence: Evidence, snapshot: RepoSnapshot, path: str, start: int, end: int) -> bool:
    seen = evidence.lines.get(path)
    if not seen or not 1 <= start <= end:
        return False
    lines = snapshot.read_lines(path) or []
    if end > len(lines):
        return False
    # Blank lines at the edge of a result are not worth rejecting.
    return any(n in seen for n in range(start, end + 1)) and all(
        n in seen or not lines[n - 1].strip() for n in range(start, end + 1)
    )


def check(answer: str, evidence: Evidence, snapshot: RepoSnapshot) -> GroundingReport:
    citations: dict[tuple, Citation] = {}
    commits: dict[str, CommitCitation] = {}
    invalid: list[str] = []
    files, shas = find_references(answer)
    for path, start, end in dict.fromkeys(files):
        if _is_supported(evidence, snapshot, path, start, end):
            snippet = "\n".join(snapshot.read_lines(path)[start - 1 : end])
            citations[path, start, end] = Citation(
                file_path=path, start_line=start, end_line=end, snippet=snippet
            )
        else:
            invalid.append(f"{path}:{start}-{end}")
    for sha in dict.fromkeys(shas):
        match = next((c for full, c in evidence.commits.items() if full.startswith(sha)), None)
        if match:
            commits[match.sha] = CommitCitation(
                sha=match.sha, author=match.author, date=match.date, subject=match.subject
            )
        else:
            invalid.append(f"commit {sha}")
    uncited = [b for b in split_blocks(answer) if needs_citation(b) and not any(find_references(b))]
    return GroundingReport(list(citations.values()), list(commits.values()), invalid, uncited)


def remove_uncited(answer: str) -> str:
    kept = [b for b in split_blocks(answer) if not needs_citation(b) or any(find_references(b))]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
