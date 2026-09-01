import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog

_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "password_hash",
        "token",
        "access_token",
        "refresh_token",
        "reset_token",
        "secret",
    }
)


def _sanitize_metadata(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    if not metadata:
        return None
    return {
        k: v for k, v in metadata.items() if k.lower() not in _SENSITIVE_KEYS
    }


async def record_audit_event(
    db: AsyncSession,
    *,
    event_type: str,
    business_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    request_id: str | None = None,
    ip_address: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an immutable audit log entry with sensitive fields stripped."""
    entry = AuditLog(
        business_id=business_id,
        actor_id=actor_id,
        event_type=event_type,
        entity_type=entity_type,
        entity_id=entity_id,
        request_id=request_id,
        ip_address=ip_address,
        metadata_json=_sanitize_metadata(metadata),
    )
    db.add(entry)
    await db.flush()
    return entry
