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
    "business_name": "Kathmandu Mart",
    "admin_full_name": "Aarav Pradhan",
    "admin_email": "aarav@ktmmart.example.com",
    "password": "AdminPassword123!",
    "password_confirmation": "AdminPassword123!",
}


async def _setup_admin_and_products(
    client: AsyncClient,
) -> tuple[dict[str, str], uuid.UUID, dict, dict]:
    reg = await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
    assert reg.status_code == 201
    business_id = uuid.UUID(reg.json()["business_id"])
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "aarav@ktmmart.example.com", "password": "AdminPassword123!"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    p1 = (
        await client.post(
            "/api/v1/products",
            headers=headers,
            json={
                "name": "Green Tea 100g",
                "sku": "TEA-100",
                "purchase_price": "150.00",
                "selling_price": "250.00",
                "opening_stock": 20,
            },
        )
    ).json()
    p2 = (
        await client.post(
            "/api/v1/products",
            headers=headers,
            json={
                "name": "Ceramic Mug",
                "sku": "MUG-01",
                "purchase_price": "200.00",
                "selling_price": "400.00",
                "opening_stock": 5,
            },
        )
    ).json()
    return headers, business_id, p1, p2


@pytest.mark.asyncio
async def test_sale_checkout_payments_invoice_pdf_and_returns(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, business_id, p1, p2 = await _setup_admin_and_products(client)

    # 1. Create DRAFT sale (does not deduct stock)
    draft = (
        await client.post(
            "/api/v1/sales",
            headers=headers,
            json={
                "discount_amount": "50.00",
                "tax_rate": "10.00",
                "notes": "Walk-in retail order",
                "items": [
                    {"product_id": p1["id"], "quantity": 4},
                    {"product_id": p2["id"], "quantity": 2},
                ],
            },
        )
    ).json()
    assert draft["status"] == "DRAFT"
    assert draft["invoice_number"] is None
    # subtotal = 4*250 + 2*400 = 1800; taxable = 1800 - 50 = 1750; tax = 175; grand = 1925
    assert Decimal(draft["subtotal"]) == Decimal("1800.00")
    assert Decimal(draft["tax_amount"]) == Decimal("175.00")
    assert Decimal(draft["grand_total"]) == Decimal("1925.00")
    assert (await client.get(f"/api/v1/products/{p1['id']}", headers=headers)).json()[
        "current_stock"
    ] == 20

    # 2. Complete sale with partial initial payment
    comp_key = str(uuid.uuid4())
    completed = await client.post(
        f"/api/v1/sales/{draft['id']}/complete",
        headers={**headers, "Idempotency-Key": comp_key},
        json={
            "initial_payment": {
                "amount": "1000.00",
                "payment_method": "cash",
                "reference_number": "CASH-01",
            }
        },
    )
    assert completed.status_code == 200
    s_data = completed.json()
    assert s_data["status"] == "COMPLETED"
    assert s_data["payment_status"] == "PARTIALLY_PAID"
    assert s_data["invoice_number"].startswith("INV-2026-")
    assert Decimal(s_data["outstanding_balance"]) == Decimal("925.00")

    # Idempotent replay of completion
    replay = await client.post(
        f"/api/v1/sales/{draft['id']}/complete",
        headers={**headers, "Idempotency-Key": comp_key},
        json={
            "initial_payment": {
                "amount": "1000.00",
                "payment_method": "cash",
                "reference_number": "CASH-01",
            }
        },
    )
    assert replay.status_code == 200
    assert replay.json()["invoice_number"] == s_data["invoice_number"]

    # Stock deducted atomically
    assert (await client.get(f"/api/v1/products/{p1['id']}", headers=headers)).json()[
        "current_stock"
    ] == 16
    assert (await client.get(f"/api/v1/products/{p2['id']}", headers=headers)).json()[
        "current_stock"
    ] == 3

    # 3. Record remaining payment & test overpayment rejection
    overpay = await client.post(
        f"/api/v1/sales/{draft['id']}/payments",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"amount": "950.00", "payment_method": "card"},
    )
    assert overpay.status_code == 409
    assert overpay.json()["error"]["code"] == "OVERPAYMENT_NOT_ALLOWED"

    pay2 = await client.post(
        f"/api/v1/sales/{draft['id']}/payments",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"amount": "925.00", "payment_method": "mobile_wallet"},
    )
    assert pay2.status_code == 201
    sale_after_pay = (await client.get(f"/api/v1/sales/{draft['id']}", headers=headers)).json()
    assert sale_after_pay["payment_status"] == "PAID"
    assert Decimal(sale_after_pay["outstanding_balance"]) == Decimal("0.00")

    # 4. Invoice JSON & PDF generation
    inv_json = await client.get(f"/api/v1/sales/{draft['id']}/invoice", headers=headers)
    assert inv_json.status_code == 200
    assert inv_json.json()["invoice_number"] == s_data["invoice_number"]

    inv_pdf = await client.get(f"/api/v1/sales/{draft['id']}/invoice/pdf", headers=headers)
    assert inv_pdf.status_code == 200
    assert inv_pdf.headers["content-type"] == "application/pdf"
    assert inv_pdf.content.startswith(b"%PDF-")

    # 5. Customer Return: 2 of p1 (restock_eligible=True) and 1 of p2 (restock_eligible=False)
    si_p1 = s_data["items"][0]["id"]
    si_p2 = s_data["items"][1]["id"]
    ret_res = await client.post(
        f"/api/v1/sales/{draft['id']}/returns",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "reason": "Customer returned tea and broken mug",
            "issue_refund": True,
            "refund_method": "cash",
            "items": [
                {"sale_item_id": si_p1, "quantity_returned": 2, "restock_eligible": True},
                {
                    "sale_item_id": si_p2,
                    "quantity_returned": 1,
                    "restock_eligible": False,
                    "reason": "Damaged",
                },
            ],
        },
    )
    assert ret_res.status_code == 201
    ret_data = ret_res.json()
    assert ret_data["return_number"].startswith("RET-2026-")

    refunds_res = await client.get(f"/api/v1/sales/{draft['id']}/refunds", headers=headers)
    assert refunds_res.status_code == 200
    assert len(refunds_res.json()) == 1

    # Only restock_eligible=True (p1) increased stock (16 -> 18); p2 stays 3!
    assert (await client.get(f"/api/v1/products/{p1['id']}", headers=headers)).json()[
        "current_stock"
    ] == 18
    assert (await client.get(f"/api/v1/products/{p2['id']}", headers=headers)).json()[
        "current_stock"
    ] == 3

    # Over-return rejected (p2 had 2 sold, 1 returned, asking 2 more)
    over_ret = await client.post(
        f"/api/v1/sales/{draft['id']}/returns",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "reason": "Too many",
            "items": [{"sale_item_id": si_p2, "quantity_returned": 2, "restock_eligible": True}],
        },
    )
    assert over_ret.status_code == 409
    assert over_ret.json()["error"]["code"] == "RETURN_QUANTITY_EXCEEDED"

    # Cancellation after return is rejected
    cancel_after_ret = await client.post(
        f"/api/v1/sales/{draft['id']}/cancel",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"reason": "Cannot cancel after return"},
    )
    assert cancel_after_ret.status_code == 409
    assert cancel_after_ret.json()["error"]["code"] == "SALE_HAS_RETURNS"

    # Reconcile ledger for both products
    q1, s1 = await reconcile_product_stock(db_session, business_id, uuid.UUID(p1["id"]))
    assert q1 == 18 and s1 == 18
    q2, s2 = await reconcile_product_stock(db_session, business_id, uuid.UUID(p2["id"]))
    assert q2 == 3 and s2 == 3

    # Audit events
    events = {
        log.event_type for log in (await db_session.execute(select(AuditLog))).scalars().all()
    }
    assert {
        "SALE_CREATED",
        "SALE_COMPLETED",
        "PAYMENT_RECORDED",
        "RETURN_ACCEPTED",
        "REFUND_RECORDED",
    }.issubset(events)


