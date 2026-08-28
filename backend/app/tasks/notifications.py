"""Task module structure for future low-stock, purchase, and email notifications.

Actual task implementations will be added in the Notifications & Alerts phase.
"""

from app.core.config import get_settings


def background_tasks_enabled() -> bool:
    """Return True when Celery background processing is enabled."""
    return get_settings().CELERY_ENABLED
