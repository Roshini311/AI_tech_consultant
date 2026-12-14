"""Configuration management for Task 3: Meeting to Scope."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """Environment-driven settings for Meeting to Scope."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ai_mode: str = "auto"
    anthropic_api_key: str = ""
    claude_model_primary: str = "claude-sonnet-4-20250514"
    claude_model_fast: str = "claude-haiku-4-5-20251001"
    claude_max_tokens: int = 4096
    claude_timeout_seconds: int = 60

    task3_port: int = 8003
    knowledge_brain_url: str = "http://localhost:8001"
    knowledge_brain_timeout_seconds: int = 15
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    task3_db_path: str = str(ROOT_DIR / "data" / "task3_scope.db")
    prompt_version_scope: str = "v1.0.0"
    transcript_chunk_max_chars: int = 3500
    transcript_chunk_overlap_chars: int = 400
    log_level: str = "INFO"

    @property
    def effective_ai_mode(self) -> str:
        mode = self.ai_mode.lower().strip()
        if mode == "mock":
            return "mock"
        if mode == "live":
            return "live"
        return "live" if bool(self.anthropic_api_key.strip()) else "mock"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        if p.is_absolute():
            return p
        return (Path(__file__).resolve().parents[1] / p).resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
