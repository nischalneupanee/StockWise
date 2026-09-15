"""Celery background tasks for email and operational notifications."""

from app.core.config import get_settings
from app.services.email_service import send_email_sync
from app.tasks.celery_app import celery_app


def background_tasks_enabled() -> bool:
    """Return True when Celery background processing is enabled."""
    return get_settings().CELERY_ENABLED


@celery_app.task(
    name="stockwise.send_email",
    autoretry_for=(OSError,),
    retry_backoff=True,
    max_retries=3,
)
def send_email_task(*, recipient: str, subject: str, body_text: str) -> None:
    """Deliver an outbound email through the configured SMTP server."""
    send_email_sync(recipient=recipient, subject=subject, body_text=body_text)
