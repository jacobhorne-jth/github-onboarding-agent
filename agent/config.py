import os
from functools import lru_cache

from dotenv import load_dotenv
from pydantic import BaseModel, Field


class Settings(BaseModel):
    pinecone_api_key: str = ""
    pinecone_index: str = "github-onboarding"

    openai_api_key: str = ""
    openai_model: str = "gpt-6-luna"

    embed_model: str = "BAAI/bge-small-en-v1.5"

    repos_dir: str = ".repos"
    git_timeout_s: int = 300
    max_index_chunks: int = 10_000

    max_steps: int = 10
    max_run_seconds: float = 90.0

    # Used by the API
    allow_public_ingest: bool = False
    rate_limit_per_hour: int = 20
    trusted_proxies: int = Field(0, ge=0)
    ui_trusted_proxies: int = Field(0, ge=0)
    ui_secret: str = ""


@lru_cache
def get_settings() -> Settings:
    """Read settings from the environment, using field names in upper case."""
    load_dotenv()
    values = {
        name: os.environ[name.upper()]
        for name in Settings.model_fields
        if os.environ.get(name.upper())
    }
    return Settings(**values)
