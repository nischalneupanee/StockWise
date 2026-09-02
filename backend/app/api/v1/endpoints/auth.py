from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import bearer_scheme, get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    BusinessRegisterRequest,
    BusinessRegisterResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    RefreshRequest,
    ResetPasswordRequest,
    TokenResponse,
    UpdateProfileRequest,
    UserProfileResponse,
)
from app.schemas.common import MessageResponse
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])

REFRESH_COOKIE_NAME = "stockwise_refresh_token"


def _set_refresh_cookie(response: Response, raw_refresh: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path=f"{settings.API_V1_PREFIX}/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
        path=f"{settings.API_V1_PREFIX}/auth",
    )


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    request_id = getattr(request.state, "request_id", None)
    ip_address = request.client.host if request.client else None
    return request_id, ip_address


@router.post(
    "/register-business",
    response_model=BusinessRegisterResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_business(
    payload: BusinessRegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> BusinessRegisterResponse:
    """One-time initial business, settings, roles, admin, and walk-in customer setup."""
    request_id, ip_address = _request_meta(request)
    return await auth_service.register_business(
        db,
        payload,
        request_id=request_id,
        ip_address=ip_address,
    )


@router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Authenticate credentials and set HttpOnly refresh cookie + return access token."""
    request_id, ip_address = _request_meta(request)
    access_token, expires_in, raw_refresh, user_profile = await auth_service.login_user(
        db,
        payload,
        request_id=request_id,
        ip_address=ip_address,
    )
    _set_refresh_cookie(response, raw_refresh)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=user_profile,
    )


@router.post("/refresh", response_model=TokenResponse, status_code=status.HTTP_200_OK)
async def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Rotate refresh token atomically and issue a new access token."""
    request_id, ip_address = _request_meta(request)
    raw_refresh = refresh_cookie or (payload.refresh_token if payload else None)
    access_token, expires_in, new_refresh, user_profile = (
        await auth_service.refresh_user_session(
            db,
            raw_refresh,
            request_id=request_id,
            ip_address=ip_address,
        )
    )
    _set_refresh_cookie(response, new_refresh)
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=user_profile,
    )


@router.post("/logout", response_model=MessageResponse, status_code=status.HTTP_200_OK)
async def logout(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Idempotently revoke refresh token and current access token JTI."""
    request_id, ip_address = _request_meta(request)
    raw_refresh = refresh_cookie or (payload.refresh_token if payload else None)
    raw_access = credentials.credentials if credentials else None
    await auth_service.logout_user(
        db,
        raw_refresh_token=raw_refresh,
        raw_access_token=raw_access,
        request_id=request_id,
        ip_address=ip_address,
    )
    _clear_refresh_cookie(response)
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=UserProfileResponse, status_code=status.HTTP_200_OK)
async def get_me(current_user: User = Depends(get_current_user)) -> UserProfileResponse:
    """Return the authenticated user's profile."""
    return auth_service.to_user_profile(current_user)


@router.patch("/me", response_model=UserProfileResponse, status_code=status.HTTP_200_OK)
async def update_me(
    payload: UpdateProfileRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfileResponse:
    """Update permitted self-service profile fields."""
    return await auth_service.update_own_profile(db, current_user, payload)


@router.post(
    "/change-password",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Change own password and revoke all active sessions."""
    request_id, ip_address = _request_meta(request)
    raw_access = credentials.credentials if credentials else None
    await auth_service.change_own_password(
        db,
        current_user,
        payload,
        raw_access_token=raw_access,
        request_id=request_id,
        ip_address=ip_address,
    )
    _clear_refresh_cookie(response)
    return MessageResponse(message="Password changed successfully. Please log in again.")


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
    status_code=status.HTTP_200_OK,
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ForgotPasswordResponse:
    """Request a single-use password reset token without leaking account existence."""
    request_id, ip_address = _request_meta(request)
    return await auth_service.request_password_reset(
        db,
        payload.email,
        request_id=request_id,
        ip_address=ip_address,
    )


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
)
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Complete password reset using a valid single-use reset token."""
    request_id, ip_address = _request_meta(request)
    await auth_service.complete_password_reset(
        db,
        payload,
        request_id=request_id,
        ip_address=ip_address,
    )
    return MessageResponse(message="Password has been reset successfully.")
