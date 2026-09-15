import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError

logger = logging.getLogger(__name__)


def _recipient_domain(email: str) -> str:
    return email.rsplit("@", 1)[-1] if "@" in email else "unknown"


def send_email_sync(*, recipient: str, subject: str, body_text: str) -> None:
    """Send a plain-text email synchronously via configured SMTP server."""
    settings = get_settings()
    if not settings.SMTP_ENABLED:
        raise ServiceUnavailableError(
            message="Email delivery is not enabled.",
            code="SMTP_NOT_ENABLED",
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
    msg["To"] = recipient
    msg.set_content(body_text)

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
        server.ehlo()
        if settings.SMTP_USE_TLS:
            server.starttls()
            server.ehlo()
        if settings.SMTP_USER:
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.send_message(msg)

    logger.info(
        "SMTP email dispatched (recipient_domain=%s, subject=%s)",
        _recipient_domain(recipient),
        subject,
    )


async def send_password_reset_email(
    *,
    recipient: str,
    raw_reset_token: str,
    expires_minutes: int,
) -> None:
    """Send password reset instructions via Celery (if enabled) or async-wrapped SMTP."""
    settings = get_settings()
    if not settings.SMTP_ENABLED:
        return

    reset_url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/reset-password?token={raw_reset_token}"
    subject = f"{settings.APP_NAME} — Password Reset Instructions"
    body_text = (
        f"Hello,\n\n"
        f"A password reset was requested for your {settings.APP_NAME} account.\n"
        f"Use the link below within {expires_minutes} minutes to set a new password:\n\n"
        f"{reset_url}\n\n"
        f"If you did not request this change, you can safely ignore this email.\n"
    )

    try:
        if settings.CELERY_ENABLED:
            from app.tasks.notifications import send_email_task

            send_email_task.delay(recipient=recipient, subject=subject, body_text=body_text)
        else:
            await asyncio.to_thread(
                send_email_sync,
                recipient=recipient,
                subject=subject,
                body_text=body_text,
            )
    except Exception as exc:
        logger.error(
            "Failed to dispatch password reset email (recipient_domain=%s, error=%s)",
            _recipient_domain(recipient),
            type(exc).__name__,
        )
        raise ServiceUnavailableError(
            message="Password reset email delivery is currently unavailable.",
            code="EMAIL_DELIVERY_FAILED",
        ) from exc
