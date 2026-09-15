import hashlib
import logging

from app.core.config import get_settings
from app.core.exceptions import RateLimitError, ServiceUnavailableError
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)


def _hash_identifier(value: str) -> str:
    """Hash sensitive identifiers (such as email) before using them in Redis keys."""
    return hashlib.sha256(value.strip().lower().encode("utf-8")).hexdigest()[:24]


async def enforce_rate_limit(
    *,
    scope: str,
    identifier: str,
    limit: int,
    window_seconds: int,
    hash_identifier: bool = False,
) -> None:
    """Enforce a fixed-window Redis rate limit and raise RateLimitError (429) on breach."""
    settings = get_settings()
    if not settings.RATE_LIMIT_ENABLED:
        return

    client = get_redis_client()
    if client is None:
        if not settings.RATE_LIMIT_FAIL_OPEN:
            raise ServiceUnavailableError(
                message="Rate limiting service is unavailable.",
                code="RATE_LIMIT_UNAVAILABLE",
            )
        return

    key_id = _hash_identifier(identifier) if hash_identifier else identifier.strip()
    key = f"ratelimit:{scope}:{key_id}"

    try:
        current = await client.incr(key)
        if current == 1:
            await client.expire(key, window_seconds)
        ttl = await client.ttl(key)
        if ttl < 0:
            await client.expire(key, window_seconds)
            ttl = window_seconds
    except Exception as exc:
        logger.warning("Redis rate-limit check failed for scope=%s: %s", scope, exc)
        if not settings.RATE_LIMIT_FAIL_OPEN:
            raise ServiceUnavailableError(
                message="Rate limiting service is temporarily unavailable.",
                code="RATE_LIMIT_UNAVAILABLE",
            ) from exc
        return

    if current > limit:
        retry_after = max(1, int(ttl))
        raise RateLimitError(
            message="Too many requests. Please wait before trying again.",
            retry_after=retry_after,
            details={"retry_after_seconds": retry_after},
        )
