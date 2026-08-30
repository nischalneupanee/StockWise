import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_rejects_placeholder_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY="REPLACE_WITH_SECURE_RANDOM_SECRET_KEY",
            DATABASE_URL="postgresql+asyncpg://user:pass@localhost:5432/db",
        )


def test_settings_rejects_non_async_database_url() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg://"):
        Settings(
            _env_file=None,
            JWT_SECRET_KEY="a-very-secure-random-secret-key-123456",
            DATABASE_URL="postgresql://user:pass@localhost:5432/db",
        )


def test_settings_rejects_debug_in_production() -> None:
    with pytest.raises(ValidationError, match="APP_DEBUG"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            APP_DEBUG=True,
            JWT_SECRET_KEY="a-very-secure-random-secret-key-for-production-use",
            DATABASE_URL="postgresql+asyncpg://user:pass@localhost:5432/db",
        )


def test_settings_parses_comma_separated_cors_origins() -> None:
    settings = Settings(
        _env_file=None,
        JWT_SECRET_KEY="a-very-secure-random-secret-key-123456",
        DATABASE_URL="postgresql+asyncpg://user:pass@localhost:5432/db",
        BACKEND_CORS_ORIGINS="http://localhost:5173, https://app.stockwise.local",
    )
    assert settings.BACKEND_CORS_ORIGINS == [
        "http://localhost:5173",
        "https://app.stockwise.local",
    ]
