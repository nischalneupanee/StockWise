from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.settings import BusinessSettingsResponse, BusinessSettingsUpdateRequest
from app.services import settings_service

router = APIRouter(prefix="/settings", tags=["Business Settings"])


@router.get("", response_model=BusinessSettingsResponse)
async def get_settings_endpoint(
    current_user: User = Depends(require_permission(Permission.SETTINGS_READ)),
    db: AsyncSession = Depends(get_db),
) -> BusinessSettingsResponse:
    """Retrieve business profile and operational settings."""
    return await settings_service.get_business_settings(db, current_user.business_id)


@router.patch("", response_model=BusinessSettingsResponse)
async def update_settings_endpoint(
    payload: BusinessSettingsUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.SETTINGS_WRITE)),
    db: AsyncSession = Depends(get_db),
) -> BusinessSettingsResponse:
    """Update business profile and operational settings (Admin only)."""
    request_id = getattr(request.state, "request_id", None)
    ip_address = request.client.host if request.client else None
    return await settings_service.update_business_settings(
        db,
        current_user,
        payload,
        request_id=request_id,
        ip_address=ip_address,
    )
