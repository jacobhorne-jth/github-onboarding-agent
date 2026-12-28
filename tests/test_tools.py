import pytest

from agent.errors import VectorStoreError
from agent.repository import RepoSnapshot, sync_repository
from agent.tools import MAX_READ_LINES, MIN_READ_LINES, Toolbox, _prefer_implementation, is_test
from agent.vector_store import InMemoryVectorStore, SearchHit
from tests.fakes import FakeEmbedder


def test_semantic_search_returns_numbered_lines(toolbox):
    out = toolbox.run("semantic_search", {"query": "greet name hello", "top_k": 1})
    assert out.content.startswith("src/greeter.py:3-4\n3: def greet(name):")
    assert out.lines == {"src/greeter.py": {3, 4}}


def test_read_file_range_clamps_to_the_file(toolbox):
    out = toolbox.run("read_file_range", {"file_path": "README.md", "start_line": 3, "end_line": 99})
    assert out.content == "README.md:3-3\n3: Run `demo greet`."
    assert out.lines == {"README.md": {3}}


def test_short_reads_are_extended(upstream, repos_dir):
    upstream.commit("Big file", {"big.txt": "row\n" * 1000})
    sha = sync_repository(upstream.ref, repos_dir)
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        tools = Toolbox(snap, InMemoryVectorStore(), FakeEmbedder())
        out = tools.run("read_file_range", {"file_path": "big.txt", "start_line": 0, "end_line": 5})
    assert out.summary == f"big.txt:1-{MIN_READ_LINES}"


def test_read_file_range_limits_length(upstream, repos_dir):
    upstream.commit("Big file", {"big.txt": "row\n" * 1000})
    sha = sync_repository(upstream.ref, repos_dir)
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        tools = Toolbox(snap, InMemoryVectorStore(), FakeEmbedder())
        out = tools.run("read_file_range", {"file_path": "big.txt", "start_line": 1, "end_line": 1000})
    assert len(out.lines["big.txt"]) == MAX_READ_LINES
    assert "continues to line 1000" in out.content


@pytest.mark.parametrize(
    "name, args, message",
    [
        ("read_file_range", {"file_path": "greeter.py", "start_line": 1, "end_line": 2}, "src/greeter.py"),
        ("read_file_range", {"file_path": "README.rst", "start_line": 1, "end_line": 2}, "README.md"),
        ("read_file_range", {"file_path": "../../etc/passwd", "start_line": 1, "end_line": 2}, "not a text"),
        ("read_file_range", {"file_path": "README.md", "start_line": 50, "end_line": 60}, "only 3 lines"),
        ("read_file_range", {"file_path": "README.md", "start_line": 3, "end_line": 1}, "before"),
        ("read_file_range", {"file_path": "README.md"}, "start_line"),
        ("list_repo_tree", {"path": "nope"}, "No directory"),
        ("get_recent_commits", {"file_path": "nope.py"}, "No commits"),
        ("delete_repo", {}, "Unknown tool"),
    ],
)
def test_failures_are_explained_and_give_no_evidence(toolbox, name, args, message):
    out = toolbox.run(name, args)
    assert not out.ok and message in out.content
    assert not out.lines and not out.commits


def test_list_repo_tree_depth(toolbox):
    assert "src/ (1 file)" in toolbox.run("list_repo_tree", {"max_depth": 1}).content
    assert toolbox.run("list_repo_tree", {"path": "./src/"}).content == "src/greeter.py"


def test_search_finds_exact_text(toolbox):
    out = toolbox.run("search_symbol_or_text", {"pattern": r"def greet\("})
    assert out.content == "src/greeter.py:3: def greet(name):"
    assert out.summary == "1 match in 1 file"
    assert toolbox.run("search_symbol_or_text", {"pattern": "kafka"}).ok


def test_search_ignores_case_only_without_an_exact_match(toolbox):
    assert toolbox.run("search_symbol_or_text", {"pattern": "DEF GREET"}).summary == "1 match in 1 file"
    missing = toolbox.run("search_symbol_or_text", {"pattern": "kafka"})
    assert "does not exist" in missing.content


def test_semantic_search_reserves_room_for_code():
    def hit(path, score):
        return SearchHit(score, {"file_path": path})

    hits = [hit("docs/a.md", 0.9), hit("tests/test_a.py", 0.8), hit("README.md", 0.7),
            hit("examples/x.py", 0.6), hit("src/a.py", 0.5), hit("src/b.py", 0.4), hit("src/c.py", 0.3)]
    chosen = [h.metadata["file_path"] for h in _prefer_implementation(hits, 4)]
    assert chosen == ["docs/a.md", "tests/test_a.py", "src/a.py", "src/b.py"]
    assert len(_prefer_implementation(hits[:4], 4)) == 4


def test_recent_commits(toolbox):
    out = toolbox.run("get_recent_commits", {"file_path": "src/greeter.py"})
    assert "Add greeter\nNeeded by the CLI." in out.content
    assert len(out.commits) == 1


def test_first_commit_is_the_one_that_introduced_the_code(upstream, repos_dir, store):
    upstream.commit("Mention wave in the readme", {"README.md": "# Demo\n\nSoon: wave_hand\n"})
    added = upstream.commit("Add wave", {"src/wave.py": "def wave_hand():\n    pass\n"})
    upstream.commit("Use wave", {"src/greeter.py": "from wave import wave_hand\nwave_hand()\n"})
    sha = sync_repository(upstream.ref, repos_dir)
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        tools = Toolbox(snap, store, FakeEmbedder())
        assert tools.run("find_first_commits", {"text": "wave_hand"}).commits[0].sha == added
        assert tools.run("find_first_commits", {"file_path": "src/wave.py"}).commits[0].sha == added
        assert not tools.run("find_first_commits", {"text": "no such name"}).ok
        assert not tools.run("find_first_commits", {}).ok


def test_search_is_scoped_to_the_commit(upstream, repos_dir, store):
    upstream.commit("Add farewell", {"src/bye.py": "def farewell():\n    pass\n"})
    sha = sync_repository(upstream.ref, repos_dir)
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        tools = Toolbox(snap, store, FakeEmbedder())
        assert tools.run("semantic_search", {"query": "greet"}).content == "No results."
        assert tools.run("search_symbol_or_text", {"pattern": "farewell"}).lines


def test_vector_store_outage_becomes_tool_output(snapshot):
    class Down(InMemoryVectorStore):
        def query(self, *args):
            raise VectorStoreError("The Pinecone query request failed.")

    out = Toolbox(snapshot, Down(), FakeEmbedder()).run("semantic_search", {"query": "x"})
    assert not out.ok and "Pinecone" in out.content


@pytest.mark.parametrize("path, expected", [
    ("spec/models/user_spec.rb", True), ("src/user.spec.ts", True), ("js/json.test.ts", True),
    ("app/models/user.rb", False), ("lib/spec_helpers.rb", False), ("src/specification.ts", False),
])
def test_test_files_are_recognized_in_other_languages(path, expected):
    assert is_test(path) is expected


def test_specs_expose_no_scope_arguments(toolbox):
    specs = toolbox.specs()
    assert len(specs) == 6 and all(s["description"] for s in specs)
    for spec in specs:
        assert not {"repo_id", "commit_sha"} & set(spec["parameters"]["properties"])
