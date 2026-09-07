import asyncio
import uuid
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.db.session import get_db
from app.main import create_app
from app.models.audit import AuditLog
from app.services.inventory_service import reconcile_product_stock

REGISTER_PAYLOAD = {
    "business_name": "Biratnagar Logistics",
    "admin_full_name": "Prakash Koirala",
    "admin_email": "prakash@biratnagar.example.com",
    "password": "AdminPassword123!",
    "password_confirmation": "AdminPassword123!",
}


async def _setup_admin(client: AsyncClient) -> tuple[dict[str, str], uuid.UUID]:
    reg = await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "prakash@biratnagar.example.com", "password": "AdminPassword123!"},
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, uuid.UUID(
        reg.json()["business_id"]
    )


@pytest.mark.asyncio
async def test_inventory_adjustments_ledger_valuation_and_idempotency(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, business_id = await _setup_admin(client)

    # Create two products: one with stock=10 (low_stock threshold=10), one with stock=0
    p1 = (
        await client.post(
            "/api/v1/products",
            headers=headers,
            json={
                "name": "Rice 25kg",
                "sku": "RICE-25",
                "purchase_price": "2000.00",
                "selling_price": "2400.00",
                "min_stock_threshold": 10,
                "opening_stock": 10,
            },
        )
    ).json()
    out_prod = await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Cooking Oil 5L",
            "sku": "OIL-5L",
            "purchase_price": "1200.00",
            "selling_price": "1500.00",
            "min_stock_threshold": 5,
            "opening_stock": 0,
        },
    )
    assert out_prod.status_code == 201

    # INCREASE with Idempotency-Key
    idem_key = str(uuid.uuid4())
    adj_inc = await client.post(
        "/api/v1/inventory/adjustments",
        headers={**headers, "Idempotency-Key": idem_key},
        json={
            "product_id": p1["id"],
            "mode": "INCREASE",
            "quantity": 15,
            "reason": "Manual stock-in from warehouse",
        },
    )
    assert adj_inc.status_code == 200
    assert adj_inc.json()["previous_quantity"] == 10
    assert adj_inc.json()["new_quantity"] == 25

    # Repeat exact same request with same Idempotency-Key -> cached, stock stays 25
    adj_repeat = await client.post(
        "/api/v1/inventory/adjustments",
        headers={**headers, "Idempotency-Key": idem_key},
        json={
            "product_id": p1["id"],
            "mode": "INCREASE",
            "quantity": 15,
            "reason": "Manual stock-in from warehouse",
        },
    )
    assert adj_repeat.status_code == 200
    assert adj_repeat.json()["new_quantity"] == 25

    # Reuse same Idempotency-Key with different payload -> 409 IDEMPOTENCY_KEY_CONFLICT
    adj_conflict = await client.post(
        "/api/v1/inventory/adjustments",
        headers={**headers, "Idempotency-Key": idem_key},
        json={
            "product_id": p1["id"],
            "mode": "INCREASE",
            "quantity": 99,
            "reason": "Different payload",
        },
    )
    assert adj_conflict.status_code == 409
    assert adj_conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    # DECREASE
    adj_dec = await client.post(
        "/api/v1/inventory/adjustments",
        headers=headers,
        json={
            "product_id": p1["id"],
            "mode": "DECREASE",
            "quantity": 20,
            "reason": "Damaged bags written off",
        },
    )
    assert adj_dec.status_code == 200
    assert adj_dec.json()["new_quantity"] == 5

    # Negative stock prevention
    neg_dec = await client.post(
        "/api/v1/inventory/adjustments",
        headers=headers,
        json={
            "product_id": p1["id"],
            "mode": "DECREASE",
            "quantity": 10,
            "reason": "Should fail",
        },
    )
    assert neg_dec.status_code == 409
    assert neg_dec.json()["error"]["code"] == "INSUFFICIENT_STOCK"

    # SET mode
    adj_set = await client.post(
        "/api/v1/inventory/adjustments",
        headers=headers,
        json={
            "product_id": p1["id"],
            "mode": "SET",
            "quantity": 8,
            "reason": "Cycle count reconciliation",
        },
    )
    assert adj_set.status_code == 200
    assert adj_set.json()["quantity_change"] == 3
    assert adj_set.json()["new_quantity"] == 8

    # Reconcile product.current_stock with ledger SUM(quantity_change)
    current_qty, ledger_sum = await reconcile_product_stock(
        db_session, business_id, uuid.UUID(p1["id"])
    )
    assert current_qty == 8
    assert ledger_sum == 8

    # Summary & valuation (p1: 8 * 2000 = 16000 cost, 8 * 2400 = 19200 retail; p2: 0)
    summary = await client.get("/api/v1/inventory/summary", headers=headers)
    assert summary.status_code == 200
    s_data = summary.json()
    assert s_data["total_active_products"] == 2
    assert s_data["total_units_in_stock"] == 8
    assert s_data["low_stock_count"] == 1
    assert s_data["out_of_stock_count"] == 1
    assert Decimal(s_data["inventory_valuation_cost"]) == Decimal("16000.00")
    assert Decimal(s_data["estimated_retail_value"]) == Decimal("19200.00")

    # Low-stock & out-of-stock endpoints
    low = await client.get("/api/v1/inventory/low-stock", headers=headers)
    assert low.json()["total"] == 1
    assert low.json()["items"][0]["sku"] == "RICE-25"

    out = await client.get("/api/v1/inventory/out-of-stock", headers=headers)
    assert out.json()["total"] == 1
    assert out.json()["items"][0]["sku"] == "OIL-5L"

    # Ledger immutability: no PUT/PATCH/DELETE on movements
    movements_res = await client.get(
        f"/api/v1/inventory/movements?product_id={p1['id']}", headers=headers
    )
    assert movements_res.status_code == 200
    assert movements_res.json()["total"] == 4  # OPENING_STOCK + INC + DEC + SET
    mov_id = movements_res.json()["items"][0]["id"]
    assert (
        await client.delete(f"/api/v1/inventory/movements/{mov_id}", headers=headers)
    ).status_code == 405
    assert (
        await client.patch(f"/api/v1/inventory/movements/{mov_id}", headers=headers, json={})
    ).status_code == 405

    # Staff RBAC: can read overview, cannot read summary/movements or adjust stock
    await client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "full_name": "Front Staff",
            "email": "staff@biratnagar.example.com",
            "password": "StaffPassword123!",
            "role": "staff",
        },
    )
    staff_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "staff@biratnagar.example.com", "password": "StaffPassword123!"},
    )
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
    assert (await client.get("/api/v1/inventory", headers=staff_headers)).status_code == 200
    assert (await client.get("/api/v1/inventory/summary", headers=staff_headers)).status_code == 403
    assert (
        await client.get("/api/v1/inventory/movements", headers=staff_headers)
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/inventory/adjustments",
            headers=staff_headers,
            json={
                "product_id": p1["id"],
                "mode": "INCREASE",
                "quantity": 1,
                "reason": "Unauthorized",
            },
        )
    ).status_code == 403

    # Audit events logged
    logs = (await db_session.execute(select(AuditLog))).scalars().all()
    events = {log.event_type for log in logs}
    assert {
        "OPENING_STOCK_RECORDED",
        "STOCK_INCREASED",
        "STOCK_DECREASED",
        "STOCK_ADJUSTED",
    }.issubset(events)


