import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.security import hash_token
from app.db.session import get_db
from app.main import create_app
from app.models.audit import AuditLog
from app.models.auth import PasswordResetToken, RefreshToken
from app.models.customer import Customer
from app.models.user import User

REGISTER_PAYLOAD = {
    "business_name": "Himalayan Traders",
    "business_email": "info@himalayan.example.com",
    "business_phone": "+977-1-4400000",
    "business_address": "Kathmandu, Nepal",
    "admin_full_name": "Sita Sharma",
    "admin_email": "Sita@Himalayan.Example.com",
    "password": "SecurePassword123!",
    "password_confirmation": "SecurePassword123!",
}


@pytest.mark.asyncio
async def test_business_registration_and_duplicate_rejection(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    res = await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
    assert res.status_code == 201
    data = res.json()
    assert data["business_name"] == "Himalayan Traders"
    assert data["admin"]["email"] == "sita@himalayan.example.com"
    assert data["admin"]["role"] == "admin"
    assert data["admin"]["is_initial_admin"] is True
    assert "password_hash" not in data["admin"]

    # Verify Argon2id hash & Walk-in Customer persisted
    user = (
        await db_session.execute(select(User).where(User.email == "sita@himalayan.example.com"))
    ).scalar_one()
    assert user.password_hash.startswith("$argon2id$")

    walk_in = (
        await db_session.execute(
            select(Customer).where(
                Customer.business_id == uuid.UUID(data["business_id"]),
                Customer.is_walk_in.is_(True),
            )
        )
    ).scalar_one()
    assert walk_in.name == "Walk-in Customer"

    # Duplicate registration must be rejected
    dup = await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "BUSINESS_ALREADY_REGISTERED"

    # Second walk-in customer for the same business must fail DB partial unique index
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Customer(
                    business_id=uuid.UUID(data["business_id"]),
                    name="Duplicate Walk-in",
                    is_walk_in=True,
                )
            )
            await db_session.flush()


@pytest.mark.asyncio
async def test_concurrent_business_registration(test_engine: AsyncEngine) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def _attempt() -> int:
        app = create_app()

        async def _db_override():
            async with session_factory() as s:
                yield s

        app.dependency_overrides[get_db] = _db_override
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c:
            r = await c.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
            return r.status_code

    try:
        statuses = await asyncio.gather(_attempt(), _attempt())
        assert sorted(statuses) == [201, 409]
    finally:
        async with test_engine.begin() as conn:
            await conn.execute(
                text(
                    "TRUNCATE TABLE audit_logs, password_reset_tokens, refresh_tokens, "
                    "customers, users, roles, business_settings, businesses CASCADE"
                )
            )


@pytest.mark.asyncio
async def test_login_logout_me_and_token_rotation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)

    # Wrong password returns generic error
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "sita@himalayan.example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Unknown email returns same generic error
    unknown_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword!"},
    )
    assert unknown_login.status_code == 401
    assert unknown_login.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Valid login (case-insensitive email)
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "SITA@HIMALAYAN.EXAMPLE.COM", "password": "SecurePassword123!"},
    )
    assert login_res.status_code == 200
    login_data = login_res.json()
    access_token = login_data["access_token"]
    assert "stockwise_refresh_token" in client.cookies
    raw_refresh_1 = client.cookies["stockwise_refresh_token"]

    # Refresh token stored as SHA-256 hash only
    rt_record = (
        await db_session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_refresh_1))
        )
    ).scalar_one_or_none()
    assert rt_record is not None
    assert rt_record.revoked_at is None

    # /auth/me & PATCH /auth/me (role escalation ignored/not permitted)
    headers = {"Authorization": f"Bearer {access_token}"}
    me_res = await client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "sita@himalayan.example.com"

    patch_me = await client.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={"full_name": "Sita K. Sharma", "phone": "+977-9800000000", "role": "staff"},
    )
    assert patch_me.status_code == 200
    assert patch_me.json()["full_name"] == "Sita K. Sharma"
    assert patch_me.json()["role"] == "admin"

    # Valid refresh rotates token (with CSRF header matching cookie)
    refresh_res = await client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": client.cookies.get("stockwise_csrf_token", "")},
    )
    assert refresh_res.status_code == 200
    raw_refresh_2 = client.cookies["stockwise_refresh_token"]
    assert raw_refresh_2 != raw_refresh_1
    access_token_2 = refresh_res.json()["access_token"]

    # Reuse of rotated token_1 must trigger reuse detection & revoke family
    client.cookies.clear()
    reuse_res = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": raw_refresh_1},
    )
    assert reuse_res.status_code == 401
    assert reuse_res.json()["error"]["code"] == "TOKEN_REUSE_DETECTED"

    # Now even token_2 in the same family is revoked!
    revoked_family_res = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": raw_refresh_2},
    )
    assert revoked_family_res.status_code == 401

    # Re-login and test logout + JTI revocation + idempotency
    await client.post(
        "/api/v1/auth/login",
        json={"email": "sita@himalayan.example.com", "password": "SecurePassword123!"},
    )
    access_token_3 = (
        await client.post(
            "/api/v1/auth/refresh",
            headers={"X-CSRF-Token": client.cookies.get("stockwise_csrf_token", "")},
        )
    ).json()["access_token"]
    logout_res = await client.post(
        "/api/v1/auth/logout",
        headers={
            "Authorization": f"Bearer {access_token_3}",
            "X-CSRF-Token": client.cookies.get("stockwise_csrf_token", ""),
        },
    )
    assert logout_res.status_code == 200

    # Idempotent second logout
    logout_res_2 = await client.post("/api/v1/auth/logout")
    assert logout_res_2.status_code == 200

    # Blacklisted access token is rejected immediately
    rejected_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token_3}"},
    )
    assert rejected_me.status_code == 401
    assert rejected_me.json()["error"]["code"] == "TOKEN_REVOKED"
    assert access_token_2 != access_token_3


