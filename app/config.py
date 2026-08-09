"""
Centralised, typed application configuration.

All runtime configuration is read from environment variables (or a local
``.env`` file, see ``.env.example``) and validated eagerly with Pydantic so
that a mis-configured deployment fails fast at start-up rather than mid-crawl
or mid-request.

Never hardcode secrets (API keys, DB credentials) in source - they always
flow in through the environment. See README.md -> "Configuration".
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed application settings.

    Every field can be overridden via an environment variable of the same
    (case-insensitive) name, or via a ``.env`` file in the project root.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- General -----------------------------------------------------
    app_name: str = "FK Book Crawler"
    environment: str = Field("development", description="development|staging|production")
    log_level: str = Field("INFO", description="Python logging level")
    log_dir: Path = Field(Path("logs"), description="Directory for rotating log files")

    # --- Target site ---------------------------------------------------
    base_url: str = Field("https://books.toscrape.com", description="Site to crawl")

    # --- MongoDB -------------------------------------------------------
    mongo_uri: str = Field("mongodb://localhost:27017", description="MongoDB connection string")
    mongo_db_name: str = Field("fk_books", description="Database name")

    # --- Crawler ---------------------------------------------------------
    crawler_concurrency: int = Field(8, ge=1, le=64, description="Max concurrent in-flight requests")
    crawler_request_timeout: float = Field(15.0, gt=0, description="Per-request timeout (seconds)")
    crawler_max_retries: int = Field(4, ge=0, le=10, description="Retry attempts per failed request")
    crawler_backoff_base: float = Field(0.5, gt=0, description="Base delay (s) for exponential backoff")
    crawler_politeness_delay: float = Field(0.05, ge=0, description="Minimum delay between requests per worker")
    crawler_user_agent: str = Field(
        "FK-Crawler/1.0 (+https://filerskeepers.co; contact=sudipto@filerskeepers.co)",
        description="User-Agent header sent with every request",
    )
    raw_html_dir: Path = Field(Path("data/raw_html"), description="Where raw HTML snapshots are stored")
    checkpoint_collection: str = Field("crawl_checkpoints", description="Mongo collection used to resume crawls")

    # --- Scheduler -------------------------------------------------------
    scheduler_cron_hour: int = Field(2, ge=0, le=23, description="Hour (UTC) the daily crawl job runs")
    scheduler_cron_minute: int = Field(0, ge=0, le=59)
    reports_dir: Path = Field(Path("data/reports"), description="Where daily change reports are written")

    # --- Alerting (optional email) --------------------------------------
    alert_email_enabled: bool = False
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    alert_email_from: str | None = None
    alert_email_to: str | None = None

    # --- API / security --------------------------------------------------
    # Stored as a raw string (not List[str]) deliberately: pydantic-settings
    # attempts to JSON-decode any "complex" (list/dict) typed env var *before*
    # field validators run, which breaks a plain comma-separated value like
    # "key-a,key-b". Parsing it ourselves via the `api_keys` property below
    # sidesteps that entirely.
    api_keys_env: str = Field(
        "",
        validation_alias="API_KEYS",
        description="Comma separated list of valid API keys accepted by the REST API",
    )
    rate_limit_requests: int = Field(100, gt=0, description="Allowed requests per rate_limit_window_seconds")
    rate_limit_window_seconds: int = Field(3600, gt=0, description="Sliding window size, in seconds")
    api_default_page_size: int = Field(20, ge=1, le=100)
    api_max_page_size: int = Field(100, ge=1, le=500)

    @property
    def api_keys(self) -> List[str]:
        """Parsed list of valid API keys (see ``api_keys_env``)."""
        return [key.strip() for key in self.api_keys_env.split(",") if key.strip()]

    @field_validator("log_dir", "raw_html_dir", "reports_dir", mode="after")
    @classmethod
    def _ensure_dir_exists(cls, path: Path) -> Path:
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    """Return a cached ``Settings`` singleton.

    ``lru_cache`` guarantees the environment is parsed/validated only once
    per process while still allowing tests to override it via
    ``get_settings.cache_clear()``.
    """
    return Settings()