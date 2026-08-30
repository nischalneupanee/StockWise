import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_health_endpoint(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "StockWise"


@pytest.mark.asyncio
async def test_readiness_endpoint(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/ready")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ready"
    assert data["checks"]["database"] == "up"
    assert data["checks"]["redis"] in {"up", "disabled"}


@pytest.mark.asyncio
async def test_alembic_migrations_applied_in_test_db(db_session: AsyncSession) -> None:
    result = await db_session.execute(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    )
    tables = {row[0] for row in result.fetchall()}
    expected_tables = {
        "alembic_version",
        "businesses",
        "business_settings",
        "roles",
        "users",
        "refresh_tokens",
        "password_reset_tokens",
    }
    assert expected_tables.issubset(tables)
