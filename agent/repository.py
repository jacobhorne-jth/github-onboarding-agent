"""Commit-scoped repository access.

Everything is read from git objects at an explicit commit, never from a working
tree, so fetching a newer commit cannot change what an older snapshot returns.
"""

import os
import re
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property
from urllib.parse import urlparse

from git import GitCommandError, Repo

from .errors import InvalidRepositoryError, RepositoryUnavailableError

SKIP_DIRS = {
    ".git", ".repos", "node_modules", "dist", "build", ".venv", "venv", "vendor",
    "__pycache__", ".idea", ".vscode", ".tox", "site-packages",
}
SKIP_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock"}
INDEXABLE_NAMES = {"dockerfile", "makefile"}
INDEXABLE_EXT = {
    ".md", ".rst", ".txt", ".py", ".pyi", ".js", ".ts", ".tsx", ".jsx", ".java", ".go",
    ".rs", ".rb", ".c", ".cpp", ".h", ".hpp", ".cs", ".kt", ".swift", ".json", ".yaml",
    ".yml", ".toml", ".ini", ".cfg", ".sh", ".bash", ".ps1", ".sql",
}
MAX_INDEXED_BYTES = 400_000

_REPO_ID = re.compile(r"([A-Za-z0-9-]+)_([A-Za-z0-9._-]+)")
_SHA = re.compile(r"[0-9a-f]{7,40}")

# Fail fast on private or missing repositories instead of waiting for a password.
_GIT_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"}

_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


@dataclass(frozen=True)
class RepoRef:
    repo_id: str
    url: str

    @classmethod
    def from_url(cls, url: str) -> "RepoRef":
        parsed = urlparse((url or "").strip())
        if parsed.scheme != "https" or parsed.netloc.lower() not in {"github.com", "www.github.com"}:
            raise InvalidRepositoryError("Use a URL like https://github.com/OWNER/REPO.")
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) != 2:
            raise InvalidRepositoryError(
                "Use the repository root URL, like https://github.com/OWNER/REPO."
            )
        return cls.from_id(f"{parts[0]}_{parts[1].removesuffix('.git')}")

    @classmethod
    def from_id(cls, repo_id: str) -> "RepoRef":
        # GitHub owners cannot contain "_", so the first one always ends the owner.
        match = _REPO_ID.fullmatch(repo_id or "")
        if not match:
            raise InvalidRepositoryError(f"Invalid repository id: {repo_id!r}")
        owner, name = match.groups()
        return cls(repo_id=repo_id, url=f"https://github.com/{owner}/{name}.git")


@dataclass(frozen=True)
class FileEntry:
    path: str
    blob_sha: str
    size: int


@dataclass(frozen=True)
class GrepMatch:
    path: str
    line: int
    text: str


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    author: str
    date: str
    subject: str
    body: str


@dataclass(frozen=True)
class Activity:
    """Commit statistics. The year is counted back from the snapshot, not from today."""

    total_commits: int
    commits_last_year: int
    authors_last_year: int
    last_commit_date: str


def _repo_path(repos_dir: str, repo_id: str) -> str:
    return os.path.join(repos_dir, f"{repo_id}.git")


def _fetch(ref: RepoRef, repos_dir: str, source: str, timeout_s: int) -> str:
    """Fetch one branch, commit or HEAD with its full history and return the commit."""
    path = _repo_path(repos_dir, ref.repo_id)
    with _locks[os.path.abspath(path)]:
        os.makedirs(repos_dir, exist_ok=True)
        with Repo.init(path, bare=True) as repo:
            repo.git.update_environment(**_GIT_ENV)
            try:
                repo.git.fetch("--no-tags", ref.url, source, kill_after_timeout=timeout_s)
            except GitCommandError as exc:
                raise RepositoryUnavailableError(_fetch_message(source, str(exc.stderr))) from exc
            sha = repo.git.rev_parse("FETCH_HEAD^{commit}")
            # A ref per commit keeps it from being pruned after a force push.
            repo.git.update_ref(f"refs/snapshots/{sha}", sha)
            return sha


def _fetch_message(source: str, stderr: str) -> str:
    if "couldn't find remote ref" in stderr or "not our ref" in stderr:
        return f"'{source.removeprefix('refs/heads/')}' was not found in the repository."
    if "not found" in stderr or "Authentication failed" in stderr or "could not read" in stderr:
        return "The repository was not found or is private."
    return "The repository could not be fetched from GitHub. Try again shortly."


def sync_repository(
    ref: RepoRef, repos_dir: str, branch: str | None = None, timeout_s: int = 300
) -> str:
    """Fetch a branch (default: the remote HEAD) and return its full commit SHA."""
    branch = (branch or "").strip()
    if branch and (branch.startswith("-") or re.search(r"[\s:^~?*\[\\]", branch)):
        raise InvalidRepositoryError(f"Invalid branch name: {branch!r}")
    return _fetch(ref, repos_dir, f"refs/heads/{branch}" if branch else "HEAD", timeout_s)


def _split_lines(text: str) -> list[str]:
    """Split like git and GitHub do: only on newlines, unlike str.splitlines."""
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    return lines[:-1] if lines and lines[-1] == "" else lines


