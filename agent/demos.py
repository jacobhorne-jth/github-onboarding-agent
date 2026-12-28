"""Pinned repositories that are indexed ahead of time for demos."""

import json
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

DEMO_FILE = Path(__file__).resolve().parent.parent / "demo_repos.json"


class DemoRepo(BaseModel):
    repo_id: str
    commit_sha: str
    description: str
    prompts: list[str]


@lru_cache
def load_demos() -> list[DemoRepo]:
    return [DemoRepo(**item) for item in json.loads(DEMO_FILE.read_text())]
