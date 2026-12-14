"""Configuration management for Task 1: Knowledge Brain."""

from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """Environment-driven settings for Knowledge Brain."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ai_mode: str = "auto"  # auto | live | mock
    anthropic_api_key: str = ""
    claude_model_primary: str = "claude-sonnet-4-20250514"
    claude_model_fast: str = "claude-haiku-4-5-20251001"
    claude_model_vision: str = "claude-sonnet-4-20250514"
    claude_max_tokens: int = 2048
    claude_timeout_seconds: int = 60

    embedding_provider: str = "local_tfidf_svd"
    embedding_model: str = "all-MiniLM-L6-v2"
    voyage_api_key: str = ""
    openai_api_key: str = ""

    task1_port: int = 8001
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    sitemap_url: str = "https://support.brilliantdirectories.com/support/sitemap.xml"
    task1_db_path: str = str(ROOT_DIR / "data" / "task1_knowledge.db")
    task1_raw_data_dir: str = str(ROOT_DIR / "data" / "knowledge_raw")
    task1_images_dir: str = str(ROOT_DIR / "data" / "knowledge_images")

    crawl_rate_limit_rps: float = 2.0
    crawl_max_concurrency: int = 3
    crawl_timeout_seconds: int = 20
    crawl_max_retries: int = 3
    crawl_initial_limit: int = 15

    daily_ingestion_cron_hour: int = 2
    daily_ingestion_cron_minute: int = 0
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
