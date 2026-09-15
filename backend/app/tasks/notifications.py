"""Celery background tasks for email and operational notifications."""

import logging
import smtplib

from app.core.config import get_settings
from app.services.email_service import send_email_sync
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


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
