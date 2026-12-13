"""FastAPI application settings via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from ..config.settings import DEFAULT_MODEL, PROJECT_ROOT, PathConfig


class APISettings(BaseSettings):
    """Configurable backend settings loaded from environment or .env file."""

    model_config = SettingsConfigDict(
        env_prefix="CAMERA_ANALYTICS_",
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Camera Analytics Platform API"
    app_version: str = "0.3.0"
    environment: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'camera_analytics.db').as_posix()}"

    uploads_dir: Path = PathConfig().uploads_dir
    videos_dir: Path = PathConfig().videos_dir
    outputs_dir: Path = PathConfig().outputs_dir

    max_upload_size_mb: int = 200
    max_concurrent_sessions: int = 2
    ws_broadcast_interval_sec: float = 0.5
    default_model: str = DEFAULT_MODEL

    @property
    def max_upload_size_bytes(self) -> int:
        return max(1, self.max_upload_size_mb) * 1024 * 1024


@lru_cache(maxsize=1)
def get_api_settings() -> APISettings:
    """Return cached APISettings instance."""
    return APISettings()
