from decimal import Decimal

import pytest
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, require_roles
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.redis import revoke_access_token_jti
from app.core.security import create_access_token, hash_password
from app.models.business import Business, BusinessSetting
from app.models.user import Role, User


@pytest.mark.asyncio
async def test_user_email_unique_constraint(db_session: AsyncSession) -> None:
    business = Business(name="Test Store")
    role = Role(name="test_unique_role")
    db_session.add_all([business, role])
    await db_session.flush()

    user_a = User(
        business_id=business.id,
        role_id=role.id,
        full_name="Alice",
        email="alice@example.com",
        password_hash=hash_password("Password123!"),
    )
    db_session.add(user_a)
    await db_session.flush()

    user_b = User(
        business_id=business.id,
        role_id=role.id,
        full_name="Alice Clone",
        email="alice@example.com",
        password_hash=hash_password("Password123!"),
    )
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(user_b)
            await db_session.flush()


@pytest.mark.asyncio
async def test_business_setting_check_constraints(db_session: AsyncSession) -> None:
    business = Business(name="Constraint Store")
    db_session.add(business)
    await db_session.flush()

    invalid_setting = BusinessSetting(
        business_id=business.id,
        default_tax_rate=Decimal("150.00"),
    )
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(invalid_setting)
            await db_session.flush()


async def _get_or_create_role(db_session: AsyncSession, name: str) -> Role:
    role = (await db_session.execute(select(Role).where(Role.name == name))).scalar_one_or_none()
    if role is None:
        role = Role(name=name)
        db_session.add(role)
        await db_session.flush()
    return role


@pytest.mark.asyncio
async def test_get_current_user_and_revocation_and_rbac(
    db_session: AsyncSession,
) -> None:
    business = Business(name="Auth Dep Store")
    db_session.add(business)
    await db_session.flush()
    staff_role = await _get_or_create_role(db_session, "staff")

    user = User(
        business_id=business.id,
        role_id=staff_role.id,
        full_name="Staff Member",
        email="staff@example.com",
        password_hash=hash_password("Password123!"),
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    token, jti, _ = create_access_token(
        user_id=user.id,
        business_id=business.id,
        role="staff",
    )
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

    loaded_user = await get_current_user(credentials=creds, db=db_session)
    assert loaded_user.id == user.id
    assert loaded_user.role.name == "staff"

    # RBAC check: staff allowed on staff route, forbidden on admin route
    staff_guard = require_roles("admin", "staff")
    assert (await staff_guard(current_user=loaded_user)).id == user.id

    admin_guard = require_roles("admin")
    with pytest.raises(AuthorizationError):
        await admin_guard(current_user=loaded_user)

    # Revoke JTI in Redis and verify immediate rejection
    await revoke_access_token_jti(jti, ttl_seconds=60)
    with pytest.raises(AuthenticationError) as exc_info:
        await get_current_user(credentials=creds, db=db_session)
    assert exc_info.value.code == "TOKEN_REVOKED"


@pytest.mark.asyncio
async def test_inactive_user_rejected_by_get_current_user(
    db_session: AsyncSession,
) -> None:
    business = Business(name="Inactive Store")
    db_session.add(business)
    await db_session.flush()
    role = await _get_or_create_role(db_session, "manager")

    user = User(
        business_id=business.id,
        role_id=role.id,
        full_name="Inactive Manager",
        email="inactive@example.com",
        password_hash=hash_password("Password123!"),
        is_active=False,
    )
    db_session.add(user)
    await db_session.flush()

    token, _, _ = create_access_token(
        user_id=user.id,
        business_id=business.id,
        role="manager",
    )
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

    with pytest.raises(AuthenticationError) as exc_info:
        await get_current_user(credentials=creds, db=db_session)
    assert exc_info.value.code == "INACTIVE_OR_MISSING_USER"
