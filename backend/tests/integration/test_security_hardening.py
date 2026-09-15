from unittest.mock import MagicMock, patch

import pytest
from httpx import AsyncClient

from app.core.config import Settings, get_settings
from app.core.redis import get_redis_client


async def _register_demo_admin(client: AsyncClient, email: str = "sec@stockwise.np") -> None:
    res = await client.post(
        "/api/v1/auth/register-business",
        json={
            "business_name": "Security Test Store",
            "business_email": "biz@stockwise.np",
            "admin_full_name": "Security Admin",
            "admin_email": email,
            "password": "StrongPassword123!",
            "password_confirmation": "StrongPassword123!",
        },
    )
    assert res.status_code == 201


@pytest.mark.asyncio
async def test_security_headers_present_on_api_responses(client: AsyncClient) -> None:
    res = await client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "Permissions-Policy" in res.headers
    assert (
        res.headers.get("Content-Security-Policy") == "default-src 'none'; frame-ancestors 'none'"
    )


@pytest.mark.asyncio
async def test_csrf_protection_on_cookie_refresh_and_logout(client: AsyncClient) -> None:
    await _register_demo_admin(client)
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "sec@stockwise.np", "password": "StrongPassword123!"},
    )
    assert login_res.status_code == 200
    csrf_token = client.cookies.get("stockwise_csrf_token")
    assert csrf_token

    # Missing X-CSRF-Token must be rejected
    missing_res = await client.post("/api/v1/auth/refresh")
    assert missing_res.status_code == 403
    assert missing_res.json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

    # Mismatched X-CSRF-Token must be rejected
    mismatch_res = await client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": "wrong-token"},
    )
    assert mismatch_res.status_code == 403

    # Untrusted Origin must be rejected even with matching CSRF token
    bad_origin_res = await client.post(
        "/api/v1/auth/refresh",
        headers={
            "Origin": "https://evil.example.com",
            "X-CSRF-Token": csrf_token,
        },
    )
    assert bad_origin_res.status_code == 403
    assert bad_origin_res.json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

    # Untrusted Referer when Origin is absent must be rejected
    bad_referer_res = await client.post(
        "/api/v1/auth/refresh",
        headers={
            "Referer": "https://evil.example.com/attack",
            "X-CSRF-Token": csrf_token,
        },
    )
    assert bad_referer_res.status_code == 403

    # Valid Origin + matching X-CSRF-Token succeeds
    ok_res = await client.post(
        "/api/v1/auth/refresh",
        headers={
            "Origin": "http://localhost:5173",
            "X-CSRF-Token": csrf_token,
        },
    )
    assert ok_res.status_code == 200

    # Logout also enforces CSRF when cookie is present
    new_csrf = client.cookies.get("stockwise_csrf_token", "")
    bad_logout = await client.post("/api/v1/auth/logout")
    assert bad_logout.status_code == 403

    ok_logout = await client.post(
        "/api/v1/auth/logout",
        headers={
            "Origin": "http://localhost:5173",
            "X-CSRF-Token": new_csrf,
        },
    )
    assert ok_logout.status_code == 200


@pytest.mark.asyncio
async def test_login_and_forgot_password_rate_limiting(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _register_demo_admin(client, email="ratelimit@stockwise.np")

    # Clear any existing rate-limit keys in Redis if Redis is active
    redis_client = get_redis_client()
    if redis_client is not None:
        keys = await redis_client.keys("ratelimit:*")
        if keys:
            await redis_client.delete(*keys)

    monkeypatch.setenv("LOGIN_RATE_LIMIT_ACCOUNT_MAX", "2")
    monkeypatch.setenv("FORGOT_PASSWORD_RATE_LIMIT_ACCOUNT_MAX", "2")
    get_settings.cache_clear()

    try:
        # 2 allowed failed login attempts
        for _ in range(2):
            res = await client.post(
                "/api/v1/auth/login",
                json={"email": "ratelimit@stockwise.np", "password": "WrongPassword!"},
            )
            assert res.status_code == 401

        # 3rd attempt hits account rate limit -> 429
        blocked_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "ratelimit@stockwise.np", "password": "WrongPassword!"},
        )
        assert blocked_login.status_code == 429
        assert blocked_login.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert int(blocked_login.headers.get("Retry-After", "0")) >= 1

        # Forgot-password rate limit (also resists account enumeration)
        for _ in range(2):
            fp = await client.post(
                "/api/v1/auth/forgot-password",
                json={"email": "nonexistent@stockwise.np"},
            )
            assert fp.status_code == 200

        blocked_fp = await client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "nonexistent@stockwise.np"},
        )
        assert blocked_fp.status_code == 429
        assert blocked_fp.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    finally:
        if redis_client is not None:
            keys = await redis_client.keys("ratelimit:*")
            if keys:
                await redis_client.delete(*keys)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_smtp_password_reset_dispatch_and_failure_handling(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _register_demo_admin(client, email="smtp@stockwise.np")

    monkeypatch.setenv("SMTP_ENABLED", "true")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "noreply@stockwise.np")
    monkeypatch.setenv("CELERY_ENABLED", "false")
    get_settings.cache_clear()

    try:
        smtp_instance = MagicMock()
        smtp_cm = MagicMock()
        smtp_cm.__enter__.return_value = smtp_instance
        smtp_cm.__exit__.return_value = False

        with patch("app.services.email_service.smtplib.SMTP", return_value=smtp_cm):
            res = await client.post(
                "/api/v1/auth/forgot-password",
                json={"email": "smtp@stockwise.np"},
            )
            assert res.status_code == 200
            # Never expose dev_reset_token when SMTP is enabled
            assert res.json()["dev_reset_token"] is None
            smtp_instance.send_message.assert_called_once()

        # SMTP failure must not falsely report success
        with patch("app.services.email_service.smtplib.SMTP", side_effect=OSError("SMTP down")):
            fail_res = await client.post(
                "/api/v1/auth/forgot-password",
                json={"email": "smtp@stockwise.np"},
            )
            assert fail_res.status_code == 503
            assert fail_res.json()["error"]["code"] == "EMAIL_DELIVERY_FAILED"
    finally:
        get_settings.cache_clear()


def test_production_config_validation() -> None:
    with pytest.raises(ValueError, match="Wildcard"):
        Settings(
            APP_ENV="production",
            APP_DEBUG=False,
            JWT_SECRET_KEY="a" * 40,
            DATABASE_URL="postgresql+asyncpg://u:p@localhost:5432/db",
            BACKEND_CORS_ORIGINS=["*"],
        )

    with pytest.raises(ValueError, match="SMTP_HOST"):
        Settings(
            APP_ENV="production",
            APP_DEBUG=False,
            JWT_SECRET_KEY="a" * 40,
            DATABASE_URL="postgresql+asyncpg://u:p@localhost:5432/db",
            SMTP_ENABLED=True,
            SMTP_HOST="",
        )