@pytest.mark.asyncio
async def test_sale_cancellation_insufficient_stock_and_rbac(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, business_id, p1, p2 = await _setup_admin_and_products(client)

    # Atomic rollback when one item lacks stock (p2 only has 5, ask 6)
    bad_draft = (
        await client.post(
            "/api/v1/sales",
            headers=headers,
            json={
                "items": [
                    {"product_id": p1["id"], "quantity": 5},
                    {"product_id": p2["id"], "quantity": 6},
                ]
            },
        )
    ).json()
    fail_comp = await client.post(
        f"/api/v1/sales/{bad_draft['id']}/complete",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={},
    )
    assert fail_comp.status_code == 409
    assert fail_comp.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    # p1 stock must still be 20 (rolled back)
    assert (await client.get(f"/api/v1/products/{p1['id']}", headers=headers)).json()[
        "current_stock"
    ] == 20

    # Complete a valid sale with payment, then cancel with explicit refund
    ok_draft = (
        await client.post(
            "/api/v1/sales",
            headers=headers,
            json={"items": [{"product_id": p1["id"], "quantity": 5}]},
        )
    ).json()
    await client.post(
        f"/api/v1/sales/{ok_draft['id']}/complete",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"initial_payment": {"amount": "500.00", "payment_method": "cash"}},
    )
    assert (await client.get(f"/api/v1/products/{p1['id']}", headers=headers)).json()[
        "current_stock"
    ] == 15

    cancel_res = await client.post(
        f"/api/v1/sales/{ok_draft['id']}/cancel",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "reason": "Customer cancelled order",
            "refund_collected_payments": True,
            "refund_method": "cash",
        },
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"
    assert cancel_res.json()["payment_status"] == "REFUNDED"
    # Stock restored to 20
    assert (await client.get(f"/api/v1/products/{p1['id']}", headers=headers)).json()[
        "current_stock"
    ] == 20

    # Summary excludes cancelled sale from net_sales_value
    summary = (await client.get("/api/v1/sales/summary", headers=headers)).json()
    assert summary["cancelled_sales_count"] == 1
    assert Decimal(summary["net_sales_value"]) == Decimal("0.00")

    # Staff RBAC: can create/complete/pay/invoice, cannot cancel/return/refund/summary
    await client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "full_name": "Cashier",
            "email": "cashier@ktmmart.example.com",
            "password": "StaffPassword123!",
            "role": "staff",
        },
    )
    staff_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "cashier@ktmmart.example.com", "password": "StaffPassword123!"},
    )
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
    assert (await client.get("/api/v1/sales/summary", headers=staff_headers)).status_code == 403
    assert (
        await client.post(
            f"/api/v1/sales/{ok_draft['id']}/cancel",
            headers={**staff_headers, "Idempotency-Key": str(uuid.uuid4())},
            json={"reason": "Staff attempt"},
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_concurrent_checkouts_and_returns(test_engine: AsyncEngine) -> None:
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
        headers, business_id, p1, p2 = await _setup_admin_and_products(c)
        # p2 has stock=5; create two drafts each requesting 4 of p2
        d1 = (
            await c.post(
                "/api/v1/sales",
                headers=headers,
                json={"items": [{"product_id": p2["id"], "quantity": 4}]},
            )
        ).json()
        d2 = (
            await c.post(
                "/api/v1/sales",
                headers=headers,
                json={"items": [{"product_id": p2["id"], "quantity": 4}]},
            )
        ).json()
        await c.aclose()

        async def _complete(sale_id: str) -> int:
            cli = await _make_client()
            try:
                r = await cli.post(
                    f"/api/v1/sales/{sale_id}/complete",
                    headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
                    json={},
                )
                return r.status_code
            finally:
                await cli.aclose()

        statuses = await asyncio.gather(_complete(d1["id"]), _complete(d2["id"]))
        assert sorted(statuses) == [200, 409]

        async with session_factory() as verify_s:
            qty, ledger_sum = await reconcile_product_stock(
                verify_s, business_id, uuid.UUID(p2["id"])
            )
            assert qty == 1
            assert ledger_sum == 1
    finally:
        async with test_engine.begin() as conn:
            for tbl in (
                "refunds",
                "return_items",
                "returns",
                "payments",
                "sale_items",
                "sales",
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
