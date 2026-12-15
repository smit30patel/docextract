"""App settings, read from environment variables (and a local .env file if present)."""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]

# The provider's current small, fast, cheap model. See DECISIONS.md.
DEFAULT_MODELS = {
    "anthropic": "claude-haiku-5-5",
    "openai": "gpt-6-luna",
    "fake": "fake-model",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://docextract:docextract@localhost:5432/docextract"

    llm_provider: str = "anthropic"  # anthropic | openai | fake
    llm_model: str = ""  # empty = provider default from DEFAULT_MODELS
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 3
    # Send page images of OCR'd (scanned) pages to the model along with the OCR text.
    ocr_vision: bool = True

    # Public-demo safety
    daily_llm_budget_usd: float = 2.00  # stop calling the LLM after this much spend in 24 h
    llm_rate_limit: str = "10/minute"  # per client IP, on endpoints that can call the LLM
    # How many X-Forwarded-For entries (from the right) our own proxies add. 0 = no proxy.
    trusted_proxy_hops: int = 0
    max_upload_mb: int = 10
    webhook_timeout_s: float = 5.0
    # Let webhooks reach private/loopback addresses (local testing only; never in production)
    webhook_allow_private: bool = False

    storage_dir: str = "storage"
    samples_dir: str = str(REPO_ROOT / "samples")
    evals_results_dir: str = str(REPO_ROOT / "evals" / "results")
    # Reuse a demo document's last extraction instead of calling the LLM on every click
    demo_cache: bool = True
    cors_origins: str = "http://localhost:3000"

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, url: str) -> str:
        # Neon/Render hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver.
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix) :]
        return url

    @property
    def resolved_model(self) -> str:
        return self.llm_model or DEFAULT_MODELS.get(self.llm_provider, "")

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        # Forgiving about what gets pasted into a dashboard: spaces, quotes, a trailing slash.
        origins = (o.strip().strip("'\"").strip().rstrip("/") for o in self.cors_origins.split(","))
        return [o for o in origins if o]


@lru_cache
def get_settings() -> Settings:
    return Settings()
