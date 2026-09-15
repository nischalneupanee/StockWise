from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.user import User
from app.schemas.reporting import DashboardOverviewResponse
from app.services import reporting_service
from app.utils.date_range import DatePreset

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/overview", response_model=DashboardOverviewResponse)
async def get_dashboard_overview(
    preset: DatePreset = Query(default=DatePreset.LAST_30_DAYS),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.DASHBOARD_READ)),
    db: AsyncSession = Depends(get_db),
) -> DashboardOverviewResponse:
    """Return business-scoped dashboard KPIs with previous-period sales comparison."""
    return await reporting_service.get_dashboard_overview(
        db,
        current_user.business_id,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
    )