@pytest.mark.asyncio
async def test_concurrent_refresh_attempts(test_engine: AsyncEngine) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def _make_client() -> AsyncClient:
        app = create_app()

        async def _db_override():
            async with session_factory() as s:
                yield s

        app.dependency_overrides[get_db] = _db_override
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")

    try:
        c1 = await _make_client()
        await c1.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
        await c1.post(
            "/api/v1/auth/login",
            json={"email": "sita@himalayan.example.com", "password": "SecurePassword123!"},
        )
        raw_refresh = c1.cookies["stockwise_refresh_token"]
        await c1.aclose()

        async def _refresh_call() -> int:
            c = await _make_client()
            try:
                r = await c.post("/api/v1/auth/refresh", json={"refresh_token": raw_refresh})
                return r.status_code
            finally:
                await c.aclose()

        statuses = await asyncio.gather(_refresh_call(), _refresh_call())
        assert sorted(statuses) == [200, 401]
    finally:
        async with test_engine.begin() as conn:
            await conn.execute(
                text(
                    "TRUNCATE TABLE audit_logs, password_reset_tokens, refresh_tokens, "
                    "customers, users, roles, business_settings, businesses CASCADE"
                )
            )


@pytest.mark.asyncio
async def test_change_password_and_password_reset(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("SMTP_ENABLED", "false")
    monkeypatch.setenv("CELERY_ENABLED", "false")
    get_settings.cache_clear()
    await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"email": "sita@himalayan.example.com", "password": "SecurePassword123!"},
    )
    access_token = login_res.json()["access_token"]
    raw_refresh = client.cookies["stockwise_refresh_token"]

    # Change password
    cp_res = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {access_token}"},
        json={
            "current_password": "SecurePassword123!",
            "new_password": "NewSecurePassword456!",
            "new_password_confirmation": "NewSecurePassword456!",
        },
    )
    assert cp_res.status_code == 200

    # Old refresh token & access token must now be invalid
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": raw_refresh})
    ).status_code == 401
    assert (
        await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    ).status_code == 401

    # Forgot password for non-existent email returns same generic message without token
    fp_unknown = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "missing@example.com"},
    )
    assert fp_unknown.status_code == 200
    assert fp_unknown.json()["dev_reset_token"] is None

    # Forgot password for valid user (dev mode returns dev_reset_token)
    fp_1 = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "sita@himalayan.example.com"},
    )
    assert fp_1.status_code == 200
    token_1 = fp_1.json()["dev_reset_token"]
    assert token_1 is not None

    # Issuing a second reset request invalidates token_1
    fp_2 = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "sita@himalayan.example.com"},
    )
    token_2 = fp_2.json()["dev_reset_token"]
    assert token_2 is not None and token_2 != token_1

    use_old = await client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": token_1,
            "new_password": "ResetPassword789!",
            "new_password_confirmation": "ResetPassword789!",
        },
    )
    assert use_old.status_code == 401

    # Complete reset with token_2
    use_new = await client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": token_2,
            "new_password": "ResetPassword789!",
            "new_password_confirmation": "ResetPassword789!",
        },
    )
    assert use_new.status_code == 200

    # Single-use: reusing token_2 fails
    reuse_reset = await client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": token_2,
            "new_password": "AnotherPassword000!",
            "new_password_confirmation": "AnotherPassword000!",
        },
    )
    assert reuse_reset.status_code == 401

    # Expired reset token fails
    user = (
        await db_session.execute(select(User).where(User.email == "sita@himalayan.example.com"))
    ).scalar_one()
    expired_raw = "expired-reset-token-for-test-only"
    db_session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(expired_raw),
            expires_at=datetime.now(UTC) - timedelta(minutes=5),
        )
    )
    await db_session.flush()
    expired_res = await client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": expired_raw,
            "new_password": "ResetPassword999!",
            "new_password_confirmation": "ResetPassword999!",
        },
    )
    assert expired_res.status_code == 401

    # Audit logs recorded without exposing secrets
    logs = (await db_session.execute(select(AuditLog))).scalars().all()
    event_types = {log.event_type for log in logs}
    assert {
        "BUSINESS_REGISTERED",
        "LOGIN_SUCCESS",
        "PASSWORD_CHANGED",
        "PASSWORD_RESET_COMPLETED",
    }.issubset(event_types)
    for log in logs:
        meta_str = str(log.metadata_json or {})
        assert "SecurePassword123!" not in meta_str
        assert "ResetPassword789!" not in meta_str
        assert token_2 not in meta_str
