"""Token-aware chunking and commit-scoped indexing."""

from collections.abc import Callable
from dataclasses import dataclass

from .embeddings import Embedder
from .errors import InvalidRepositoryError, RepositoryTooLargeError
from .repository import RepoSnapshot
from .vector_store import VectorRecord, VectorStore

# Part of the namespace: change it when chunking or metadata changes.
INDEX_VERSION = "v2"

# The embedding model reads 512 tokens. The path header and special tokens
# count towards MAX_TOKENS, which leaves a wide margin.
MIN_TOKENS = 250
MAX_TOKENS = 400
OVERLAP_TOKENS = 40
# Very long words are a single token, so size is limited in characters as well.
MAX_CHARS = 6000

_EMBED_BATCH = 128

TokenCounter = Callable[[list[str]], list[int]]


@dataclass(frozen=True)
class Chunk:
    file_path: str
    start_line: int
    end_line: int
    text: str

    @property
    def embedding_text(self) -> str:
        return f"{self.file_path}\n{self.text}"


@dataclass(frozen=True)
class _Piece:
    """A line, or part of one when the line alone exceeds the limit."""

    line: int
    text: str
    tokens: int
    starts_line: bool


@dataclass(frozen=True)
class IndexResult:
    chunks: int
    files: int
    reused: bool


def namespace_for(repo_id: str, commit_sha: str) -> str:
    return f"{repo_id}:{commit_sha[:12]}:{INDEX_VERSION}"


def _split_long(text: str, limit: int, count: TokenCounter) -> list[tuple[str, int]]:
    tokens = count([text])[0]
    if tokens <= limit and len(text) <= MAX_CHARS:
        return [(text, tokens)]
    middle = len(text) // 2
    return _split_long(text[:middle], limit, count) + _split_long(text[middle:], limit, count)


def _pieces(lines: list[str], limit: int, count: TokenCounter) -> list[_Piece]:
    pieces = []
    for number, (text, tokens) in enumerate(zip(lines, count(lines)), start=1):
        if tokens <= limit and len(text) <= MAX_CHARS:
            pieces.append(_Piece(number, text, tokens, True))
            continue
        for index, (part, part_tokens) in enumerate(_split_long(text, limit, count)):
            pieces.append(_Piece(number, part, part_tokens, index == 0))
    return pieces


def _is_boundary(previous: _Piece, piece: _Piece) -> bool:
    """A top-level line after a blank one: usually a new definition or section."""
    starts_block = piece.text[:1].strip() and piece.text[:1] not in ")]}"
    return bool(piece.starts_line and starts_block and not previous.text.strip())


def _build(path: str, pieces: list[_Piece]) -> Chunk | None:
    while pieces and not pieces[0].text.strip():
        pieces = pieces[1:]
    while pieces and not pieces[-1].text.strip():
        pieces = pieces[:-1]
    if not pieces:
        return None
    text = pieces[0].text
    for piece in pieces[1:]:
        text += ("\n" if piece.starts_line else "") + piece.text
    return Chunk(path, pieces[0].line, pieces[-1].line, text)


def _overlap(pieces: list[_Piece]) -> list[_Piece]:
    kept: list[_Piece] = []
    for piece in reversed(pieces[1:]):
        used = sum(p.tokens for p in kept) + piece.tokens
        size = sum(len(p.text) + 1 for p in kept) + len(piece.text)
        if used > OVERLAP_TOKENS or size > MAX_CHARS // 10:
            break
        kept.insert(0, piece)
    return kept


def chunk_file(path: str, lines: list[str], count: TokenCounter) -> list[Chunk]:
    """Split a file into chunks of whole lines that fit the embedding model.

    Text is never dropped: a line too long for one chunk continues in the next.
    """
    header = count([path])[0] + 2
    budget = max(MAX_TOKENS - header, MIN_TOKENS)
    chunks: list[Chunk | None] = []
    current: list[_Piece] = []
    tokens = chars = 0

    for piece in _pieces(lines, budget, count):
        full = tokens + piece.tokens > budget or chars + len(piece.text) + 1 > MAX_CHARS
        natural = current and tokens >= MIN_TOKENS and _is_boundary(current[-1], piece)
        if current and (full or natural):
            chunks.append(_build(path, current))
            current = [] if natural else _overlap(current)
            if sum(p.tokens for p in current) + piece.tokens > budget or (
                sum(len(p.text) + 1 for p in current) + len(piece.text) + 1 > MAX_CHARS
            ):
                current = []
            tokens = sum(p.tokens for p in current)
            chars = sum(len(p.text) + 1 for p in current)
        current.append(piece)
        tokens += piece.tokens
        chars += len(piece.text) + 1

    chunks.append(_build(path, current))
    return [chunk for chunk in chunks if chunk]


def index_snapshot(
    snapshot: RepoSnapshot,
    store: VectorStore,
    embedder: Embedder,
    on_progress: Callable[[int, int], None] | None = None,
    max_chunks: int | None = None,
) -> IndexResult:
    """Embed and store a commit, unless a complete index for it already exists."""
    namespace = namespace_for(snapshot.repo_id, snapshot.commit_sha)
    manifest = store.read_manifest(namespace)
    if manifest:
        return IndexResult(int(manifest["chunks"]), int(manifest["files"]), reused=True)

    chunks: list[Chunk] = []
    files = 0
    for path, lines in snapshot.iter_indexable():
        chunks.extend(chunk_file(path, lines, embedder.count_tokens))
        files += 1
        if max_chunks and len(chunks) > max_chunks:
            raise RepositoryTooLargeError(
                f"The repository is too large to index (more than {max_chunks} chunks)."
            )
    if not chunks:
        raise InvalidRepositoryError("The repository has no text or code files to index.")

    for start in range(0, len(chunks), _EMBED_BATCH):
        batch = chunks[start : start + _EMBED_BATCH]
        vectors = embedder.embed_documents([chunk.embedding_text for chunk in batch])
        store.upsert(
            namespace,
            [
                VectorRecord(
                    id=f"chunk-{start + offset}",
                    vector=vector,
                    metadata={
                        "file_path": chunk.file_path,
                        "start_line": chunk.start_line,
                        "end_line": chunk.end_line,
                        "text": chunk.text,
                    },
                )
                for offset, (chunk, vector) in enumerate(zip(batch, vectors))
            ],
        )
        if on_progress:
            on_progress(min(start + _EMBED_BATCH, len(chunks)), len(chunks))

    # Written last, so an interrupted run is indexed again next time.
    store.write_manifest(namespace, {"chunks": len(chunks), "files": files})
    return IndexResult(len(chunks), files, reused=False)
