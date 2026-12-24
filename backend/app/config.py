"""Application configuration.

All configuration is environment-driven. No credentials are ever hardcoded.
A working default configuration (SQLite, in-process cache, mock LLM) allows
local development without external services.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Core ---
    app_name: str = "Bug Time Machine"
    environment: str = Field(default="development", description="development|staging|production")
    debug: bool = False
    api_prefix: str = "/api/v1"

    # --- Database ---
    # Default: SQLite so development works without external services.
    # Production: set DATABASE_URL to a PostgreSQL DSN (asyncpg driver).
    database_url: str = "sqlite+aiosqlite:///./bug_time_machine.db"

    # --- Redis (optional) ---
    # Empty => in-process cache and task coordination fallbacks are used.
    redis_url: str = ""

    # --- LLM ---
    # mock | openrouter | ollama | groq | openai_compatible
    llm_provider: str = "mock"
    llm_model: str = "mock-model"
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_request_timeout: float = 60.0
    llm_max_retries: int = 3

    # --- Agent limits (prevent infinite loops / runaway cost) ---
    agent_max_iterations: int = 40
    agent_max_model_calls: int = 25
    agent_max_tool_calls: int = 120
    agent_max_duration_seconds: float = 900.0
    agent_max_context_chars: int = 24_000

    # --- Security ---
    cors_origins: str = "http://localhost:5173,http://localhost:3000"
    auth_enabled: bool = False  # disabled by default for local dev; enable in production
    api_keys: str = ""  # comma-separated valid API keys when auth_enabled
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MB
    allowed_repo_schemes: str = "file,https"
    allow_remote_git_urls: bool = False  # SSRF guard: remote clones disabled by default
    rate_limit_per_minute: int = 120

    # --- Reproduction lab ---
    # "container" requires Docker; "local" uses a locked-down subprocess
    # (still isolated from the main process, with resource limits where supported).
    execution_backend: str = "local"
    # Image used by the container backend to run untrusted repo tests.
    # Build it with: docker build -f Dockerfile.sandbox -t btm-sandbox:latest .
    sandbox_image: str = "btm-sandbox:latest"
    # Interpreter used to run target-repo tests locally. Empty => the Python
    # running this backend (dev installs include pytest). In production set it
    # to an interpreter that has the target project's test dependencies, or use
    # the container backend with a prepared image.
    execution_python: str = ""
    execution_timeout_seconds: int = 300
    execution_memory_mb: int = 1024
    execution_cpu_seconds: int = 120
    work_dir: str = str(PROJECT_ROOT / ".workspaces")

    # --- Sentry ---
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = 0.2
    sentry_profiles_sample_rate: float = 0.0
    sentry_environment: str = ""  # defaults to `environment`

    # --- Paths ---
    datasets_dir: str = str(PROJECT_ROOT.parent / "datasets")
    reports_dir: str = str(PROJECT_ROOT / ".reports")

    @field_validator("llm_provider")
    @classmethod
    def _validate_provider(cls, v: str) -> str:
        allowed = {"mock", "openrouter", "ollama", "groq", "openai_compatible"}
        if v.lower() not in allowed:
            raise ValueError(f"LLM_PROVIDER must be one of {sorted(allowed)}")
        return v.lower()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def api_key_list(self) -> list[str]:
        return [k.strip() for k in self.api_keys.split(",") if k.strip()]

    @property
    def sentry_enabled(self) -> bool:
        return bool(self.sentry_dsn)

    @property
    def effective_sentry_environment(self) -> str:
        return self.sentry_environment or self.environment

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
