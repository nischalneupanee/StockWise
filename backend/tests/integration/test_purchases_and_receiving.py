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
from app.models.inventory import InventoryMovement
from app.models.purchase import PurchaseReceipt
from app.services.inventory_service import reconcile_product_stock

REGISTER_PAYLOAD = {
    "business_name": "Chitwan Traders",
    "admin_full_name": "Deepak Poudel",
    "admin_email": "deepak@chitwan.example.com",
    "password": "AdminPassword123!",
    "password_confirmation": "AdminPassword123!",
}


async def _setup_admin_supplier_products(
    client: AsyncClient,
) -> tuple[dict[str, str], uuid.UUID, str, dict, dict]:
    reg = await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
    assert reg.status_code == 201
    business_id = uuid.UUID(reg.json()["business_id"])
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "deepak@chitwan.example.com", "password": "AdminPassword123!"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    sup = (
        await client.post(
            "/api/v1/suppliers",
            headers=headers,
            json={"name": "Narayani Wholesalers", "email": "sales@narayani.example.com"},
        )
    ).json()

    # Product A: existing stock 10 @ 100.00
    prod_a = (
        await client.post(
            "/api/v1/products",
            headers=headers,
            json={
                "name": "Widget Alpha",
                "sku": "WID-A",
                "purchase_price": "100.00",
                "selling_price": "150.00",
                "opening_stock": 10,
            },
        )
    ).json()

    # Product B: existing stock 0 @ 200.00
    prod_b = (
        await client.post(
            "/api/v1/products",
            headers=headers,
            json={
                "name": "Widget Beta",
                "sku": "WID-B",
                "purchase_price": "200.00",
                "selling_price": "300.00",
                "opening_stock": 0,
            },
        )
    ).json()

    return headers, business_id, sup["id"], prod_a, prod_b


