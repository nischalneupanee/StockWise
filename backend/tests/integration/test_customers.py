import uuid
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.business import Business, BusinessSetting
from app.models.customer import Customer


async def _register_and_login_admin(client: AsyncClient) -> tuple[dict[str, str], str]:
    reg = await client.post(
        "/api/v1/auth/register-business",
        json={
            "business_name": "Everest Mart",
            "business_email": "mart@everest.np",
            "admin_full_name": "Admin User",
            "admin_email": "admin@everest.np",
            "password": "AdminPassword123!",
            "password_confirmation": "AdminPassword123!",
        },
    )
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@everest.np", "password": "AdminPassword123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, reg.json()["business_id"]


@pytest.mark.asyncio
async def test_customer_crud_duplicates_walkin_protection_and_isolation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, _ = await _register_and_login_admin(client)

    # Create customer with normalized email and phone
    c1 = await client.post(
        "/api/v1/customers",
        headers=headers,
        json={
            "name": "Ramesh Adhikari",
            "email": "RAMESH@Example.COM ",
            "phone": " +977 9801234567 ",
            "address": "Patan, Lalitpur",
        },
    )
    assert c1.status_code == 201
    c1_data = c1.json()
    assert c1_data["email"] == "ramesh@example.com"
    assert c1_data["phone"] == "+9779801234567"
    assert c1_data["status"] == "active"

    # Duplicate email or differently formatted phone rejected (409)
    dup_email = await client.post(
        "/api/v1/customers",
        headers=headers,
        json={"name": "Another", "email": "ramesh@example.com"},
    )
    assert dup_email.status_code == 409
    assert dup_email.json()["error"]["code"] == "CUSTOMER_EMAIL_EXISTS"

    dup_phone = await client.post(
        "/api/v1/customers",
        headers=headers,
        json={"name": "Another 2", "phone": "+977-980-123-4567"},
    )
    assert dup_phone.status_code == 409
    assert dup_phone.json()["error"]["code"] == "CUSTOMER_PHONE_EXISTS"

    # Search by phone & list pagination
    list_res = await client.get("/api/v1/customers?search=9801234567", headers=headers)
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1
    assert list_res.json()["items"][0]["id"] == c1_data["id"]

    # Walk-in Customer exists and cannot be archived or renamed
    walkin_list = await client.get("/api/v1/customers?search=Walk-in", headers=headers)
    walkin_id = walkin_list.json()["items"][0]["id"]

    arch_walkin = await client.delete(f"/api/v1/customers/{walkin_id}", headers=headers)
    assert arch_walkin.status_code == 409
    assert arch_walkin.json()["error"]["code"] == "WALK_IN_CUSTOMER_PROTECTED"

    rename_walkin = await client.patch(
        f"/api/v1/customers/{walkin_id}",
        headers=headers,
        json={"name": "Renamed"},
    )
    assert rename_walkin.status_code == 409

    # Update, archive, and restore regular customer
    upd = await client.patch(
        f"/api/v1/customers/{c1_data['id']}",
        headers=headers,
        json={"notes": "VIP wholesale buyer"},
    )
    assert upd.status_code == 200
    assert upd.json()["notes"] == "VIP wholesale buyer"

    arch = await client.delete(f"/api/v1/customers/{c1_data['id']}", headers=headers)
    assert arch.status_code == 200
    assert arch.json()["status"] == "archived"
    assert arch.json()["archived_at"] is not None

    rest = await client.patch(
        f"/api/v1/customers/{c1_data['id']}/status",
        headers=headers,
        json={"status": "active"},
    )
    assert rest.status_code == 200
    assert rest.json()["status"] == "active"

    # Cross-business isolation: create second business directly in DB
    other_biz = Business(
        name="Other Biz",
        email="other@biz.np",
        is_active=True,
        singleton_guard=False,
    )
    db_session.add(other_biz)
    await db_session.flush()
    db_session.add(BusinessSetting(business_id=other_biz.id))
    other_cust = Customer(
        business_id=other_biz.id,
        name="Foreign Customer",
        email="foreign@biz.np",
        status="active",
    )
    db_session.add(other_cust)
    await db_session.flush()

    cross_res = await client.get(f"/api/v1/customers/{other_cust.id}", headers=headers)
    assert cross_res.status_code == 404


