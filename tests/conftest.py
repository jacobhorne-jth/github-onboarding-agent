import pytest
from git import Actor, Repo

from agent.indexing import index_snapshot
from agent.repository import RepoRef, RepoSnapshot, sync_repository
from agent.tools import Toolbox
from agent.vector_store import InMemoryVectorStore
from tests.fakes import FakeEmbedder

AUTHOR = Actor("Dev One", "dev@example.com")


class Upstream:
    """A local repository that stands in for GitHub."""

    def __init__(self, path):
        self.path = path
        self.repo = Repo.init(path, initial_branch="main")
        self.ref = RepoRef(repo_id="acme_demo", url=str(path))

    def commit(self, message, files):
        for name, content in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content if isinstance(content, bytes) else content.encode())
            self.repo.index.add([name])
        return self.repo.index.commit(message, author=AUTHOR, committer=AUTHOR).hexsha


@pytest.fixture
def upstream(tmp_path):
    source = Upstream(tmp_path / "upstream")
    source.commit(
        "Add greeter\n\nNeeded by the CLI.",
        {
            "src/greeter.py": "\n\ndef greet(name):\n    return f'hello {name}'\n",
            "README.md": "# Demo\n\nRun `demo greet`.\n",
            ".github/workflows/ci.yml": "name: ci\n",
            "logo.png": b"\x89PNG\0\0",
        },
    )
    return source


@pytest.fixture
def repos_dir(tmp_path):
    return str(tmp_path / "repos")


@pytest.fixture
def snapshot(upstream, repos_dir):
    sha = sync_repository(upstream.ref, repos_dir)
    with RepoSnapshot.open(upstream.ref, sha, repos_dir) as snap:
        yield snap


@pytest.fixture
def store(snapshot):
    store = InMemoryVectorStore()
    index_snapshot(snapshot, store, FakeEmbedder())
    return store


@pytest.fixture
def toolbox(snapshot, store):
    return Toolbox(snapshot, store, FakeEmbedder())