@pytest.mark.asyncio
async def test_purchase_lifecycle_partial_full_receiving_and_weighted_avg_cost(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, business_id, sup_id, prod_a, prod_b = await _setup_admin_supplier_products(client)

    # Create DRAFT purchase
    po_res = await client.post(
        "/api/v1/purchases",
        headers=headers,
        json={
            "supplier_id": sup_id,
            "order_date": "2026-09-10",
            "expected_delivery_date": "2026-09-15",
            "discount_amount": "50.00",
            "tax_amount": "20.00",
            "notes": "Initial restock",
            "items": [
                {"product_id": prod_a["id"], "ordered_quantity": 20, "unit_cost": "130.00"},
                {"product_id": prod_b["id"], "ordered_quantity": 10, "unit_cost": "250.00"},
            ],
        },
    )
    assert po_res.status_code == 201
    po = po_res.json()
    assert po["status"] == "DRAFT"
    assert po["purchase_number"].startswith("PO-2026-")
    # subtotal = 20*130 + 10*250 = 2600 + 2500 = 5100; grand_total = 5100 - 50 + 20 = 5070
    assert Decimal(po["subtotal"]) == Decimal("5100.00")
    assert Decimal(po["grand_total"]) == Decimal("5070.00")

    # Stock unchanged on DRAFT
    assert (await client.get(f"/api/v1/products/{prod_a['id']}", headers=headers)).json()[
        "current_stock"
    ] == 10

    # Update DRAFT purchase
    upd = await client.patch(
        f"/api/v1/purchases/{po['id']}",
        headers=headers,
        json={"notes": "Updated restock note"},
    )
    assert upd.status_code == 200
    assert upd.json()["notes"] == "Updated restock note"

    # Cannot receive DRAFT purchase
    item_a_id = po["items"][0]["id"]
    item_b_id = po["items"][1]["id"]
    draft_recv = await client.post(
        f"/api/v1/purchases/{po['id']}/receipts",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "received_date": "2026-09-11",
            "items": [{"purchase_item_id": item_a_id, "received_quantity": 5}],
        },
    )
    assert draft_recv.status_code == 409
    assert draft_recv.json()["error"]["code"] == "PURCHASE_INVALID_STATUS"

    # Order purchase (DRAFT -> ORDERED)
    ord_res = await client.post(f"/api/v1/purchases/{po['id']}/order", headers=headers)
    assert ord_res.status_code == 200
    assert ord_res.json()["status"] == "ORDERED"

    # Cannot edit after ordering
    edit_after = await client.patch(
        f"/api/v1/purchases/{po['id']}",
        headers=headers,
        json={"notes": "Illegal edit"},
    )
    assert edit_after.status_code == 409

    # Partial Receipt 1: 10 of A @ 130.00, 4 of B @ 250.00
    idem_1 = str(uuid.uuid4())
    r1 = await client.post(
        f"/api/v1/purchases/{po['id']}/receipts",
        headers={**headers, "Idempotency-Key": idem_1},
        json={
            "received_date": "2026-09-11",
            "supplier_delivery_ref": "CHALLAN-01",
            "items": [
                {"purchase_item_id": item_a_id, "received_quantity": 10},
                {"purchase_item_id": item_b_id, "received_quantity": 4},
            ],
        },
    )
    assert r1.status_code == 201
    r1_data = r1.json()
    assert r1_data["receipt_number"].startswith("REC-2026-")
    assert Decimal(r1_data["total_received_value"]) == Decimal("2300.00")

    # Idempotent replay of receipt 1 returns cached response without double-receiving
    r1_replay = await client.post(
        f"/api/v1/purchases/{po['id']}/receipts",
        headers={**headers, "Idempotency-Key": idem_1},
        json={
            "received_date": "2026-09-11",
            "supplier_delivery_ref": "CHALLAN-01",
            "items": [
                {"purchase_item_id": item_a_id, "received_quantity": 10},
                {"purchase_item_id": item_b_id, "received_quantity": 4},
            ],
        },
    )
    assert r1_replay.status_code == 201
    assert r1_replay.json()["id"] == r1_data["id"]

    # Idempotency conflict with different payload
    r1_conflict = await client.post(
        f"/api/v1/purchases/{po['id']}/receipts",
        headers={**headers, "Idempotency-Key": idem_1},
        json={
            "received_date": "2026-09-11",
            "items": [{"purchase_item_id": item_a_id, "received_quantity": 1}],
        },
    )
    assert r1_conflict.status_code == 409
    assert r1_conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    # Check PO status == PARTIALLY_RECEIVED and weighted-average cost:
    # Product A had 10 @ 100.00, received 10 @ 130.00 => (1000 + 1300) / 20 = 115.00
    # Product B had 0 @ 200.00, received 4 @ 250.00 => 250.00
    po_after_r1 = (await client.get(f"/api/v1/purchases/{po['id']}", headers=headers)).json()
    assert po_after_r1["status"] == "PARTIALLY_RECEIVED"

    pa_after = (await client.get(f"/api/v1/products/{prod_a['id']}", headers=headers)).json()
    pb_after = (await client.get(f"/api/v1/products/{prod_b['id']}", headers=headers)).json()
    assert pa_after["current_stock"] == 20
    assert Decimal(pa_after["purchase_price"]) == Decimal("115.00")
    assert pb_after["current_stock"] == 4
    assert Decimal(pb_after["purchase_price"]) == Decimal("250.00")

    # Atomicity test: multi-item receipt where item_b exceeds remaining (6 remaining, ask 7)
    bad_r = await client.post(
        f"/api/v1/purchases/{po['id']}/receipts",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "received_date": "2026-09-12",
            "items": [
                {"purchase_item_id": item_a_id, "received_quantity": 5},
                {"purchase_item_id": item_b_id, "received_quantity": 7},
            ],
        },
    )
    assert bad_r.status_code == 409
    assert bad_r.json()["error"]["code"] == "PURCHASE_QUANTITY_EXCEEDED"
    # Item A stock must still be 20 (rolled back!)
    assert (await client.get(f"/api/v1/products/{prod_a['id']}", headers=headers)).json()[
        "current_stock"
    ] == 20

    # Partial Receipt 2 (remaining 10 of A, 6 of B) -> RECEIVED
    r2 = await client.post(
        f"/api/v1/purchases/{po['id']}/receipts",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "received_date": "2026-09-12",
            "items": [
                {"purchase_item_id": item_a_id, "received_quantity": 10},
                {"purchase_item_id": item_b_id, "received_quantity": 6},
            ],
        },
    )
    assert r2.status_code == 201
    po_after_r2 = (await client.get(f"/api/v1/purchases/{po['id']}", headers=headers)).json()
    assert po_after_r2["status"] == "RECEIVED"

    # Cannot receive on already RECEIVED purchase or cancel RECEIVED purchase
    assert (
        await client.post(
            f"/api/v1/purchases/{po['id']}/receipts",
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "received_date": "2026-09-12",
                "items": [{"purchase_item_id": item_a_id, "received_quantity": 1}],
            },
        )
    ).status_code == 409
    assert (
        await client.post(
            f"/api/v1/purchases/{po['id']}/cancel",
            headers=headers,
            json={"reason": "Too late"},
        )
    ).status_code == 409

    # Receipt history & immutability
    receipts_list = (
        await client.get(f"/api/v1/purchases/{po['id']}/receipts", headers=headers)
    ).json()
    assert len(receipts_list) == 2
    assert (
        await client.delete(
            f"/api/v1/purchases/{po['id']}/receipts/{r1_data['id']}", headers=headers
        )
    ).status_code == 405

    # Summary & supplier history
    summary = (await client.get("/api/v1/purchases/summary", headers=headers)).json()
    assert summary["total_purchases"] == 1
    assert summary["received_count"] == 1
    assert Decimal(summary["total_ordered_value"]) == Decimal("5070.00")
    assert Decimal(summary["total_received_value"]) == Decimal("5100.00")
    assert summary["outstanding_quantity"] == 0

    sup_hist = (
        await client.get(f"/api/v1/purchases/suppliers/{sup_id}/history", headers=headers)
    ).json()
    assert sup_hist["total"] == 1

    # Reconcile inventory with ledger
    qty_a, sum_a = await reconcile_product_stock(db_session, business_id, uuid.UUID(prod_a["id"]))
    assert qty_a == 30 and sum_a == 30
    qty_b, sum_b = await reconcile_product_stock(db_session, business_id, uuid.UUID(prod_b["id"]))
    assert qty_b == 10 and sum_b == 10

    # Audit events
    events = {
        log.event_type for log in (await db_session.execute(select(AuditLog))).scalars().all()
    }
    assert {
        "PURCHASE_CREATED",
        "PURCHASE_UPDATED",
        "PURCHASE_ORDERED",
        "PURCHASE_PARTIALLY_RECEIVED",
        "PURCHASE_RECEIVED",
    }.issubset(events)


