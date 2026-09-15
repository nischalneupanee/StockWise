import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.redis import close_redis
from app.db.session import close_db, get_engine
from app.middleware.error_handler import RequestIdMiddleware, register_exception_handlers
from app.middleware.security_headers import SecurityHeadersMiddleware

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application startup and clean shutdown lifecycle."""
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    get_engine()
    logger.info("Starting %s (%s)", settings.APP_NAME, settings.APP_ENV)
    try:
        yield
    finally:
        await close_redis()
        await close_db()
        logger.info("Shutdown complete for %s", settings.APP_NAME)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="StockWise — Inventory & Sales Management Platform API",
        docs_url=None if settings.is_production else f"{settings.API_V1_PREFIX}/docs",
        redoc_url=None if settings.is_production else f"{settings.API_V1_PREFIX}/redoc",
        openapi_url=None if settings.is_production else f"{settings.API_V1_PREFIX}/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.API_V1_PREFIX)

    return app


app = create_app()