class RepoSnapshot:
    """Read-only view of one repository at one commit."""

    def __init__(self, repo: Repo, repo_id: str, commit_sha: str, timeout_s: int = 30):
        self._repo = repo
        self._timeout_s = timeout_s
        self.repo_id = repo_id
        self.commit_sha = commit_sha

    @classmethod
    def open(
        cls, ref: RepoRef, commit_sha: str, repos_dir: str, fetch_timeout_s: int = 300
    ) -> "RepoSnapshot":
        """Open a commit, fetching it again if the local copy is gone."""
        commit_sha = (commit_sha or "").strip().lower()
        if not _SHA.fullmatch(commit_sha):
            raise InvalidRepositoryError(f"Invalid commit SHA: {commit_sha!r}")
        full = cls._resolve(ref, commit_sha, repos_dir)
        if full is None:
            if len(commit_sha) < 40:
                raise RepositoryUnavailableError(
                    f"Commit {commit_sha} is not available locally. Index the repository again."
                )
            full = _fetch(ref, repos_dir, commit_sha, fetch_timeout_s)
        return cls(Repo(_repo_path(repos_dir, ref.repo_id)), ref.repo_id, full)

    @staticmethod
    def _resolve(ref: RepoRef, commit_sha: str, repos_dir: str) -> str | None:
        path = _repo_path(repos_dir, ref.repo_id)
        if not os.path.isdir(path):
            return None
        with Repo(path) as repo:
            try:
                return repo.git.rev_parse("--verify", "--quiet", f"{commit_sha}^{{commit}}")
            except GitCommandError:
                return None

    def close(self) -> None:
        self._repo.close()

    def __enter__(self) -> "RepoSnapshot":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    @cached_property
    def files(self) -> dict[str, FileEntry]:
        """All regular files at this commit. Symlinks and submodules are left out."""
        raw = self._repo.git.ls_tree("-r", "-l", "-z", "--full-tree", self.commit_sha)
        entries = {}
        for record in raw.split("\0"):
            if not record:
                continue
            info, path = record.split("\t", 1)
            mode, kind, blob_sha, size = info.split()
            if kind == "blob" and mode != "120000":
                entries[path] = FileEntry(path, blob_sha, int(size))
        return entries

    def read_lines(self, path: str) -> list[str] | None:
        """Return the file's lines, or None if it does not exist here or is binary."""
        entry = self.files.get(path)
        if entry is None:
            return None
        data = self._repo.odb.stream(bytes.fromhex(entry.blob_sha)).read()
        if b"\0" in data[:8000]:
            return None
        return _split_lines(data.decode("utf-8", errors="replace"))

    def iter_indexable(self):
        """Yield (path, lines) for the source and documentation files worth indexing."""
        for path, entry in self.files.items():
            *dirs, name = path.split("/")
            lower = name.lower()
            if entry.size > MAX_INDEXED_BYTES or lower in SKIP_FILES or SKIP_DIRS & set(dirs):
                continue
            if lower not in INDEXABLE_NAMES and os.path.splitext(lower)[1] not in INDEXABLE_EXT:
                continue
            lines = self.read_lines(path)
            if lines:
                yield path, lines

    def grep(
        self, pattern: str, max_per_file: int = 20, ignore_case: bool = False
    ) -> list[GrepMatch]:
        """Regex search over tracked text files, falling back to a literal search."""
        for mode in ("-P", "-E", "-F"):
            try:
                raw = self._repo.git.grep(
                    "-n", "-I", "-z", "--full-name", "--no-color",
                    f"--max-count={max_per_file}", *(["-i"] if ignore_case else []), mode, "-e", pattern, self.commit_sha,
                    kill_after_timeout=self._timeout_s,
                )
            except GitCommandError as exc:
                if exc.status == 1:
                    return []
                if exc.status == 128:  # invalid regex or unsupported mode
                    continue
                raise RepositoryUnavailableError("The text search did not finish.") from exc
            return [self._parse_match(line) for line in raw.split("\n") if line.count("\0") >= 2]
        return []

    def _parse_match(self, line: str) -> GrepMatch:
        path, number, text = line.split("\0", 2)
        return GrepMatch(path.removeprefix(f"{self.commit_sha}:"), int(number), text.rstrip("\r"))

    def commits(self, path: str | None = None, limit: int = 5) -> list[CommitInfo]:
        """Most recent commits reachable from this commit, newest first."""
        return self._log(path, f"-n{limit}")

    def first_commits(self, text: str | None, path: str | None = None, limit: int = 3) -> list[CommitInfo]:
        """Oldest commits that added or removed the text, or that touched the path.

        Text is looked up in code before documentation, which often mentions a name in passing.
        """
        options = ["--reverse", "--no-merges"] + ([f"-S{text}"] if text else [])
        if text and not path:
            in_code = self._log(None, *options, exclude=("*.md", "*.rst", "*.txt", "docs/*"))
            if in_code:
                return in_code[:limit]
        return self._log(path, *options)[:limit]

    def _log(self, path: str | None, *options: str, exclude: tuple[str, ...] = ()) -> list[CommitInfo]:
        args = [*options, "--format=%H%x1f%an%x1f%aI%x1f%s%x1f%b%x1e", self.commit_sha, "--"]
        if path:
            args.append(f":(literal){path}")
        args += [f":(exclude){pattern}" for pattern in exclude]
        try:
            raw = self._repo.git.log(*args, kill_after_timeout=self._timeout_s)
        except GitCommandError as exc:
            raise RepositoryUnavailableError("The history search did not finish.") from exc
        records = (r.strip("\n") for r in raw.split("\x1e"))
        return [CommitInfo(*(f.strip() for f in r.split("\x1f"))) for r in records if r]

    def activity(self) -> Activity:
        git = self._repo.git
        date = git.log("-1", "--format=%cI", self.commit_sha)
        year_ago = datetime.fromisoformat(date) - timedelta(days=365)
        authors = git.log(
            "--no-merges", f"--since={year_ago.isoformat()}", "--format=%an", self.commit_sha
        ).splitlines()
        return Activity(
            total_commits=int(git.rev_list("--count", self.commit_sha)),
            commits_last_year=len(authors),
            authors_last_year=len(set(authors)),
            last_commit_date=date[:10],
        )
