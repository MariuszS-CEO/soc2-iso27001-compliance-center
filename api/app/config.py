"""Runtime configuration, loaded from environment variables (12-factor)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CC_", env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./compliance_center.db"
    # Only for local development and tests. Production schemas are managed by Alembic.
    auto_create_schema: bool = False

    bcrypt_rounds: int = Field(default=12, ge=4, le=16)
    token_ttl_hours: int = Field(default=12, ge=1, le=24 * 30)
    login_max_failures: int = Field(default=5, ge=1)
    login_lockout_minutes: int = Field(default=15, ge=1)

    storage_backend: Literal["local", "s3"] = "local"
    storage_dir: str = "./var/evidence"
    s3_bucket: str | None = None
    s3_prefix: str = "evidence"
    max_upload_mb: int = Field(default=25, ge=1, le=512)
    allowed_upload_extensions: list[str] = [
        ".pdf",
        ".png",
        ".jpg",
        ".jpeg",
        ".csv",
        ".xlsx",
        ".docx",
        ".txt",
        ".md",
        ".json",
        ".zip",
    ]

    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:8080"]
    log_level: str = "INFO"

    @field_validator("database_url")
    @classmethod
    def _normalize_pg_driver(cls, value: str) -> str:
        # Accept plain postgres URLs (e.g. from managed services) and pin the psycopg 3 driver.
        if value.startswith("postgres://"):
            value = "postgresql://" + value[len("postgres://") :]
        if value.startswith("postgresql://"):
            value = "postgresql+psycopg://" + value[len("postgresql://") :]
        return value

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
