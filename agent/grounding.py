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
_LINES = re.compile(r"\s*L?\d+(?:\s*[-\u2013]\s*L?\d+)?\s*")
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
    uncredited: list[str]  # name a commit or its author without citing the commit
    statements: list[str]

    @property
    def only_framing_uncited(self) -> bool:
        """Whether just an introduction or summary around cited statements lacks a citation."""
        inner = self.statements[1:-1]
        return len(self.uncited) < len(self.statements) and not any(b in inner for b in self.uncited)

    @property
    def has_support(self) -> bool:
        return bool(self.citations or self.commit_citations) and not self.invalid


def normalize(answer: str) -> str:
    """Write citations in one form, so that every line they name is checked."""
    answer = re.sub(r"`(\[[^`\n]+:\d+[\d\s,;-]*\])`", r"\1", answer)

    def plain(match: re.Match) -> str:
        text = match[0].replace("`", "")
        if _FILE.search(text[1:-1]):
            return f"[{_repeat_path(text[1:-1])}]"
        return text if _COMMIT.search(text) else match[0]

    return _BRACKET.sub(plain, answer).strip()


def _repeat_path(group: str) -> str:
    """Turn "a.py:3, 10-12" into "a.py:3, a.py:10-12"."""
    path, items = None, []
    for item in re.split(r"[,;]\s*", group):
        if match := _FILE.fullmatch(item):
            path = match[1].strip()
        elif path and _LINES.fullmatch(item):
            item = f"{path}:{item.strip()}"
        items.append(item)
    return ", ".join(items)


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
    blocks = [b for b in split_blocks(answer) if needs_citation(b)]
    return GroundingReport(
        citations=list(citations.values()),
        commit_citations=list(commits.values()),
        invalid=invalid,
        uncited=[b for b in blocks if not any(find_references(b))],
        uncredited=[b for b in blocks if _names_uncited_commit(b, evidence)],
        statements=blocks,
    )


def _names_uncited_commit(block: str, evidence: Evidence) -> bool:
    if find_references(block)[1]:
        return False
    return any(
        c.sha[:7] in block or re.search(rf"\b{re.escape(c.author)}\b", block)
        for c in evidence.commits.values()
    )


def seen_ranges(evidence: Evidence, path: str) -> str:
    """The lines of a file that tools have shown, such as "10-24, 40-52"."""
    ranges: list[list[int]] = []
    for number in sorted(evidence.lines.get(path, ())):
        if ranges and number == ranges[-1][1] + 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    return ", ".join(f"{start}-{end}" for start, end in ranges)


def remove_unverified(answer: str, evidence: Evidence, snapshot: RepoSnapshot) -> str:
    """Drop statements with a missing or invalid citation, and headings left empty."""
    kept: list[str] = []
    for block in split_blocks(answer):
        if needs_citation(block) and not check(block, evidence, snapshot).has_support:
            continue
        if block.startswith("#"):
            _drop_empty_section(kept)
        kept.append(block)
    _drop_empty_section(kept)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(_without_empty_lead_ins(kept))).strip()


def _without_empty_lead_ins(blocks: list[str]) -> list[str]:
    """Drop lines such as "Platforms:" when nothing they introduce is left."""
    kept: list[str] = []
    following = None
    for block in reversed(blocks):
        if block.strip():
            is_lead_in = block.rstrip().endswith(":") and not block.startswith("#")
            if is_lead_in and not any(find_references(block)) and not _introduces(block, following):
                continue
            following = block
        kept.append(block)
    return kept[::-1]


def _introduces(lead_in: str, following: str | None) -> bool:
    if following is None or following.startswith("#"):
        return False
    if not _LIST_ITEM.match(lead_in):
        return bool(_LIST_ITEM.match(following))
    indent = len(following) - len(following.lstrip())
    return indent > len(lead_in) - len(lead_in.lstrip())


def _drop_empty_section(blocks: list[str]) -> None:
    while blocks and not needs_citation(blocks[-1]):
        blocks.pop()