@pytest.mark.asyncio
async def test_customer_sales_integration_history_stats_and_rbac(client: AsyncClient) -> None:
    headers, _ = await _register_and_login_admin(client)

    # Create Staff user
    staff_res = await client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "full_name": "Staff Counter",
            "email": "staff@everest.np",
            "password": "StaffPassword123!",
            "role": "staff",
        },
    )
    assert staff_res.status_code == 201
    staff_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "staff@everest.np", "password": "StaffPassword123!"},
    )
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}

    # Staff can create & list customers, but cannot edit/archive or view financial history
    cust_res = await client.post(
        "/api/v1/customers",
        headers=staff_headers,
        json={"name": "Sita Gurung", "phone": "9841000001"},
    )
    assert cust_res.status_code == 201
    cust_id = cust_res.json()["id"]

    assert (await client.get("/api/v1/customers", headers=staff_headers)).status_code == 200
    assert (
        await client.patch(
            f"/api/v1/customers/{cust_id}",
            headers=staff_headers,
            json={"name": "Hack"},
        )
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/customers/{cust_id}", headers=staff_headers)
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/customers/{cust_id}/history", headers=staff_headers)
    ).status_code == 403

    # Create product with stock
    prod = await client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "Green Tea 100g",
            "sku": "TEA-100",
            "purchase_price": "150.00",
            "selling_price": "250.00",
            "opening_stock": 20,
            "min_stock_threshold": 5,
            "unit": "pack",
        },
    )
    assert prod.status_code == 201
    prod_id = prod.json()["id"]

    # Create and complete sale for Sita (2 x 250 = 500 + 13% tax = 565)
    draft = await client.post(
        "/api/v1/sales",
        headers=headers,
        json={
            "customer_id": cust_id,
            "tax_rate": "13.00",
            "items": [{"product_id": prod_id, "quantity": 2}],
        },
    )
    assert draft.status_code == 201
    sale_id = draft.json()["id"]

    comp = await client.post(
        f"/api/v1/sales/{sale_id}/complete",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "initial_payment": {
                "amount": "565.00",
                "payment_method": "cash",
            }
        },
    )
    assert comp.status_code == 200
    assert comp.json()["customer_name"] == "Sita Gurung"

    # Partial return of 1 unit with refund
    sale_item_id = comp.json()["items"][0]["id"]
    ret = await client.post(
        f"/api/v1/sales/{sale_id}/returns",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={
            "reason": "Customer returned 1 pack",
            "issue_refund": True,
            "refund_method": "cash",
            "items": [
                {
                    "sale_item_id": sale_item_id,
                    "quantity_returned": 1,
                    "restock_eligible": True,
                }
            ],
        },
    )
    assert ret.status_code == 201

    # Customer history & stats reflect completed sale + accepted return accurately
    hist = await client.get(f"/api/v1/customers/{cust_id}/history", headers=headers)
    assert hist.status_code == 200
    stats = hist.json()["statistics"]
    assert stats["total_completed_sales"] == 1
    assert Decimal(stats["gross_sales_total"]) == Decimal("565.00")
    assert Decimal(stats["accepted_returns_total"]) == Decimal("282.50")
    assert Decimal(stats["net_sales_total"]) == Decimal("282.50")
    assert Decimal(stats["payments_collected_total"]) == Decimal("565.00")
    assert Decimal(stats["refunds_recorded_total"]) == Decimal("282.50")
    assert hist.json()["recent_sales"]["total"] == 1

    # Archiving customer preserves history, but blocks new sales & draft completion
    draft_2 = await client.post(
        "/api/v1/sales",
        headers=headers,
        json={"customer_id": cust_id, "items": [{"product_id": prod_id, "quantity": 1}]},
    )
    assert draft_2.status_code == 201

    assert (await client.delete(f"/api/v1/customers/{cust_id}", headers=headers)).status_code == 200

    # Archived customer cannot be assigned to new sale
    blocked_new = await client.post(
        "/api/v1/sales",
        headers=headers,
        json={"customer_id": cust_id, "items": [{"product_id": prod_id, "quantity": 1}]},
    )
    assert blocked_new.status_code == 400
    assert blocked_new.json()["error"]["code"] == "CUSTOMER_INACTIVE"

    # Existing draft for now-archived customer cannot be completed
    blocked_comp = await client.post(
        f"/api/v1/sales/{draft_2.json()['id']}/complete",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={},
    )
    assert blocked_comp.status_code == 400
    assert blocked_comp.json()["error"]["code"] == "CUSTOMER_INACTIVE"

    # Historical purchase history remains intact after archival
    hist_after = await client.get(f"/api/v1/customers/{cust_id}/history", headers=headers)
    assert hist_after.status_code == 200
    assert hist_after.json()["recent_sales"]["total"] == 1

    # Walk-in Customer (customer_id=None on sale) appears in Walk-in Customer history
    walkin_draft = await client.post(
        "/api/v1/sales",
        headers=headers,
        json={"customer_id": None, "items": [{"product_id": prod_id, "quantity": 1}]},
    )
    assert walkin_draft.status_code == 201
    walkin_comp = await client.post(
        f"/api/v1/sales/{walkin_draft.json()['id']}/complete",
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
        json={},
    )
    assert walkin_comp.status_code == 200

    walkin_list = await client.get("/api/v1/customers?search=Walk-in", headers=headers)
    walkin_id = walkin_list.json()["items"][0]["id"]
    walkin_hist = await client.get(f"/api/v1/customers/{walkin_id}/history", headers=headers)
    assert walkin_hist.status_code == 200
    assert walkin_hist.json()["statistics"]["total_completed_sales"] == 1
