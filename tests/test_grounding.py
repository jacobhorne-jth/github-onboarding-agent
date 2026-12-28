import pytest

from agent.grounding import Evidence, check, normalize, remove_unverified, seen_ranges


@pytest.fixture
def evidence(toolbox):
    evidence = Evidence()
    evidence.add(toolbox.run("read_file_range", {"file_path": "src/greeter.py", "start_line": 3, "end_line": 4}))
    evidence.add(toolbox.run("get_recent_commits", {}))
    return evidence


@pytest.mark.parametrize(
    "citation, valid",
    [
        ("[src/greeter.py:3-4]", True),
        ("[src/greeter.py:3]", True),
        ("[src/greeter.py:3\u20134]", True),
        ("[src/greeter.py:3-3, src/greeter.py:4-4]", True),
        ("[src/greeter.py:2-4]", True),  # line 2 is blank
        ("[src/greeter.py:1-2]", False),  # only blank lines
        ("[src/greeter.py:3-40]", False),
        ("[src/greeter.py:4-3]", False),
        ("[README.md:1-1]", False),  # exists but was never read
        ("[src/greeter.py:3-4, README.md:1-1]", False),
        ("[commit deadbeef]", False),
        ("no citation", False),
        ("`items[a:1]`", False),
    ],
)
def test_citation_validity(snapshot, evidence, citation, valid):
    assert check(f"It greets people by name {citation}", evidence, snapshot).has_support is valid


def test_snippet_and_commit_citations(snapshot, evidence):
    sha = snapshot.commit_sha
    report = check(f"Greets [src/greeter.py:3-3]. Added [commit {sha[:12]}].", evidence, snapshot)
    assert report.citations[0].snippet == "def greet(name):"
    assert report.commit_citations[0].sha == sha


def test_code_formatted_citations_are_normalized():
    assert normalize("A `[a/b.py:1-2]` and [`c.py:3`]") == "A [a/b.py:1-2] and [c.py:3]"


def test_commit_citations_are_normalized():
    assert normalize("By Ann [commit `abc1234`], see [`x`](y)") == "By Ann [commit abc1234], see [`x`](y)"


def test_commit_facts_need_a_commit_citation(snapshot, evidence):
    text = "Dev One added the greeter module {}"
    assert check(text.format("[src/greeter.py:3-4]"), evidence, snapshot).uncredited
    assert not check(text.format(f"[commit {snapshot.commit_sha[:12]}]"), evidence, snapshot).uncredited


def test_seen_ranges(evidence):
    evidence.lines["src/greeter.py"] |= {8, 9, 12}
    assert seen_ranges(evidence, "src/greeter.py") == "3-4, 8-9, 12-12"
    assert seen_ranges(evidence, "other.py") == ""


def test_only_invalid_paragraphs_and_empty_sections_are_removed(snapshot, evidence):
    answer = (
        "## Greeting\n\nIt greets a person by name [src/greeter.py:3-4]\n\n"
        "It also sends an email afterwards [src/greeter.py:70-80]\n\n"
        "## Storage\n\nSaved in these places:\n- A database that stores greetings [db.py:1-2]"
    )
    assert remove_unverified(answer, evidence, snapshot) == (
        "## Greeting\n\nIt greets a person by name [src/greeter.py:3-4]"
    )


def test_paths_with_brackets_are_parsed(snapshot, evidence):
    assert check("Page is here now [app/[id]/page.tsx:1-2]", evidence, snapshot).invalid == [
        "app/[id]/page.tsx:1-2"
    ]


ANSWER = """## How it works

It greets a person by name [src/greeter.py:3-4]

```python
items[a:1]

more = 1
```

Steps to follow:
- Call the greet function first [src/greeter.py:3-3]
- This one has no source at all
  and continues here

**Notes**

Trust me on this last part."""


def test_uncited_statements_are_found_and_removed(snapshot, evidence):
    report = check(ANSWER, evidence, snapshot)
    assert report.has_support
    assert [b.split("\n")[0] for b in report.uncited] == [
        "- This one has no source at all",
        "Trust me on this last part.",
    ]
    cleaned = remove_unverified(ANSWER, evidence, snapshot)
    assert "no source" not in cleaned and "continues" not in cleaned and "Trust me" not in cleaned
    assert "more = 1\n```" in cleaned and "Call the greet" in cleaned


def test_every_line_named_in_a_citation_is_checked(snapshot, evidence):
    answer = normalize("It greets [src/greeter.py:3, 4]. See `[src/greeter.py:3-4; 900]`.")
    assert answer == "It greets [src/greeter.py:3, src/greeter.py:4]. See [src/greeter.py:3-4, src/greeter.py:900]."
    assert check(answer, evidence, snapshot).invalid == ["src/greeter.py:900-900"]


def test_lead_ins_without_content_are_removed(snapshot, evidence):
    cited = "It returns a greeting for the name [src/greeter.py:3-4]"
    answer = (
        f"## Details:\n\nIt works like this:\n\n- **Input**:\n  - This item has no citation at all\n"
        f"- **Output**:\n  - {cited}\n\nThe commands it runs are:\n- This one is not cited either\n\n{cited}"
    )
    assert remove_unverified(answer, evidence, snapshot) == (
        f"## Details:\n\nIt works like this:\n\n- **Output**:\n  - {cited}\n\n{cited}"
    )
