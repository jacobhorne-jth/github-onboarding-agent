from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

from .embeddings import EMBEDDING_DIMENSION
from .errors import ConfigurationError, VectorStoreError

# Records which namespaces are complete. Kept apart so searches never return them.
MANIFEST_NAMESPACE = "index-manifests"
_UPSERT_BATCH = 100


@dataclass(frozen=True)
class VectorRecord:
    id: str
    vector: list[float]
    metadata: dict


@dataclass(frozen=True)
class SearchHit:
    score: float
    metadata: dict


class VectorStore(Protocol):
    def upsert(self, namespace: str, records: list[VectorRecord]) -> None: ...

    def query(self, namespace: str, vector: list[float], top_k: int) -> list[SearchHit]: ...

    def read_manifest(self, namespace: str) -> dict | None: ...

    def write_manifest(self, namespace: str, manifest: dict) -> None: ...


class PineconeStore:
    def __init__(self, api_key: str, index_name: str):
        if not api_key:
            raise ConfigurationError("PINECONE_API_KEY is not set.")
        from pinecone import Pinecone
        from pinecone.exceptions import NotFoundException, PineconeException

        self._errors = PineconeException
        client = Pinecone(api_key=api_key)
        try:
            description = client.describe_index(index_name)
        except NotFoundException as exc:
            raise ConfigurationError(
                f"Pinecone index '{index_name}' does not exist. Create it with "
                "'python -m scripts.index_demos --create-index'."
            ) from exc
        except PineconeException as exc:
            raise VectorStoreError("Pinecone could not be reached. Check the API key.") from exc
        if description.dimension != EMBEDDING_DIMENSION:
            raise ConfigurationError(
                f"Pinecone index '{index_name}' has {description.dimension} dimensions, "
                f"but {EMBEDDING_DIMENSION} are required."
            )
        self._index = client.Index(host=description.host)

    def _call(self, method: str, **kwargs):
        try:
            return getattr(self._index, method)(**kwargs)
        except self._errors as exc:
            raise VectorStoreError(f"The Pinecone {method} request failed.") from exc

    def upsert(self, namespace: str, records: list[VectorRecord]) -> None:
        for start in range(0, len(records), _UPSERT_BATCH):
            batch = records[start : start + _UPSERT_BATCH]
            vectors = [{"id": r.id, "values": r.vector, "metadata": r.metadata} for r in batch]
            self._call("upsert", vectors=vectors, namespace=namespace)

    def query(self, namespace: str, vector: list[float], top_k: int) -> list[SearchHit]:
        response = self._call(
            "query", namespace=namespace, vector=vector, top_k=top_k, include_metadata=True
        )
        return [SearchHit(float(m.score), dict(m.metadata or {})) for m in response.matches]

    def read_manifest(self, namespace: str) -> dict | None:
        response = self._call("fetch", ids=[namespace], namespace=MANIFEST_NAMESPACE)
        record = response.vectors.get(namespace)
        return dict(record.metadata or {}) if record else None

    def write_manifest(self, namespace: str, manifest: dict) -> None:
        # Pinecone rejects all-zero vectors.
        vector = [1.0] + [0.0] * (EMBEDDING_DIMENSION - 1)
        self.upsert(MANIFEST_NAMESPACE, [VectorRecord(namespace, vector, manifest)])


class InMemoryVectorStore:
    """Exact-search store for tests and offline evaluation."""

    def __init__(self):
        self._records: dict[str, dict[str, VectorRecord]] = {}
        self._manifests: dict[str, dict] = {}

    def upsert(self, namespace: str, records: list[VectorRecord]) -> None:
        self._records.setdefault(namespace, {}).update({r.id: r for r in records})

    def query(self, namespace: str, vector: list[float], top_k: int) -> list[SearchHit]:
        hits = [
            SearchHit(sum(a * b for a, b in zip(vector, r.vector)), r.metadata)
            for r in self._records.get(namespace, {}).values()
        ]
        return sorted(hits, key=lambda h: h.score, reverse=True)[:top_k]

    def read_manifest(self, namespace: str) -> dict | None:
        return self._manifests.get(namespace)

    def write_manifest(self, namespace: str, manifest: dict) -> None:
        self._manifests[namespace] = manifest


@lru_cache
def get_store(api_key: str, index_name: str) -> PineconeStore:
    return PineconeStore(api_key, index_name)


def create_index(api_key: str, index_name: str) -> None:
    """Create the serverless index if it does not exist yet."""
    if not api_key:
        raise ConfigurationError("PINECONE_API_KEY is not set.")
    from pinecone import Pinecone, ServerlessSpec
    from pinecone.exceptions import PineconeException

    client = Pinecone(api_key=api_key)
    try:
        if not client.has_index(index_name):
            client.create_index(
                name=index_name,
                dimension=EMBEDDING_DIMENSION,
                metric="cosine",
                spec=ServerlessSpec(cloud="aws", region="us-east-1"),
            )
    except PineconeException as exc:
        raise VectorStoreError(f"Pinecone index '{index_name}' could not be created.") from exc
