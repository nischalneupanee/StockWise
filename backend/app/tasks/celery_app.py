from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "stockwise",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.tasks.notifications"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone=settings.DEFAULT_TIMEZONE,
    enable_utc=True,
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    task_soft_time_limit=30,
    task_time_limit=60,
    beat_schedule={
        "recover-notification-email-outbox": {
            "task": "stockwise.recover_email_outbox",
            "schedule": 30.0,
        },
    },
)
