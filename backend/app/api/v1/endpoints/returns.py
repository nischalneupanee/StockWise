import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.sale import ReturnResponse
from app.services import sales_service

router = APIRouter(prefix="/returns", tags=["Returns"])


@router.get("/{return_id}", response_model=ReturnResponse)
async def get_return(
    return_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.RETURNS_READ)),
    db: AsyncSession = Depends(get_db),
) -> ReturnResponse:
    return await sales_service.get_return(db, current_user.business_id, return_id)