@pytest.mark.asyncio
async def test_cancel_partially_received_preserves_stock_and_rbac(
    client: AsyncClient,
) -> None:
    headers, _, sup_id, prod_a, _ = await _setup_admin_supplier_products(client)

    po = (
        await client.post(
            "/api/v1/purchases",
            headers=headers,
            json={
                "supplier_id": sup_id,
                "order_date": "2026-09-10",
                "items": [
                    {"product_id": prod_a["id"], "ordered_quantity": 10, "unit_cost": "100.00"}
                ],
            },
        )
    ).json()
    await client.post(f"/api/v1/purchases/{po['id']}/order", headers=headers)
    await client.post(
        f"/api/v1/purchases/{po['id']}/receipts",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "received_date": "2026-09-11",
            "items": [{"purchase_item_id": po["items"][0]["id"], "received_quantity": 4}],
        },
    )

    # Cancel partially received PO -> stock (10 + 4 = 14) must remain 14!
    cancel_res = await client.post(
        f"/api/v1/purchases/{po['id']}/cancel",
        headers=headers,
        json={"reason": "Supplier discontinued remaining stock"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"
    assert (await client.get(f"/api/v1/products/{prod_a['id']}", headers=headers)).json()[
        "current_stock"
    ] == 14

    # Staff cannot access purchases
    await client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "full_name": "Staff",
            "email": "staff@chitwan.example.com",
            "password": "StaffPassword123!",
            "role": "staff",
        },
    )
    staff_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "staff@chitwan.example.com", "password": "StaffPassword123!"},
    )
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
    assert (await client.get("/api/v1/purchases", headers=staff_headers)).status_code == 403


