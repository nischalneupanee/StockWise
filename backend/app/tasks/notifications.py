"""Celery background tasks for email and operational notifications."""

import asyncio
import logging
import smtplib
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from celery.signals import worker_ready
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.services.email_service import send_email_sync
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _task_session() -> AsyncIterator[AsyncSession]:
    """Create a NullPool async session bound to the current task's event loop."""
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    try:
        async with session_maker() as session:
            yield session
    finally:
        await engine.dispose()


def background_tasks_enabled() -> bool:
    """Return True when Celery background processing is enabled."""
    return get_settings().CELERY_ENABLED


@celery_app.task(
    name="stockwise.send_email",
    bind=True,
    acks_late=True,
    autoretry_for=(smtplib.SMTPException, OSError, TimeoutError),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=3,
)
def send_email_task(self, *, recipient: str, subject: str, body_text: str) -> None:
    """Deliver an outbound email through the configured SMTP server."""
    domain = recipient.rsplit("@", 1)[-1] if "@" in recipient else "unknown"
    try:
        send_email_sync(recipient=recipient, subject=subject, body_text=body_text)
    except Exception as exc:
        logger.warning(
            "Email task failed (recipient_domain=%s, attempt=%s/%s, error=%s)",
            domain,
            self.request.retries + 1,
            self.max_retries + 1,
            type(exc).__name__,
        )
        raise


@celery_app.task(
    name="stockwise.send_notification_email",
    bind=True,
    acks_late=True,
    autoretry_for=(smtplib.SMTPException, OSError, TimeoutError),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=3,
)
def send_notification_email_task(self, notification_id: str) -> None:
    """Idempotently deliver an operational stock-alert email for a Notification ID."""
    from app.services.notification_service import deliver_notification_email

    async def _run() -> None:
        async with _task_session() as db:
            await deliver_notification_email(db, uuid.UUID(notification_id))

    try:
        asyncio.run(_run())
    except Exception as exc:
        logger.warning(
            "Notification email task failed (notification_id=%s, attempt=%s/%s, error=%s)",
            notification_id,
            self.request.retries + 1,
            self.max_retries + 1,
            type(exc).__name__,
        )
        raise


@celery_app.task(name="stockwise.reconcile_business_alerts", bind=True, acks_late=True)
def reconcile_business_alerts_task(self, business_id: str) -> dict[str, int]:
    """Reconcile active product stock conditions against thresholds in batches."""
    from app.services.notification_service import (
        enqueue_pending_emails,
        reconcile_business_stock_alerts,
    )

    async def _run() -> tuple[int, int, list[uuid.UUID]]:
        async with _task_session() as db:
            scanned, created, pending_ids = await reconcile_business_stock_alerts(
                db, uuid.UUID(business_id)
            )
            await db.commit()
            return scanned, created, pending_ids

    scanned, created, pending_ids = asyncio.run(_run())
    enqueue_pending_emails(pending_ids)
    logger.info(
        "Reconciled stock alerts for business=%s (scanned=%d, created=%d)",
        business_id,
        scanned,
        created,
    )
    return {"scanned": scanned, "created": created}


@celery_app.task(name="stockwise.recover_email_outbox", bind=True, acks_late=True)
def recover_pending_email_outbox_task(self) -> dict[str, int]:
    """Sweep due or stale-locked notification outbox rows and dispatch/deliver them."""
    from app.services.notification_service import recover_pending_email_outbox

    async def _run() -> dict[str, int]:
        async with _task_session() as db:
            return await recover_pending_email_outbox(db, dispatch_via_celery=True)

    result = asyncio.run(_run())
    if result.get("claimed", 0) > 0:
        logger.info("Outbox recovery sweep: %s", result)
    return result


@worker_ready.connect
def _trigger_outbox_recovery_on_worker_start(**_kwargs: object) -> None:
    """Recover any undispatched or stale outbox events when a Celery worker starts."""
    if background_tasks_enabled():
        try:
            recover_pending_email_outbox_task.delay()
        except Exception as exc:
            logger.warning("Failed to trigger startup outbox recovery: %s", type(exc).__name__)
