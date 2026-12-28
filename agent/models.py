from typing import Any, Literal

from pydantic import BaseModel, Field


class Citation(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    snippet: str


class CommitCitation(BaseModel):
    """Evidence for history questions, which no line range can support."""

    sha: str
    author: str
    date: str
    subject: str


class ToolCallEvent(BaseModel):
    tool_name: str
    args: dict[str, Any]
    latency_ms: float
    result_summary: str
    ok: bool = True


class AgentEvent(BaseModel):
    """Progress of a running query."""

    type: Literal["thinking", "tool_started", "tool_finished", "verifying", "revising"]
    step: int
    tool_name: str | None = None
    args: dict[str, Any] | None = None
    result: ToolCallEvent | None = None
    detail: str | None = None


StopReason = Literal[
    "answered",
    "insufficient_evidence",
    "unverified_citations",
    "step_limit",
    "time_limit",
]


class AgentResult(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    commit_citations: list[CommitCitation] = Field(default_factory=list)
    tool_trace: list[ToolCallEvent] = Field(default_factory=list)
    abstained: bool
    stop_reason: StopReason
    steps: int
    total_latency_ms: float
    token_usage: dict[str, int] = Field(default_factory=dict)
    repo_id: str
    commit_sha: str
