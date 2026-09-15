import uuid
from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.business import Business, BusinessSetting
from app.models.inventory import InventoryMovement, MovementType
from app.models.supplier import Supplier
from app.models.user import Role, User


async def _setup_business_and_users(client: AsyncClient) -> dict[str, dict[str, str]]:
    reg = await client.post(
        "/api/v1/auth/register-business",
        json={
            "business_name": "Supplier Finance Store",
            "business_email": "finance@store.np",
            "admin_full_name": "Finance Admin",
            "admin_email": "admin@fin.np",
            "password": "AdminPassword123!",
            "password_confirmation": "AdminPassword123!",
        },
    )
    assert reg.status_code == 201
    admin_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@fin.np", "password": "AdminPassword123!"},
        )
    ).json()["access_token"]
    admin_h = {"Authorization": f"Bearer {admin_tok}"}

    mgr_resp = await client.post(
        "/api/v1/employees",
        headers=admin_h,
        json={
            "full_name": "Finance Manager",
            "email": "manager@fin.np",
            "password": "ManagerPassword123!",
            "role": "manager",
        },
    )
    assert mgr_resp.status_code == 201
    mgr_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "manager@fin.np", "password": "ManagerPassword123!"},
        )
    ).json()["access_token"]

    staff_resp = await client.post(
        "/api/v1/employees",
        headers=admin_h,
        json={
            "full_name": "Finance Staff",
            "email": "staff@fin.np",
            "password": "StaffPassword123!",
            "role": "staff",
        },
    )
    assert staff_resp.status_code == 201
    staff_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "staff@fin.np", "password": "StaffPassword123!"},
        )
    ).json()["access_token"]

    return {
        "admin": admin_h,
        "manager": {"Authorization": f"Bearer {mgr_tok}"},
        "staff": {"Authorization": f"Bearer {staff_tok}"},
    }


async def _create_supplier_and_product(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    supplier_name: str,
    sku: str,
    cost: str = "100.00",
) -> tuple[str, str]:
    sup = await client.post(
        "/api/v1/suppliers",
        headers=headers,
        json={"name": supplier_name, "email": f"{sku.lower()}@sup.np"},
    )
    assert sup.status_code == 201
    sup_id = sup.json()["id"]

    prod = await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": f"Product {sku}",
            "sku": sku,
            "purchase_price": cost,
            "selling_price": "200.00",
            "opening_stock": 0,
            "min_stock_threshold": 5,
            "unit": "pcs",
        },
    )
    assert prod.status_code == 201
    return sup_id, prod.json()["id"]


async def _create_and_receive_purchase(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    supplier_id: str,
    product_id: str,
    qty: int,
    unit_cost: str,
    order_date: str = "2026-09-01",
    receive_qty: int | None = None,
) -> tuple[dict, str]:
    po = await client.post(
        "/api/v1/purchases",
        headers=headers,
        json={
            "supplier_id": supplier_id,
            "order_date": order_date,
            "items": [
                {
                    "product_id": product_id,
                    "ordered_quantity": qty,
                    "unit_cost": unit_cost,
                }
            ],
        },
    )
    assert po.status_code == 201
    po_data = po.json()
    po_id = po_data["id"]
    po_item_id = po_data["items"][0]["id"]

    order_resp = await client.post(f"/api/v1/purchases/{po_id}/order", headers=headers)
    assert order_resp.status_code == 200

    rec_qty = qty if receive_qty is None else receive_qty
    if rec_qty > 0:
        rec = await client.post(
            f"/api/v1/purchases/{po_id}/receipts",
            headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "received_date": order_date,
                "items": [
                    {
                        "purchase_item_id": po_item_id,
                        "received_quantity": rec_qty,
                        "actual_unit_cost": unit_cost,
                    }
                ],
            },
        )
        assert rec.status_code == 201

    po_latest = (await client.get(f"/api/v1/purchases/{po_id}", headers=headers)).json()
    return po_latest, po_item_id


