import logging

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.redis import check_redis_health
from app.db.session import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", status_code=status.HTTP_200_OK)
async def health_check() -> dict[str, str]:
    """Liveness check confirming the FastAPI process is running."""
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }


@router.get("/ready", status_code=status.HTTP_200_OK)
async def readiness_check(db: AsyncSession = Depends(get_db)) -> JSONResponse:
    """Readiness check verifying PostgreSQL and Redis connectivity."""
    settings = get_settings()
    checks: dict[str, str] = {}

    db_ok = False
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
        checks["database"] = "up"
    except Exception as exc:
        logger.warning("Database readiness check failed: %s", exc)
        checks["database"] = "down"

    if settings.REDIS_ENABLED:
        redis_ok = await check_redis_health()
        checks["redis"] = "up" if redis_ok else "down"
    else:
        redis_ok = True
        checks["redis"] = "disabled"

    is_ready = db_ok and redis_ok
    return JSONResponse(
        status_code=status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "status": "ready" if is_ready else "unavailable",
            "checks": checks,
        },
    )
