"""Runtime configuration (environment variables prefixed LOGPULSE_, or a .env file)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LOGPULSE_", env_file=REPO_ROOT / ".env", extra="ignore")

    data_dir: Path = Field(default=REPO_ROOT / "data", description="Root for raw downloads and the database")
    db_filename: str = "logpulse.duckdb"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    download_timeout_s: float = 120.0
    download_retries: int = 8
    # AI advisor. The key is read from ANTHROPIC_API_KEY (environment or .env); without it, and without
    # an `ant auth login` profile, the advisor answers offline from the same tools.
    anthropic_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("ANTHROPIC_API_KEY", "LOGPULSE_ANTHROPIC_API_KEY")
    )
    advisor_model: str = "claude-opus-5-5"
    advisor_mode: Literal["auto", "claude", "groq", "offline"] = Field(
        default="auto", description="auto: Claude if configured, else Groq if configured, else offline"
    )
    advisor_max_turns: int = 8
    # Groq (or any OpenAI-compatible chat API, e.g. a local Ollama at http://localhost:11434/v1). The key is
    # read from GROQ_API_KEY; it is needed only for this mode.
    groq_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("GROQ_API_KEY", "LOGPULSE_GROQ_API_KEY")
    )
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def archive_dir(self) -> Path:
        return self.data_dir / "archives"

    @property
    def db_path(self) -> Path:
        return self.data_dir / self.db_filename


@lru_cache
def get_settings() -> Settings:
    return Settings()