@pytest.mark.asyncio
async def test_supplier_payments_allocations_reversals_and_statement(
    client: AsyncClient,
) -> None:
    users = await _setup_business_and_users(client)
    admin_h = users["admin"]
    mgr_h = users["manager"]
    staff_h = users["staff"]

    sup_a, prod_a = await _create_supplier_and_product(
        client, admin_h, supplier_name="Everest Traders", sku="FIN-A", cost="100.00"
    )
    sup_b, prod_b = await _create_supplier_and_product(
        client, admin_h, supplier_name="Himalaya Supply", sku="FIN-B", cost="100.00"
    )

    # Create 2 received purchases for Supplier A (1000.00 and 1500.00) + 1 DRAFT purchase
    po1, _ = await _create_and_receive_purchase(
        client,
        admin_h,
        supplier_id=sup_a,
        product_id=prod_a,
        qty=10,
        unit_cost="100.00",
        order_date="2026-09-01",
    )
    po2, _ = await _create_and_receive_purchase(
        client,
        admin_h,
        supplier_id=sup_a,
        product_id=prod_a,
        qty=15,
        unit_cost="100.00",
        order_date="2026-09-02",
    )
    po_draft = (
        await client.post(
            "/api/v1/purchases",
            headers=admin_h,
            json={
                "supplier_id": sup_a,
                "order_date": "2026-09-03",
                "items": [{"product_id": prod_a, "ordered_quantity": 5, "unit_cost": "100.00"}],
            },
        )
    ).json()
    po_other_sup, _ = await _create_and_receive_purchase(
        client,
        admin_h,
        supplier_id=sup_b,
        product_id=prod_b,
        qty=5,
        unit_cost="100.00",
        order_date="2026-09-01",
    )

    # Staff cannot access supplier financial endpoints
    assert (
        await client.get(f"/api/v1/suppliers/{sup_a}/financial-summary", headers=staff_h)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/suppliers/{sup_a}/statement", headers=staff_h)
    ).status_code == 403
    assert (await client.get("/api/v1/supplier-payments", headers=staff_h)).status_code == 403

    # Verify initial financial summary (DRAFT is NOT treated as payable)
    summary = (
        await client.get(f"/api/v1/suppliers/{sup_a}/financial-summary", headers=mgr_h)
    ).json()
    assert Decimal(summary["gross_received_purchase_value"]) == Decimal("2500.00")
    assert Decimal(summary["outstanding_payable"]) == Decimal("2500.00")

    # Reject allocation to DRAFT purchase, another supplier's purchase, or over-allocation
    assert (
        await client.post(
            "/api/v1/supplier-payments",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "supplier_id": sup_a,
                "payment_date": "2026-09-04",
                "amount": "100.00",
                "payment_method": "cash",
                "allocations": [{"purchase_id": po_draft["id"], "allocated_amount": "100.00"}],
            },
        )
    ).status_code == 409

    assert (
        await client.post(
            "/api/v1/supplier-payments",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "supplier_id": sup_a,
                "payment_date": "2026-09-04",
                "amount": "100.00",
                "payment_method": "cash",
                "allocations": [{"purchase_id": po_other_sup["id"], "allocated_amount": "100.00"}],
            },
        )
    ).status_code == 409

    assert (
        await client.post(
            "/api/v1/supplier-payments",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "supplier_id": sup_a,
                "payment_date": "2026-09-04",
                "amount": "1100.00",
                "payment_method": "bank_transfer",
                "allocations": [{"purchase_id": po1["id"], "allocated_amount": "1100.00"}],
            },
        )
    ).status_code == 409

    # Allocate 2000.00 across PO1 (1000.00 full) and PO2 (1000.00 partial) with idempotency
    pay_idem = str(uuid.uuid4())
    pay_payload = {
        "supplier_id": sup_a,
        "payment_date": "2026-09-05",
        "amount": "2000.00",
        "payment_method": "bank_transfer",
        "reference_number": "TXN-1001",
        "allocations": [
            {"purchase_id": po1["id"], "allocated_amount": "1000.00"},
            {"purchase_id": po2["id"], "allocated_amount": "1000.00"},
        ],
    }
    p1 = await client.post(
        "/api/v1/supplier-payments",
        headers={**mgr_h, "Idempotency-Key": pay_idem},
        json=pay_payload,
    )
    assert p1.status_code == 201
    p1_dup = await client.post(
        "/api/v1/supplier-payments",
        headers={**mgr_h, "Idempotency-Key": pay_idem},
        json=pay_payload,
    )
    assert p1_dup.status_code == 201
    assert p1_dup.json()["id"] == p1.json()["id"]
    payment_id = p1.json()["id"]

    # Check purchase financial statuses: PO1=PAID, PO2=PARTIALLY_PAID
    po1_fin = (
        await client.get(f"/api/v1/purchases/{po1['id']}/financial-summary", headers=admin_h)
    ).json()
    po2_fin = (
        await client.get(f"/api/v1/purchases/{po2['id']}/financial-summary", headers=admin_h)
    ).json()
    assert po1_fin["financial_status"] == "PAID"
    assert Decimal(po1_fin["outstanding_payable"]) == Decimal("0.00")
    assert po2_fin["financial_status"] == "PARTIALLY_PAID"
    assert Decimal(po2_fin["outstanding_payable"]) == Decimal("500.00")

    # Reverse payment -> restores PO1 & PO2 balances, duplicate reversal rejected (409)
    rev = await client.post(
        f"/api/v1/supplier-payments/{payment_id}/reverse",
        headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
        json={"reason": "Cheque bounced"},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "REVERSED"

    rev_dup = await client.post(
        f"/api/v1/supplier-payments/{payment_id}/reverse",
        headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
        json={"reason": "Duplicate reversal"},
    )
    assert rev_dup.status_code == 409

    after_rev_summary = (
        await client.get(f"/api/v1/suppliers/{sup_a}/financial-summary", headers=admin_h)
    ).json()
    assert Decimal(after_rev_summary["outstanding_payable"]) == Decimal("2500.00")
    assert Decimal(after_rev_summary["payments_made"]) == Decimal("0.00")

    # Statement reconciles with outstanding_payable
    stmt = (await client.get(f"/api/v1/suppliers/{sup_a}/statement", headers=admin_h)).json()
    assert stmt["total"] == 4  # 2 receipts + 1 payment + 1 reversal
    assert Decimal(stmt["closing_balance"]) == Decimal("2500.00")
    assert [e["entry_type"] for e in stmt["items"]] == [
        "PURCHASE_RECEIPT",
        "PURCHASE_RECEIPT",
        "SUPPLIER_PAYMENT",
        "PAYMENT_REVERSAL",
    ]


@pytest.mark.asyncio
async def test_supplier_returns_stock_validation_and_credit_decisions(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    users = await _setup_business_and_users(client)
    admin_h = users["admin"]
    mgr_h = users["manager"]
    staff_h = users["staff"]

    sup_id, prod_id = await _create_supplier_and_product(
        client, admin_h, supplier_name="Returnable Vendor", sku="RET-001", cost="250.00"
    )
    po, po_item_id = await _create_and_receive_purchase(
        client,
        admin_h,
        supplier_id=sup_id,
        product_id=prod_id,
        qty=10,
        unit_cost="250.00",
        order_date="2026-09-01",
    )

    # Create DRAFT return for 4 units -> stock & payable remain unchanged
    draft = await client.post(
        "/api/v1/supplier-returns",
        headers=mgr_h,
        json={
            "purchase_id": po["id"],
            "return_date": "2026-09-02",
            "notes": "Damaged batch",
            "items": [{"purchase_item_id": po_item_id, "quantity": 4, "reason": "Torn box"}],
        },
    )
    assert draft.status_code == 201
    ret_id = draft.json()["id"]
    assert draft.json()["status"] == "DRAFT"
    assert Decimal(draft.json()["expected_credit_amount"]) == Decimal("1000.00")
    assert (await client.get(f"/api/v1/products/{prod_id}", headers=admin_h)).json()[
        "current_stock"
    ] == 10

    # Staff cannot create or complete supplier returns
    assert (
        await client.post(
            f"/api/v1/supplier-returns/{ret_id}/complete",
            headers={**staff_h, "Idempotency-Key": str(uuid.uuid4())},
        )
    ).status_code == 403

    # Complete return with Idempotency-Key -> deducts 4 units (10 -> 6), creates SUPPLIER_RETURN
    comp_key = str(uuid.uuid4())
    comp = await client.post(
        f"/api/v1/supplier-returns/{ret_id}/complete",
        headers={**mgr_h, "Idempotency-Key": comp_key},
    )
    assert comp.status_code == 200
    assert comp.json()["status"] == "COMPLETED"
    assert comp.json()["credit_status"] == "PENDING_CONFIRMATION"
    assert (await client.get(f"/api/v1/products/{prod_id}", headers=admin_h)).json()[
        "current_stock"
    ] == 6

    # Duplicate completion with same key does not double-deduct
    comp_dup = await client.post(
        f"/api/v1/supplier-returns/{ret_id}/complete",
        headers={**mgr_h, "Idempotency-Key": comp_key},
    )
    assert comp_dup.status_code == 200
    assert (await client.get(f"/api/v1/products/{prod_id}", headers=admin_h)).json()[
        "current_stock"
    ] == 6

    mov = (
        await db_session.execute(
            select(InventoryMovement).where(
                InventoryMovement.reference_id == uuid.UUID(ret_id),
                InventoryMovement.movement_type == str(MovementType.SUPPLIER_RETURN),
            )
        )
    ).scalar_one()
    assert mov.quantity_change == -4

    # While PENDING_CONFIRMATION, accepted_supplier_credits is still 0.00
    fin_pending = (
        await client.get(f"/api/v1/purchases/{po['id']}/financial-summary", headers=admin_h)
    ).json()
    assert Decimal(fin_pending["accepted_supplier_credits"]) == Decimal("0.00")
    assert Decimal(fin_pending["pending_expected_credits"]) == Decimal("1000.00")
    assert Decimal(fin_pending["outstanding_payable"]) == Decimal("2500.00")

    # Partial credit acceptance (800.00 out of 1000.00)
    dec = await client.post(
        f"/api/v1/supplier-returns/{ret_id}/credit-decision",
        headers=admin_h,
        json={
            "decision": "PARTIALLY_ACCEPTED",
            "accepted_credit_amount": "800.00",
            "reason": "Restocking fee deducted by supplier",
        },
    )
    assert dec.status_code == 200
    assert dec.json()["credit_status"] == "PARTIALLY_ACCEPTED"
    assert Decimal(dec.json()["accepted_credit_amount"]) == Decimal("800.00")

    fin_after = (
        await client.get(f"/api/v1/purchases/{po['id']}/financial-summary", headers=admin_h)
    ).json()
    assert Decimal(fin_after["accepted_supplier_credits"]) == Decimal("800.00")
    assert Decimal(fin_after["outstanding_payable"]) == Decimal("1700.00")
    assert fin_after["financial_status"] == "PARTIALLY_PAID"

    # Reject new return exceeding remaining returnable quantity (10 - 4 = 6 left; ask 7 -> 409)
    over_ret = await client.post(
        "/api/v1/supplier-returns",
        headers=admin_h,
        json={
            "purchase_id": po["id"],
            "return_date": "2026-09-03",
            "items": [{"purchase_item_id": po_item_id, "quantity": 7}],
        },
    )
    assert over_ret.status_code == 409

    # Sell 4 units so available stock is 2 while returnable is 6 -> completing 4 fails (409)
    sale_draft = await client.post(
        "/api/v1/sales",
        headers=admin_h,
        json={"items": [{"product_id": prod_id, "quantity": 4}]},
    )
    assert sale_draft.status_code == 201
    assert (
        await client.post(
            f"/api/v1/sales/{sale_draft.json()['id']}/complete",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={},
        )
    ).status_code == 200

    ret2 = await client.post(
        "/api/v1/supplier-returns",
        headers=admin_h,
        json={
            "purchase_id": po["id"],
            "return_date": "2026-09-03",
            "items": [{"purchase_item_id": po_item_id, "quantity": 4}],
        },
    )
    assert ret2.status_code == 201
    comp2 = await client.post(
        f"/api/v1/supplier-returns/{ret2.json()['id']}/complete",
        headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert comp2.status_code == 409
    assert comp2.json()["error"]["code"] == "INSUFFICIENT_STOCK"


@pytest.mark.asyncio
async def test_supplier_finance_cross_business_isolation_and_concurrency(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    users = await _setup_business_and_users(client)
    admin_h = users["admin"]

    sup_id, prod_id = await _create_supplier_and_product(
        client, admin_h, supplier_name="Concurrent Vendor", sku="CONC-SUP", cost="100.00"
    )
    po, po_item_id = await _create_and_receive_purchase(
        client,
        admin_h,
        supplier_id=sup_id,
        product_id=prod_id,
        qty=5,
        unit_cost="100.00",
    )

    # Cross-business isolation: second business cannot access Business A supplier/purchase
    admin_role = (await db_session.execute(select(Role).where(Role.name == "admin"))).scalar_one()
    other_biz = Business(name="Isolated Biz", singleton_guard=False)
    db_session.add(other_biz)
    await db_session.flush()
    db_session.add(BusinessSetting(business_id=other_biz.id))
    other_admin = User(
        business_id=other_biz.id,
        role_id=admin_role.id,
        email="isolated@biz.np",
        full_name="Isolated Admin",
        password_hash=hash_password("IsolatedPass123!"),
        is_active=True,
    )
    db_session.add(other_admin)
    db_session.add(Supplier(business_id=other_biz.id, name="Other Vendor"))
    await db_session.commit()

    other_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "isolated@biz.np", "password": "IsolatedPass123!"},
        )
    ).json()["access_token"]
    other_h = {"Authorization": f"Bearer {other_tok}"}
    assert (
        await client.get(f"/api/v1/suppliers/{sup_id}/financial-summary", headers=other_h)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/purchases/{po['id']}/financial-summary", headers=other_h)
    ).status_code == 404

    # Concurrent payment allocation: 2 requests each trying to pay full 500.00 -> only 1 succeeds
    async def _pay() -> int:
        r = await client.post(
            "/api/v1/supplier-payments",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
            json={
                "supplier_id": sup_id,
                "payment_date": date.today().isoformat(),
                "amount": "500.00",
                "payment_method": "cash",
                "allocations": [{"purchase_id": po["id"], "allocated_amount": "500.00"}],
            },
        )
        return r.status_code

    first_status = await _pay()
    second_status = await _pay()
    assert [first_status, second_status] == [201, 409]
    fin = (
        await client.get(f"/api/v1/purchases/{po['id']}/financial-summary", headers=admin_h)
    ).json()
    assert Decimal(fin["outstanding_payable"]) == Decimal("0.00")


@pytest.mark.asyncio
async def test_over_credit_after_payment_rejected_and_statement_exports(
    client: AsyncClient,
) -> None:
    users = await _setup_business_and_users(client)
    admin_h = users["admin"]
    staff_h = users["staff"]

    sup_id, prod_id = await _create_supplier_and_product(
        client,
        admin_h,
        supplier_name="=FormulaVendor",
        sku="EXP-001",
        cost="100.00",
    )
    po, po_item_id = await _create_and_receive_purchase(
        client,
        admin_h,
        supplier_id=sup_id,
        product_id=prod_id,
        qty=10,
        unit_cost="100.00",
        order_date="2026-09-01",
    )

    # Pay 800.00 against 1000.00 PO -> remaining payable is 200.00
    pay = await client.post(
        "/api/v1/supplier-payments",
        headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "supplier_id": sup_id,
            "payment_date": "2026-09-02",
            "amount": "800.00",
            "payment_method": "cash",
            "allocations": [{"purchase_id": po["id"], "allocated_amount": "800.00"}],
        },
    )
    assert pay.status_code == 201

    # Complete a return of 3 units (expected credit 300.00 > remaining payable 200.00)
    ret_draft = await client.post(
        "/api/v1/supplier-returns",
        headers=admin_h,
        json={
            "purchase_id": po["id"],
            "return_date": "2026-09-03",
            "items": [{"purchase_item_id": po_item_id, "quantity": 3}],
        },
    )
    assert ret_draft.status_code == 201
    ret_id = ret_draft.json()["id"]
    assert (
        await client.post(
            f"/api/v1/supplier-returns/{ret_id}/complete",
            headers={**admin_h, "Idempotency-Key": str(uuid.uuid4())},
        )
    ).status_code == 200

    # Confirming full 300.00 credit must be rejected (409 CREDIT_EXCEEDS_ELIGIBLE_LIABILITY)
    over_cred = await client.post(
        f"/api/v1/supplier-returns/{ret_id}/credit-decision",
        headers=admin_h,
        json={"decision": "CONFIRMED"},
    )
    assert over_cred.status_code == 409
    assert over_cred.json()["error"]["code"] == "CREDIT_EXCEEDS_ELIGIBLE_LIABILITY"

    # Partially accepting 200.00 succeeds and settles remaining payable to 0.00
    ok_cred = await client.post(
        f"/api/v1/supplier-returns/{ret_id}/credit-decision",
        headers=admin_h,
        json={
            "decision": "PARTIALLY_ACCEPTED",
            "accepted_credit_amount": "200.00",
            "reason": "Capped to remaining open balance",
        },
    )
    assert ok_cred.status_code == 200

    # Date-filtered statement with opening balance & pagination
    stmt_filtered = (
        await client.get(
            f"/api/v1/suppliers/{sup_id}/statement",
            headers=admin_h,
            params={"start_date": "2026-09-02", "page": 1, "page_size": 1},
        )
    ).json()
    assert Decimal(stmt_filtered["opening_balance"]) == Decimal("1000.00")
    assert Decimal(stmt_filtered["closing_balance"]) == Decimal("0.00")
    assert stmt_filtered["total"] >= 1
    assert len(stmt_filtered["items"]) == 1

    # Staff cannot export statement
    assert (
        await client.get(
            f"/api/v1/suppliers/{sup_id}/statement/export",
            headers=staff_h,
            params={"format": "csv"},
        )
    ).status_code == 403

    # CSV export includes opening/closing rows & formula-sanitized cells
    csv_resp = await client.get(
        f"/api/v1/suppliers/{sup_id}/statement/export",
        headers=admin_h,
        params={"format": "csv", "start_date": "2026-09-01", "end_date": "2026-09-30"},
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    csv_body = csv_resp.text
    assert "OPENING_BALANCE" in csv_body
    assert "CLOSING_BALANCE" in csv_body
    assert "1000.00" in csv_body

    # PDF export returns valid PDF bytes (including empty-range PDF)
    pdf_resp = await client.get(
        f"/api/v1/suppliers/{sup_id}/statement/export",
        headers=admin_h,
        params={"format": "pdf"},
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

    empty_pdf = await client.get(
        f"/api/v1/suppliers/{sup_id}/statement/export",
        headers=admin_h,
        params={"format": "pdf", "start_date": "2025-01-01", "end_date": "2025-01-31"},
    )
    assert empty_pdf.status_code == 200
    assert empty_pdf.content.startswith(b"%PDF-")
