import random

import pytest

from agent.errors import RepositoryTooLargeError
from agent.indexing import MAX_CHARS, MAX_TOKENS, chunk_file, index_snapshot, namespace_for
from agent.vector_store import InMemoryVectorStore
from tests.fakes import FakeEmbedder

count = FakeEmbedder().count_tokens


def check(lines, chunks, count=count, limit=MAX_TOKENS):
    """No line is lost, ranges match the text exactly, and sizes stay in bounds."""
    covered = set()
    for chunk in chunks:
        assert count([chunk.embedding_text])[0] + 2 <= limit
        assert len(chunk.text) <= MAX_CHARS
        covered.update(range(chunk.start_line, chunk.end_line + 1))
        if chunk.start_line != chunk.end_line:
            assert chunk.text.split("\n") == lines[chunk.start_line - 1 : chunk.end_line]
    assert {n for n, line in enumerate(lines, 1) if line.strip()} <= covered


def test_random_files_are_covered_exactly():
    rng = random.Random(7)
    for _ in range(50):
        lines = [
            rng.choice(["", "    ", "x " * rng.randint(1, 60), "    y = 1", "def f():"])
            for _ in range(rng.randint(1, 400))
        ]
        check(lines, chunk_file("src/a.py", lines, count))


def test_leading_blank_lines_do_not_shift_the_range():
    (chunk,) = chunk_file("a.py", ["", "", "def f():", "    pass", ""], count)
    assert (chunk.start_line, chunk.end_line) == (3, 4)


@pytest.mark.parametrize("line", ["word " * 3000, "x" * 50_000])
def test_oversized_lines_are_split_without_losing_text(line):
    chunks = chunk_file("data.txt", [line], count)
    assert "".join(c.text for c in chunks) == line
    assert {(c.start_line, c.end_line) for c in chunks} == {(1, 1)}
    assert all(len(c.text) <= MAX_CHARS for c in chunks)


def test_blank_files_produce_nothing():
    assert chunk_file("a.py", ["", "  "], count) == []


def test_unchanged_commit_is_not_embedded_again(snapshot):
    store, embedder = InMemoryVectorStore(), FakeEmbedder()
    first = index_snapshot(snapshot, store, embedder)
    embedded = embedder.documents_embedded
    second = index_snapshot(snapshot, store, embedder)
    assert (first.reused, second.reused) == (False, True)
    assert second.chunks == first.chunks == embedded == embedder.documents_embedded


def test_interrupted_indexing_is_retried(snapshot):
    class Failing(InMemoryVectorStore):
        def upsert(self, namespace, records):
            raise RuntimeError

    store = Failing()
    with pytest.raises(RuntimeError):
        index_snapshot(snapshot, store, FakeEmbedder())
    assert store.read_manifest(namespace_for(snapshot.repo_id, snapshot.commit_sha)) is None


def test_large_repositories_are_refused_before_embedding(snapshot):
    embedder = FakeEmbedder()
    with pytest.raises(RepositoryTooLargeError):
        index_snapshot(snapshot, InMemoryVectorStore(), embedder, max_chunks=1)
    assert embedder.documents_embedded == 0
