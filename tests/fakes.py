import hashlib
import re


class FakeEmbedder:
    """Deterministic bag-of-words embedder. Counts words as tokens."""

    def __init__(self):
        self.documents_embedded = 0

    def _embed(self, text):
        vector = [0.0] * 384
        for word in re.findall(r"[a-z]+", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 384] += 1.0
        norm = sum(v * v for v in vector) ** 0.5 or 1.0
        return [v / norm for v in vector]

    def embed_documents(self, texts):
        self.documents_embedded += len(texts)
        return [self._embed(t) for t in texts]

    def embed_query(self, text):
        return self._embed(text)

    def count_tokens(self, texts):
        return [len(re.findall(r"\w+|[^\w\s]", t)) for t in texts]
