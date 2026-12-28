import shutil

import pytest

from agent.errors import InvalidRepositoryError, RepositoryUnavailableError
from agent.repository import RepoRef, RepoSnapshot, sync_repository


def test_url_parsing():
    ref = RepoRef.from_url("https://github.com/pallets/click.git")
    assert ref == RepoRef("pallets_click", "https://github.com/pallets/click.git")
    assert RepoRef.from_url("https://github.com/a-b/c_d/").repo_id == "a-b_c_d"


@pytest.mark.parametrize(
    "url",
    ["", "http://github.com/a/b", "https://evil.com/a/b", "https://github.com/a",
     "https://github.com/a/b/tree/main", "https://github.com/a/b%20c", "file:///etc/passwd"],
)
def test_bad_urls_are_rejected(url):
    with pytest.raises(InvalidRepositoryError):
        RepoRef.from_url(url)


def test_snapshot_is_unaffected_by_newer_commits(upstream, repos_dir):
    old = sync_repository(upstream.ref, repos_dir)
    upstream.commit("Rewrite greeter", {"src/greeter.py": "def greet():\n    pass\n"})
    new = sync_repository(upstream.ref, repos_dir)
    assert old != new
    with RepoSnapshot.open(upstream.ref, old, repos_dir) as snap:
        assert snap.read_lines("src/greeter.py")[2] == "def greet(name):"
        assert snap.grep("def greet")[0].line == 3
        assert [c.subject for c in snap.commits()] == ["Add greeter"]
    with RepoSnapshot.open(upstream.ref, new, repos_dir) as snap:
        assert len(snap.commits("src/greeter.py")) == 2


def test_missing_branch_is_an_error_not_a_fallback(upstream, repos_dir):
    with pytest.raises(RepositoryUnavailableError, match="nope"):
        sync_repository(upstream.ref, repos_dir, "nope")


def test_branch_names_with_slashes(upstream, repos_dir):
    upstream.repo.git.checkout("-b", "feat/x")
    sha = upstream.commit("Branch work", {"x.py": "x = 1\n"})
    assert sync_repository(upstream.ref, repos_dir, "feat/x") == sha


def test_lost_clone_is_fetched_again(upstream, repos_dir):
    sha = sync_repository(upstream.ref, repos_dir)
    shutil.rmtree(repos_dir)
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        assert "README.md" in snap.files


def test_dotfile_paths_and_binary_files(snapshot):
    indexed = dict(snapshot.iter_indexable())
    assert ".github/workflows/ci.yml" in indexed
    assert "logo.png" not in indexed
    assert snapshot.read_lines("logo.png") is None


def test_reads_cannot_leave_the_commit(snapshot):
    for path in ("../../etc/passwd", "/etc/passwd", "src", "missing.py"):
        assert snapshot.read_lines(path) is None


def test_grep_modes(snapshot):
    assert snapshot.grep(r"def \w+\(")[0].path == "src/greeter.py"
    assert snapshot.grep("greet(")  # invalid regex falls back to literal
    assert snapshot.grep("--version") == []
    assert snapshot.grep("absent_symbol") == []


def test_commit_details(snapshot):
    commit = snapshot.commits(limit=1)[0]
    assert (commit.author, commit.body) == ("Dev One", "Needed by the CLI.")


def test_line_numbers_match_git(upstream, repos_dir):
    upstream.commit("Odd breaks", {"odd.py": "a\x0cb\r\nneedle\n"})
    sha = sync_repository(upstream.ref, repos_dir)
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        assert snap.read_lines("odd.py") == ["a\x0cb", "needle"]
        assert snap.grep("needle")[0].line == 2
