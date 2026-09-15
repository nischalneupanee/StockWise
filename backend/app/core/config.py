from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_PLACEHOLDER_SECRETS = {
    "",
    "REPLACE_WITH_SECURE_RANDOM_SECRET_KEY",
    "changeme",
    "secret",
}


class Settings(BaseSettings):
    """Centralized application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "StockWise"
    APP_VERSION: str = "0.1.0"
    APP_ENV: Literal["development", "testing", "production"] = "development"
    APP_DEBUG: bool = False
    LOG_LEVEL: str = "INFO"
    API_V1_PREFIX: str = "/api/v1"
    BACKEND_CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    FRONTEND_BASE_URL: str = "http://localhost:5173"

    # Rate Limiting (Redis-backed)
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_FAIL_OPEN: bool = True
    LOGIN_RATE_LIMIT_IP_MAX: int = Field(default=20, ge=1, le=1000)
    LOGIN_RATE_LIMIT_ACCOUNT_MAX: int = Field(default=10, ge=1, le=500)
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=300, ge=10, le=86400)
    FORGOT_PASSWORD_RATE_LIMIT_IP_MAX: int = Field(default=10, ge=1, le=500)
    FORGOT_PASSWORD_RATE_LIMIT_ACCOUNT_MAX: int = Field(default=5, ge=1, le=100)
    RESET_PASSWORD_RATE_LIMIT_IP_MAX: int = Field(default=10, ge=1, le=500)
    PASSWORD_RESET_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=900, ge=10, le=86400)

    # Security & JWT
    JWT_SECRET_KEY: str = Field(..., min_length=16)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, ge=1, le=1440)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=5, le=1440)

    # Database
    DATABASE_URL: str = Field(..., min_length=1)
    TEST_DATABASE_URL: str | None = None
    DB_ECHO: bool = False
    DB_POOL_SIZE: int = Field(default=10, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=20, ge=0, le=100)

    # Redis & Celery
    REDIS_ENABLED: bool = True
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_ENABLED: bool = False
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    # Email / SMTP
    SMTP_ENABLED: bool = False
    SMTP_HOST: str = "smtp.example.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@example.com"
    SMTP_FROM_NAME: str = "StockWise"
    SMTP_USE_TLS: bool = True

    # File Uploads
    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE_MB: int = Field(default=5, ge=1, le=50)

    # Business Defaults
    DEFAULT_CURRENCY: str = "NPR"
    DEFAULT_CURRENCY_SYMBOL: str = "Rs."
    DEFAULT_TIMEZONE: str = "Asia/Kathmandu"

    # Development Seeding (only permitted when APP_ENV == "development")
    DEV_SEED_BUSINESS_NAME: str = "StockWise Demo Store"
    DEV_SEED_ADMIN_NAME: str = "Admin User"
    DEV_SEED_ADMIN_EMAIL: str = "admin@example.com"
    DEV_SEED_ADMIN_PASSWORD: str = ""

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_async_database_url(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the 'postgresql+asyncpg://' async driver.")
        return value

    @model_validator(mode="after")
    def validate_security_settings(self) -> "Settings":
        if self.JWT_SECRET_KEY in _PLACEHOLDER_SECRETS:
            raise ValueError("JWT_SECRET_KEY must be set to a secure non-placeholder value.")
        if self.APP_ENV == "production" and len(self.JWT_SECRET_KEY) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters in production.")
        if self.APP_ENV == "production" and self.APP_DEBUG:
            raise ValueError("APP_DEBUG must be false in production.")
        if self.APP_ENV == "production" and "*" in self.BACKEND_CORS_ORIGINS:
            raise ValueError("Wildcard '*' CORS origin is not permitted in production.")
        if self.SMTP_ENABLED and not self.SMTP_HOST.strip():
            raise ValueError("SMTP_HOST must be configured when SMTP_ENABLED is true.")
        return self

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def is_development(self) -> bool:
        return self.APP_ENV == "development"

    @property
    def is_testing(self) -> bool:
        return self.APP_ENV == "testing"


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
