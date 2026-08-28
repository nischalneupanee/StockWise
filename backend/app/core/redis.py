import logging

from redis.asyncio import Redis

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_redis_client: Redis | None = None


def get_redis_client() -> Redis | None:
    """Return or lazily initialize the async Redis client when enabled."""
    global _redis_client
    settings = get_settings()
    if not settings.REDIS_ENABLED:
        return None
    if _redis_client is None:
        _redis_client = Redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
    return _redis_client


async def close_redis() -> None:
    """Close the async Redis client on shutdown."""
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None


async def check_redis_health() -> bool:
    """Ping Redis and return True if healthy (or False on failure)."""
    client = get_redis_client()
    if client is None:
        return True
    try:
        return bool(await client.ping())
    except Exception as exc:
        logger.warning("Redis health check failed: %s", exc)
        return False


async def revoke_access_token_jti(jti: str, ttl_seconds: int) -> None:
    """Store a revoked access token JTI in Redis until its natural expiration."""
    client = get_redis_client()
    if client is None or ttl_seconds <= 0:
        return
    await client.setex(f"revoked_jti:{jti}", ttl_seconds, "1")


async def is_access_token_revoked(jti: str) -> bool:
    """Check whether an access token JTI has been revoked."""
    client = get_redis_client()
    if client is None:
        return False
    return bool(await client.exists(f"revoked_jti:{jti}"))
