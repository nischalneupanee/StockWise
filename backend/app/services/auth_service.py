import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError, ConflictError
from app.core.rbac import ROLE_DESCRIPTIONS, RoleName
from app.core.redis import revoke_access_token_jti
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    get_refresh_token_expiry,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.auth import PasswordResetToken, RefreshToken
from app.models.business import Business, BusinessSetting
from app.models.customer import Customer
from app.models.user import Role, User
from app.schemas.auth import (
    BusinessRegisterRequest,
    BusinessRegisterResponse,
    ChangePasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    UserProfileResponse,
)
from app.services.audit_service import record_audit_event
from app.services.email_service import send_password_reset_email

logger = logging.getLogger(__name__)


def to_user_profile(user: User) -> UserProfileResponse:
    """Map a User ORM instance (with loaded role) to UserProfileResponse."""
    return UserProfileResponse(
        id=user.id,
        business_id=user.business_id,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        role=user.role.name,
        is_active=user.is_active,
        is_initial_admin=user.is_initial_admin,
        created_at=user.created_at,
    )


async def _ensure_roles(db: AsyncSession) -> dict[RoleName, Role]:
    roles_map: dict[RoleName, Role] = {}
    for role_name in RoleName:
        result = await db.execute(select(Role).where(Role.name == str(role_name)))
        role = result.scalar_one_or_none()
        if role is None:
            role = Role(name=str(role_name), description=ROLE_DESCRIPTIONS[role_name])
            db.add(role)
            await db.flush()
        roles_map[role_name] = role
    return roles_map