@pytest.mark.asyncio
async def test_concurrent_receiving_and_idempotency(test_engine: AsyncEngine) -> None:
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
        c = await _make_client()
        headers, business_id, sup_id, prod_a, _ = await _setup_admin_supplier_products(c)

        po = (
            await c.post(
                "/api/v1/purchases",
                headers=headers,
                json={
                    "supplier_id": sup_id,
                    "order_date": "2026-09-10",
                    "items": [
                        {
                            "product_id": prod_a["id"],
                            "ordered_quantity": 10,
                            "unit_cost": "120.00",
                        }
                    ],
                },
            )
        ).json()
        await c.post(f"/api/v1/purchases/{po['id']}/order", headers=headers)
        item_id = po["items"][0]["id"]
        await c.aclose()

        # 1. Concurrent duplicate idempotency requests (same key, qty=4) -> only 1 receipt created
        shared_key = str(uuid.uuid4())

        async def _dup_recv() -> int:
            cli = await _make_client()
            try:
                r = await cli.post(
                    f"/api/v1/purchases/{po['id']}/receipts",
                    headers={**headers, "Idempotency-Key": shared_key},
                    json={
                        "received_date": "2026-09-11",
                        "items": [{"purchase_item_id": item_id, "received_quantity": 4}],
                    },
                )
                return r.status_code
            finally:
                await cli.aclose()

        dup_statuses = await asyncio.gather(_dup_recv(), _dup_recv())
        assert all(s in (201, 409) for s in dup_statuses)
        assert 201 in dup_statuses

        # 2. Concurrent partial receipts competing for remaining 6 (each asks 5) -> 1x 201, 1x 409
        async def _competing_recv() -> int:
            cli = await _make_client()
            try:
                r = await cli.post(
                    f"/api/v1/purchases/{po['id']}/receipts",
                    headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
                    json={
                        "received_date": "2026-09-11",
                        "items": [{"purchase_item_id": item_id, "received_quantity": 5}],
                    },
                )
                return r.status_code
            finally:
                await cli.aclose()

        comp_statuses = await asyncio.gather(_competing_recv(), _competing_recv())
        assert sorted(comp_statuses) == [201, 409]

        # Final stock: 10 (opening) + 4 + 5 = 19; reconciled with ledger
        async with session_factory() as verify_s:
            qty, ledger_sum = await reconcile_product_stock(
                verify_s, business_id, uuid.UUID(prod_a["id"])
            )
            assert qty == 19
            assert ledger_sum == 19
            receipts = (
                (
                    await verify_s.execute(
                        select(PurchaseReceipt).where(
                            PurchaseReceipt.purchase_id == uuid.UUID(po["id"])
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert len(receipts) == 2
            movs = (
                (
                    await verify_s.execute(
                        select(InventoryMovement).where(
                            InventoryMovement.product_id == uuid.UUID(prod_a["id"])
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert len(movs) == 3  # OPENING_STOCK + 2 PURCHASE_RECEIPT
    finally:
        async with test_engine.begin() as conn:
            for tbl in (
                "purchase_receipt_items",
                "purchase_receipts",
                "purchase_items",
                "purchases",
                "idempotency_keys",
                "inventory_movements",
                "products",
                "suppliers",
                "categories",
                "audit_logs",
                "password_reset_tokens",
                "refresh_tokens",
                "customers",
                "users",
                "roles",
                "business_settings",
                "businesses",
            ):
                await conn.execute(text(f"DELETE FROM {tbl}"))
