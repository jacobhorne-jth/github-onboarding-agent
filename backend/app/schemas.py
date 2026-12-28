from typing import Literal

from pydantic import BaseModel, Field

from agent.demos import DemoRepo


class IngestRequest(BaseModel):
    repo_url: str = Field(max_length=300)
    branch: str | None = Field(None, max_length=200)


class ErrorDetail(BaseModel):
    code: str
    message: str


class IndexedRepo(BaseModel):
    repo_id: str
    commit_sha: str
    files: int
    chunks: int
    reused: bool


class IngestJob(BaseModel):
    job_id: str
    status: Literal["queued", "fetching", "indexing", "done", "failed"] = "queued"
    chunks_done: int = 0
    chunks_total: int = 0
    result: IndexedRepo | None = None
    error: ErrorDetail | None = None


class ChatRequest(BaseModel):
    repo_id: str = Field(max_length=200)
    commit_sha: str = Field(max_length=40)
    query: str = Field(min_length=1, max_length=2000)


class DemoStatus(DemoRepo):
    ready: bool


class BriefRequest(BaseModel):
    repo_id: str = Field(max_length=200)
    commit_sha: str = Field(max_length=40)
    refresh: bool = False
