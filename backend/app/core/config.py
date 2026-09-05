"""Application settings, loaded from environment variables (pydantic-settings)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> repo root is three levels above "app"
_REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = _REPO_ROOT / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATA_DIR: str = str(DEFAULT_DATA_DIR)
    DATABASE_URL: str = ""  # filled from DATA_DIR when unset
    ML_SERVICE_URL: str = "http://localhost:8001"
    JWT_SECRET: str = "basira-dev-secret-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    CORS_ORIGINS: list[str] = ["http://localhost:3000"]
    # Origin patients reach from their phone — public share links are built on it.
    # It must point at the BACKEND origin: `/public/reports/{token}` is served by this
    # app and the Next dev server only proxies `/api/*`. In production set it to the
    # public API hostname (https://api.yourclinic.example).
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    # Default lifetime of a report share link, in days.
    SHARE_LINK_DEFAULT_DAYS: int = 14
    SHARE_LINK_MAX_DAYS: int = 90

    @model_validator(mode="after")
    def _default_database_url(self) -> "Settings":
        if not self.DATABASE_URL:
            self.DATABASE_URL = f"sqlite:///{Path(self.DATA_DIR) / 'basira.db'}"
        return self

    @property
    def data_dir(self) -> Path:
        return Path(self.DATA_DIR)


@lru_cache
def get_settings() -> Settings:
    return Settings()
