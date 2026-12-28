"""Text helpers for the UI, kept free of Streamlit so they are easy to test."""

import re
from urllib.parse import quote

_LANGUAGES = {
    "py": "python", "pyi": "python", "js": "javascript", "jsx": "jsx", "ts": "typescript",
    "tsx": "tsx", "md": "markdown", "yml": "yaml", "yaml": "yaml", "toml": "toml",
    "json": "json", "sh": "bash", "bash": "bash", "go": "go", "rs": "rust", "java": "java",
    "rb": "ruby", "c": "c", "h": "c", "cpp": "cpp", "hpp": "cpp", "cs": "csharp", "sql": "sql",
}


def repo_name(repo_id: str) -> str:
    return repo_id.replace("_", "/", 1)


def repo_url(repo_id: str) -> str:
    return f"https://github.com/{repo_name(repo_id)}"


def commit_url(repo_id: str, sha: str) -> str:
    return f"{repo_url(repo_id)}/commit/{sha}"


def citation_label(citation: dict) -> str:
    start, end = citation["start_line"], citation["end_line"]
    return f"{citation['file_path']}:{start}" + (f"-{end}" if end != start else "")


def citation_url(repo_id: str, sha: str, citation: dict) -> str:
    # Without plain=1, GitHub renders Markdown files and ignores line anchors.
    path = quote(citation["file_path"])
    lines = f"#L{citation['start_line']}-L{citation['end_line']}"
    return f"{repo_url(repo_id)}/blob/{sha}/{path}?plain=1{lines}"


def language(path: str) -> str | None:
    return _LANGUAGES.get(path.rsplit(".", 1)[-1].lower())


def numbered(citation: dict) -> str:
    width = len(str(citation["end_line"]))
    lines = citation["snippet"].split("\n")
    return "\n".join(
        f"{number:>{width}}  {line}" for number, line in enumerate(lines, citation["start_line"])
    )


def link_citations(result: dict) -> str:
    """Turn the verified citations in an answer into links to GitHub."""
    repo_id, sha = result["repo_id"], result["commit_sha"]
    links = {
        (c["file_path"], c["start_line"], c["end_line"]): (
            f"[`{citation_label(c)}`]({citation_url(repo_id, sha, c)})"
        )
        for c in result["citations"]
    }
    commits = [c["sha"] for c in result["commit_citations"]]

    def link(item: str) -> str | None:
        item = item.strip()
        if match := re.fullmatch(r"commit\s+([0-9a-f]{7,40})", item):
            full = next((s for s in commits if s.startswith(match[1])), None)
            return f"[`{match[1][:7]}`]({commit_url(repo_id, full)})" if full else None
        if match := re.fullmatch(r"(.+?):L?(\d+)(?:\s*[-\u2013]\s*L?(\d+))?", item):
            return links.get((match[1], int(match[2]), int(match[3] or match[2])))
        return None

    def replace(match: re.Match) -> str:
        parts = [link(item) for item in re.split(r"[,;]", match[1])]
        return " ".join(parts) if all(parts) else match[0]

    return re.sub(r"\[((?:[^\[\]\n]|\[[^\[\]\n]*\])+)\](?!\()", replace, result["answer"])


def format_args(args: dict) -> str:
    return ", ".join(f"{key}={value!r}" for key, value in args.items() if value not in (None, ""))


def format_latency(ms: float) -> str:
    if ms < 1:
        return "<1 ms"
    return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.1f} s"


def _code(text: str) -> str:
    """Inline code that stays intact when the text has backticks or line breaks."""
    return "`" + " ".join(text.replace("`", "'").split()) + "`"


def event_line(event: dict) -> str | None:
    """One line of the live trace, or None for events that only change the status."""
    if event["type"] == "tool_finished":
        result = event["result"]
        mark = ":material/check:" if result["ok"] else ":material/close:"
        return (
            f"{mark} **{result['tool_name']}** {_code(format_args(result['args']))} "
            f"→ {_code(result['result_summary'])} · {format_latency(result['latency_ms'])}"
        )
    if event["type"] == "revising":
        return f":material/replay: {event['detail']}"
    return None


def event_status(event: dict) -> str:
    """What the agent is doing right now."""
    if event["type"] == "tool_started":
        return f"Running {event['tool_name']}"
    if event["type"] == "verifying":
        return "Checking citations against the commit"
    if event["type"] == "thinking" and event["step"]:
        return f"Deciding what to do next (step {event['step'] + 1})"
    return "Planning the investigation" if event["type"] == "thinking" else "Working"


VERDICTS = {
    "good_candidate": "Good candidate",
    "adopt_with_care": "Adopt with care",
    "not_enough_evidence": "Not enough evidence for a verdict",
}


def section_text(section: dict) -> str:
    if section["error"]:
        return f"This section could not be checked: {section['error']}"
    if section["result"]["abstained"]:
        return f"Not enough evidence. {section['result']['answer']}"
    return link_citations(section["result"])


def brief_markdown(brief: dict) -> str:
    """The whole brief as a Markdown file with links to the evidence."""
    facts, sha = brief["facts"], brief["commit_sha"]
    titles = {s["key"]: s["title"] for s in brief["sections"]}
    parts = [
        f"# Adoption brief: {repo_name(brief['repo_id'])}",
        f"At commit [`{sha[:12]}`]({commit_url(brief['repo_id'], sha)}).",
        f"## {VERDICTS[brief['verdict']]}",
    ]
    if brief["reasons"]:
        parts.append("\n".join(f"- {r['text']} ({titles[r['section']]})" for r in brief["reasons"]))
        parts.append("The verdict was written by a model from the cited findings below.")
    parts += [
        "## Numbers from git",
        f"- Last commit: {facts['last_commit_date']}\n"
        f"- Commits in the year before it: {facts['commits_last_year']:,} by "
        f"{facts['authors_last_year']} authors, {facts['total_commits']:,} in total\n"
        f"- Source files: {facts['source_files']}, test files: {facts['test_files']}\n"
        f"- License file: {facts['license_file'] or 'none found'}",
    ]
    for section in brief["sections"]:
        parts += [f"## {section['title']}", section_text(section)]
    return "\n\n".join(parts) + "\n"
