import logging
import smtplib
from unittest.mock import MagicMock, patch

import pytest

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError
from app.services.email_service import send_password_reset_email
from app.tasks.celery_app import celery_app
from app.tasks.notifications import logger as notifications_logger
from app.tasks.notifications import send_email_task


def test_celery_app_configuration_and_task_registration() -> None:
    assert "stockwise.send_email" in celery_app.tasks
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.worker_prefetch_multiplier == 1
    assert send_email_task.max_retries == 3
    assert send_email_task.retry_backoff is True
    assert smtplib.SMTPException in send_email_task.autoretry_for
    assert OSError in send_email_task.autoretry_for


@pytest.mark.asyncio
async def test_send_password_reset_email_dispatches_to_celery_without_leaking_token(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("SMTP_ENABLED", "true")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("CELERY_ENABLED", "true")
    monkeypatch.setenv("FRONTEND_BASE_URL", "http://localhost:5173")
    get_settings.cache_clear()

    secret_token = "SUPER_SECRET_RESET_TOKEN_12345"
    try:
        with (
            caplog.at_level(logging.INFO),
            patch("app.tasks.notifications.send_email_task.delay") as mock_delay,
        ):
            await send_password_reset_email(
                recipient="alice@stockwise.np",
                raw_reset_token=secret_token,
                expires_minutes=30,
            )
            mock_delay.assert_called_once()
            kwargs = mock_delay.call_args.kwargs
            assert kwargs["recipient"] == "alice@stockwise.np"
            assert f"token={secret_token}" in kwargs["body_text"]
            assert secret_token not in caplog.text
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_send_password_reset_email_celery_dispatch_failure_raises_503(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("SMTP_ENABLED", "true")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("CELERY_ENABLED", "true")
    get_settings.cache_clear()

    secret_token = "DO_NOT_LOG_THIS_TOKEN_98765"
    try:
        with (
            caplog.at_level(logging.ERROR),
            patch(
                "app.tasks.notifications.send_email_task.delay",
                side_effect=OSError("Broker unreachable"),
            ),
            pytest.raises(ServiceUnavailableError) as exc_info,
        ):
            await send_password_reset_email(
                recipient="bob@stockwise.np",
                raw_reset_token=secret_token,
                expires_minutes=30,
            )
        assert exc_info.value.code == "EMAIL_DELIVERY_FAILED"
        assert secret_token not in caplog.text
    finally:
        get_settings.cache_clear()


def test_send_email_task_executes_sync_smtp_and_logs_failures_safely(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv("SMTP_ENABLED", "true")
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_USE_TLS", "false")
    get_settings.cache_clear()

    secret_token = "TASK_SECRET_TOKEN_4567"
    try:
        smtp_instance = MagicMock()
        smtp_cm = MagicMock()
        smtp_cm.__enter__.return_value = smtp_instance
        smtp_cm.__exit__.return_value = False

        with patch("app.services.email_service.smtplib.SMTP", return_value=smtp_cm):
            send_email_task.run(
                recipient="worker@stockwise.np",
                subject="StockWise Reset",
                body_text=f"http://localhost:5173/reset-password?token={secret_token}",
            )
            smtp_instance.send_message.assert_called_once()

        with (
            patch.object(notifications_logger, "warning") as mock_warn,
            patch(
                "app.services.email_service.smtplib.SMTP",
                side_effect=smtplib.SMTPConnectError(421, b"Service unavailable"),
            ),
            pytest.raises(smtplib.SMTPConnectError),
        ):
            send_email_task.run(
                recipient="worker@stockwise.np",
                subject="StockWise Reset",
                body_text=f"http://localhost:5173/reset-password?token={secret_token}",
            )
        mock_warn.assert_called_once()
        warn_args_str = " ".join(str(a) for a in mock_warn.call_args.args)
        assert secret_token not in warn_args_str
        assert "stockwise.np" in warn_args_str
    finally:
        get_settings.cache_clear()
