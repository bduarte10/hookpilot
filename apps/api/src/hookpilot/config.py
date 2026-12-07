"""Application configuration via Pydantic Settings."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "HookPilot API"
    environment: str = "development"
    database_url: str = "postgresql+asyncpg://hookpilot:hookpilot@localhost:5432/hookpilot"
    cors_origins: list[str] = ["http://localhost:3000"]
    enable_background_worker: bool = True
    worker_poll_interval_seconds: float = 2.0
    hmac_tolerance_seconds: int = 300
    delivery_timeout_seconds: float = 5.0


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
