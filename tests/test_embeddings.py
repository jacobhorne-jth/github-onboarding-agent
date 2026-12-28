from pathlib import Path

import pytest

from agent.config import Settings
from agent.embeddings import EMBEDDING_DIMENSION, get_embedder
from agent.indexing import chunk_file
from tests.test_indexing import check

pytestmark = pytest.mark.model


def test_real_tokenizer_respects_the_model_limit():
    embedder = get_embedder(Settings().embed_model)
    lines = Path("agent/repository.py").read_text().split("\n") * 3
    for content in (lines, ["ünïcödé_" * 2000]):
        chunks = chunk_file("agent/repository.py", content, embedder.count_tokens)
        check(content, chunks, embedder.count_tokens)
    assert len(embedder.embed_query("fetch")) == EMBEDDING_DIMENSION
