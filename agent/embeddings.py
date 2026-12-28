import threading
from functools import lru_cache
from typing import Protocol

EMBEDDING_DIMENSION = 384
_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...

    def count_tokens(self, texts: list[str]) -> list[int]: ...


class FastEmbedder:
    """Hugging Face embedding model running locally on ONNX Runtime."""

    def __init__(self, model_name: str):
        from fastembed import TextEmbedding
        from tokenizers import Tokenizer

        self._model = TextEmbedding(model_name)
        # The model's own tokenizer truncates, which would hide oversized chunks.
        self._tokenizer = Tokenizer.from_str(self._model.model.tokenizer.to_str())
        self._tokenizer.no_truncation()
        self._tokenizer.no_padding()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.embed(texts, batch_size=32)]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([_QUERY_PREFIX + text])[0]

    def count_tokens(self, texts: list[str]) -> list[int]:
        encoded = self._tokenizer.encode_batch(texts, add_special_tokens=False)
        return [len(item.ids) for item in encoded]


_load_lock = threading.Lock()


@lru_cache
def _load(model_name: str) -> FastEmbedder:
    return FastEmbedder(model_name)


def get_embedder(model_name: str) -> FastEmbedder:
    """Return a shared embedder so the model is loaded once per process."""
    with _load_lock:
        return _load(model_name)