@pytest.mark.asyncio
async def test_concurrent_stock_decreases_and_idempotency(
    test_engine: AsyncEngine,
) -> None:
    session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def _make_client() -> AsyncClient:
        app = create_app()

        async def _db_override():
            async with session_factory() as s:
                yield s

        app.dependency_overrides[get_db] = _db_override
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver")

    try:
        setup_c = await _make_client()
        headers, business_id = await _setup_admin(setup_c)
        prod = (
            await setup_c.post(
                "/api/v1/products",
                headers=headers,
                json={
                    "name": "Limited Item",
                    "sku": "LIM-10",
                    "purchase_price": "100.00",
                    "selling_price": "150.00",
                    "opening_stock": 10,
                },
            )
        ).json()
        await setup_c.aclose()

        # Two concurrent decreases of 6 from stock=10 -> exactly one succeeds (200), one fails (409)
        async def _decrease() -> int:
            c = await _make_client()
            try:
                r = await c.post(
                    "/api/v1/inventory/adjustments",
                    headers=headers,
                    json={
                        "product_id": prod["id"],
                        "mode": "DECREASE",
                        "quantity": 6,
                        "reason": "Concurrent deduction test",
                    },
                )
                return r.status_code
            finally:
                await c.aclose()

        statuses = await asyncio.gather(_decrease(), _decrease())
        assert sorted(statuses) == [200, 409]

        # Reconcile stock == 4 and matches ledger
        async with session_factory() as verify_session:
            qty, ledger_sum = await reconcile_product_stock(
                verify_session, business_id, uuid.UUID(prod["id"])
            )
            assert qty == 4
            assert ledger_sum == 4
    finally:
        async with test_engine.begin() as conn:
            await conn.execute(
                text(
                    "TRUNCATE TABLE idempotency_keys, inventory_movements, products, "
                    "suppliers, categories, audit_logs, password_reset_tokens, refresh_tokens, "
                    "customers, users, roles, business_settings, businesses CASCADE"
                )
            )