async def _revoke_all_user_refresh_tokens(db: AsyncSession, user_id: uuid.UUID) -> None:
    now = datetime.now(UTC)
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def register_business(
    db: AsyncSession,
    payload: BusinessRegisterRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> BusinessRegisterResponse:
    """Atomically register the single business, settings, roles, admin, and walk-in customer."""
    settings = get_settings()
    existing = await db.execute(select(Business.id).limit(1))
    if existing.scalar_one_or_none() is not None:
        raise ConflictError(
            message="A business is already registered.",
            code="BUSINESS_ALREADY_REGISTERED",
        )

    admin_email = payload.admin_email.strip().lower()
    business_email = payload.business_email.strip().lower() if payload.business_email else None

    try:
        business = Business(
            name=payload.business_name.strip(),
            email=business_email,
            phone=payload.business_phone,
            address=payload.business_address,
            is_active=True,
            singleton_guard=True,
        )
        db.add(business)
        await db.flush()

        biz_settings = BusinessSetting(
            business_id=business.id,
            currency_code=settings.DEFAULT_CURRENCY,
            currency_symbol=settings.DEFAULT_CURRENCY_SYMBOL,
            timezone=settings.DEFAULT_TIMEZONE,
        )
        db.add(biz_settings)

        roles_map = await _ensure_roles(db)

        admin_user = User(
            business_id=business.id,
            role_id=roles_map[RoleName.ADMIN].id,
            full_name=payload.admin_full_name.strip(),
            email=admin_email,
            password_hash=hash_password(payload.password),
            is_active=True,
            is_initial_admin=True,
        )
        db.add(admin_user)
        await db.flush()
        admin_user.role = roles_map[RoleName.ADMIN]

        walk_in_customer = Customer(
            business_id=business.id,
            name="Walk-in Customer",
            is_walk_in=True,
            status="active",
        )
        db.add(walk_in_customer)
        await db.flush()

        await record_audit_event(
            db,
            event_type="BUSINESS_REGISTERED",
            business_id=business.id,
            actor_id=admin_user.id,
            entity_type="business",
            entity_id=business.id,
            request_id=request_id,
            ip_address=ip_address,
            metadata={"business_name": business.name, "admin_email": admin_email},
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError(
            message="A business is already registered.",
            code="BUSINESS_ALREADY_REGISTERED",
        ) from exc
    except Exception:
        await db.rollback()
        raise

    return BusinessRegisterResponse(
        business_id=business.id,
        business_name=business.name,
        walk_in_customer_id=walk_in_customer.id,
        admin=to_user_profile(admin_user),
    )


async def login_user(
    db: AsyncSession,
    payload: LoginRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> tuple[str, int, str, UserProfileResponse]:
    """Authenticate user credentials and issue access + refresh tokens."""
    normalized_email = payload.email.strip().lower()
    stmt = (
        select(User)
        .options(selectinload(User.role), selectinload(User.business))
        .where(User.email == normalized_email)
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.password_hash):
        await record_audit_event(
            db,
            event_type="LOGIN_FAILED",
            business_id=user.business_id if user else None,
            actor_id=user.id if user else None,
            entity_type="user",
            entity_id=user.id if user else None,
            request_id=request_id,
            ip_address=ip_address,
            metadata={"reason": "invalid_credentials"},
        )
        await db.commit()
        raise AuthenticationError(
            message="Invalid email or password.",
            code="INVALID_CREDENTIALS",
        )

    if not user.is_active or user.business is None or not user.business.is_active:
        await record_audit_event(
            db,
            event_type="LOGIN_FAILED",
            business_id=user.business_id,
            actor_id=user.id,
            entity_type="user",
            entity_id=user.id,
            request_id=request_id,
            ip_address=ip_address,
            metadata={"reason": "inactive_account"},
        )
        await db.commit()
        raise AuthenticationError(
            message="Account is inactive.",
            code="ACCOUNT_INACTIVE",
        )

    settings = get_settings()
    raw_refresh = generate_refresh_token()
    refresh_record = RefreshToken(
        user_id=user.id,
        business_id=user.business_id,
        family_id=uuid.uuid4(),
        token_hash=hash_token(raw_refresh),
        expires_at=get_refresh_token_expiry(),
    )
    user.last_login_at = datetime.now(UTC)
    db.add(refresh_record)

    access_token, _, _ = create_access_token(
        user_id=user.id,
        business_id=user.business_id,
        role=user.role.name,
    )

    await record_audit_event(
        db,
        event_type="LOGIN_SUCCESS",
        business_id=user.business_id,
        actor_id=user.id,
        entity_type="user",
        entity_id=user.id,
        request_id=request_id,
        ip_address=ip_address,
    )
    await db.commit()

    return (
        access_token,
        settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        raw_refresh,
        to_user_profile(user),
    )


async def refresh_user_session(
    db: AsyncSession,
    raw_refresh_token: str | None,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> tuple[str, int, str, UserProfileResponse]:
    """Atomically rotate a refresh token with row locking and reuse detection."""
    if not raw_refresh_token:
        raise AuthenticationError(
            message="Refresh token is required.",
            code="MISSING_REFRESH_TOKEN",
        )

    token_digest = hash_token(raw_refresh_token)
    stmt = select(RefreshToken).where(RefreshToken.token_hash == token_digest).with_for_update()
    result = await db.execute(stmt)
    token_record = result.scalar_one_or_none()

    if token_record is None:
        raise AuthenticationError(
            message="Invalid refresh token.",
            code="INVALID_REFRESH_TOKEN",
        )

    now = datetime.now(UTC)

    # Reuse detection: if token was already revoked/rotated, revoke the entire token family
    if token_record.revoked_at is not None:
        await db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.family_id == token_record.family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await record_audit_event(
            db,
            event_type="TOKEN_REUSE_DETECTED",
            business_id=token_record.business_id,
            actor_id=token_record.user_id,
            entity_type="refresh_token",
            entity_id=token_record.id,
            request_id=request_id,
            ip_address=ip_address,
            metadata={"family_id": str(token_record.family_id)},
        )
        await db.commit()
        raise AuthenticationError(
            message="Refresh token reuse detected. Session family revoked.",
            code="TOKEN_REUSE_DETECTED",
        )

    if token_record.expires_at <= now:
        token_record.revoked_at = now
        await db.commit()
        raise AuthenticationError(
            message="Refresh token has expired.",
            code="REFRESH_TOKEN_EXPIRED",
        )

    user_stmt = (
        select(User)
        .options(selectinload(User.role), selectinload(User.business))
        .where(User.id == token_record.user_id)
    )
    user_result = await db.execute(user_stmt)
    user = user_result.scalar_one_or_none()

    if user is None or not user.is_active or user.business is None or not user.business.is_active:
        token_record.revoked_at = now
        await db.commit()
        raise AuthenticationError(
            message="User or business account is inactive.",
            code="INACTIVE_OR_MISSING_USER",
        )

    new_raw_refresh = generate_refresh_token()
    new_token_id = uuid.uuid4()
    new_record = RefreshToken(
        id=new_token_id,
        user_id=user.id,
        business_id=user.business_id,
        family_id=token_record.family_id,
        token_hash=hash_token(new_raw_refresh),
        expires_at=get_refresh_token_expiry(),
    )
    db.add(new_record)
    await db.flush()

    token_record.revoked_at = now
    token_record.replaced_by_id = new_token_id

    access_token, _, _ = create_access_token(
        user_id=user.id,
        business_id=user.business_id,
        role=user.role.name,
    )
    await db.commit()

    settings = get_settings()
    return (
        access_token,
        settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        new_raw_refresh,
        to_user_profile(user),
    )


async def logout_user(
    db: AsyncSession,
    *,
    raw_refresh_token: str | None = None,
    raw_access_token: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> None:
    """Idempotently revoke refresh token in PostgreSQL and access token JTI in Redis."""
    actor_id: uuid.UUID | None = None
    business_id: uuid.UUID | None = None

    if raw_refresh_token:
        digest = hash_token(raw_refresh_token)
        result = await db.execute(select(RefreshToken).where(RefreshToken.token_hash == digest))
        token_record = result.scalar_one_or_none()
        if token_record is not None:
            actor_id = token_record.user_id
            business_id = token_record.business_id
            if token_record.revoked_at is None:
                token_record.revoked_at = datetime.now(UTC)

    if raw_access_token:
        try:
            payload = decode_access_token(raw_access_token)
            jti = str(payload["jti"])
            exp = int(payload["exp"])
            ttl = max(0, exp - int(datetime.now(UTC).timestamp()))
            actor_id = actor_id or uuid.UUID(str(payload["sub"]))
            business_id = business_id or uuid.UUID(str(payload["business_id"]))
            try:
                await revoke_access_token_jti(jti, ttl_seconds=ttl)
            except Exception as exc:
                logger.warning("Redis unavailable during logout JTI revocation: %s", exc)
        except AuthenticationError:
            pass

    if actor_id is not None:
        await record_audit_event(
            db,
            event_type="LOGOUT",
            business_id=business_id,
            actor_id=actor_id,
            entity_type="user",
            entity_id=actor_id,
            request_id=request_id,
            ip_address=ip_address,
        )
    await db.commit()


async def update_own_profile(
    db: AsyncSession,
    user: User,
    payload: UpdateProfileRequest,
) -> UserProfileResponse:
    """Update only permitted self-service profile fields."""
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.phone is not None:
        user.phone = payload.phone
    await db.commit()
    await db.refresh(user)
    return to_user_profile(user)


async def change_own_password(
    db: AsyncSession,
    user: User,
    payload: ChangePasswordRequest,
    *,
    raw_access_token: str | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> None:
    """Verify current password, update hash, and revoke all active sessions."""
    if not verify_password(payload.current_password, user.password_hash):
        raise AuthenticationError(
            message="Current password is incorrect.",
            code="INVALID_CURRENT_PASSWORD",
        )

    user.password_hash = hash_password(payload.new_password)
    await _revoke_all_user_refresh_tokens(db, user.id)

    if raw_access_token:
        try:
            jwt_payload = decode_access_token(raw_access_token)
            ttl = max(0, int(jwt_payload["exp"]) - int(datetime.now(UTC).timestamp()))
            await revoke_access_token_jti(str(jwt_payload["jti"]), ttl_seconds=ttl)
        except Exception as exc:
            logger.warning("Could not revoke access JTI on password change: %s", exc)

    await record_audit_event(
        db,
        event_type="PASSWORD_CHANGED",
        business_id=user.business_id,
        actor_id=user.id,
        entity_type="user",
        entity_id=user.id,
        request_id=request_id,
        ip_address=ip_address,
    )
    await db.commit()


async def request_password_reset(
    db: AsyncSession,
    email: str,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> ForgotPasswordResponse:
    """Create a single-use password reset token without revealing account existence."""
    settings = get_settings()
    normalized_email = email.strip().lower()
    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalar_one_or_none()

    dev_token: str | None = None
    if user is not None and user.is_active:
        now = datetime.now(UTC)
        # Invalidate previous unused reset tokens for this user
        await db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        raw_reset_token = secrets.token_urlsafe(32)
        reset_record = PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_reset_token),
            expires_at=now + timedelta(minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES),
        )
        db.add(reset_record)

        await record_audit_event(
            db,
            event_type="PASSWORD_RESET_REQUESTED",
            business_id=user.business_id,
            actor_id=user.id,
            entity_type="user",
            entity_id=user.id,
            request_id=request_id,
            ip_address=ip_address,
        )
        await db.commit()

        if settings.SMTP_ENABLED:
            await send_password_reset_email(
                recipient=user.email,
                raw_reset_token=raw_reset_token,
                expires_minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES,
            )
        elif settings.is_development:
            dev_token = raw_reset_token

    return ForgotPasswordResponse(
        message=(
            "If an active account exists for that email, "
            "password reset instructions have been issued."
        ),
        dev_reset_token=dev_token,
    )


async def complete_password_reset(
    db: AsyncSession,
    payload: ResetPasswordRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> None:
    """Validate single-use reset token, update password, and revoke active sessions."""
    token_digest = hash_token(payload.token)
    stmt = (
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_digest)
        .with_for_update()
    )
    result = await db.execute(stmt)
    reset_record = result.scalar_one_or_none()

    now = datetime.now(UTC)
    if reset_record is None or reset_record.used_at is not None or reset_record.expires_at <= now:
        raise AuthenticationError(
            message="Password reset token is invalid or has expired.",
            code="INVALID_OR_EXPIRED_RESET_TOKEN",
        )

    user_result = await db.execute(select(User).where(User.id == reset_record.user_id))
    user = user_result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthenticationError(
            message="User account is inactive or does not exist.",
            code="INACTIVE_OR_MISSING_USER",
        )

    user.password_hash = hash_password(payload.new_password)
    reset_record.used_at = now
    await _revoke_all_user_refresh_tokens(db, user.id)

    await record_audit_event(
        db,
        event_type="PASSWORD_RESET_COMPLETED",
        business_id=user.business_id,
        actor_id=user.id,
        entity_type="user",
        entity_id=user.id,
        request_id=request_id,
        ip_address=ip_address,
    )
    await db.commit()
