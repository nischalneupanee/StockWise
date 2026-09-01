import uuid
from collections.abc import Callable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.rbac import Permission, RoleName, has_permission
from app.core.redis import is_access_token_revoked
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Authenticate the current request via Bearer JWT and load the active User."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError(
            message="Authentication credentials were not provided.",
            code="MISSING_CREDENTIALS",
        )

    payload = decode_access_token(credentials.credentials)
    jti = str(payload["jti"])
    if await is_access_token_revoked(jti):
        raise AuthenticationError(
            message="Token has been revoked.",
            code="TOKEN_REVOKED",
        )

    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except ValueError as exc:
        raise AuthenticationError(
            message="Invalid token subject.",
            code="INVALID_TOKEN",
        ) from exc

    stmt = (
        select(User)
        .options(selectinload(User.role), selectinload(User.business))
        .where(User.id == user_id)
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise AuthenticationError(
            message="User account is inactive or does not exist.",
            code="INACTIVE_OR_MISSING_USER",
        )
    if user.business is None or not user.business.is_active:
        raise AuthenticationError(
            message="Business account is inactive.",
            code="INACTIVE_BUSINESS",
        )
    return user


def require_roles(*allowed_roles: RoleName | str) -> Callable[[User], User]:
    """FastAPI dependency factory enforcing RBAC role membership."""
    normalized = {str(r) for r in allowed_roles}

    async def _role_checker(current_user: User = Depends(get_current_user)) -> User:
        role_name = current_user.role.name if current_user.role else ""
        if role_name not in normalized:
            raise AuthorizationError(
                message="You do not have permission to perform this action.",
                code="INSUFFICIENT_PERMISSIONS",
            )
        return current_user

    return _role_checker


def require_permission(permission: Permission) -> Callable[[User], User]:
    """FastAPI dependency factory enforcing granular permission checks."""

    async def _permission_checker(
        current_user: User = Depends(get_current_user),
    ) -> User:
        role_name = current_user.role.name if current_user.role else ""
        if not has_permission(role_name, permission):
            raise AuthorizationError(
                message="You do not have permission to perform this action.",
                code="INSUFFICIENT_PERMISSIONS",
            )
        return current_user

    return _permission_checker
