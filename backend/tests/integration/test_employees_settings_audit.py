import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models.audit import AuditLog
from app.models.business import Business
from app.models.user import Role, User

REGISTER_PAYLOAD = {
    "business_name": "Everest Mart",
    "admin_full_name": "Ram Thapa",
    "admin_email": "ram@everest.example.com",
    "password": "AdminPassword123!",
    "password_confirmation": "AdminPassword123!",
}


async def _register_and_login_admin(client: AsyncClient) -> tuple[str, dict]:
    reg = await client.post("/api/v1/auth/register-business", json=REGISTER_PAYLOAD)
    assert reg.status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "ram@everest.example.com", "password": "AdminPassword123!"},
    )
    assert login.status_code == 200
    return login.json()["access_token"], reg.json()


@pytest.mark.asyncio
async def test_employee_crud_safeguards_and_rbac(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    admin_token, reg_data = await _register_and_login_admin(client)
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    admin_id = reg_data["admin"]["id"]

    # Create Manager and Staff employees
    mgr_res = await client.post(
        "/api/v1/employees",
        headers=admin_headers,
        json={
            "full_name": "Maya Gurung",
            "email": "maya@everest.example.com",
            "password": "ManagerPassword123!",
            "role": "manager",
            "phone": "+977-9811111111",
        },
    )
    assert mgr_res.status_code == 201
    mgr_id = mgr_res.json()["id"]

    staff_res = await client.post(
        "/api/v1/employees",
        headers=admin_headers,
        json={
            "full_name": "Hari Rai",
            "email": "hari@everest.example.com",
            "password": "StaffPassword123!",
            "role": "staff",
        },
    )
    assert staff_res.status_code == 201
    staff_id = staff_res.json()["id"]

    # Duplicate email rejected
    dup_res = await client.post(
        "/api/v1/employees",
        headers=admin_headers,
        json={
            "full_name": "Duplicate",
            "email": "MAYA@EVEREST.EXAMPLE.COM",
            "password": "Password123!",
            "role": "staff",
        },
    )
    assert dup_res.status_code == 409

    # Invalid role rejected
    bad_role = await client.post(
        "/api/v1/employees",
        headers=admin_headers,
        json={
            "full_name": "Bad Role",
            "email": "badrole@everest.example.com",
            "password": "Password123!",
            "role": "owner",
        },
    )
    assert bad_role.status_code == 422

    # List & filter employees
    list_res = await client.get(
        "/api/v1/employees?role=manager&search=Maya",
        headers=admin_headers,
    )
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1
    assert list_res.json()["items"][0]["id"] == mgr_id

    # Get detail
    detail_res = await client.get(f"/api/v1/employees/{staff_id}", headers=admin_headers)
    assert detail_res.status_code == 200
    assert detail_res.json()["email"] == "hari@everest.example.com"

    # Self-deactivation & initial admin protection
    self_deact = await client.patch(
        f"/api/v1/employees/{admin_id}/status",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert self_deact.status_code == 409

    self_demote = await client.patch(
        f"/api/v1/employees/{admin_id}",
        headers=admin_headers,
        json={"role": "manager"},
    )
    assert self_demote.status_code == 409

    # Manager & Staff cannot access employee endpoints
    mgr_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "maya@everest.example.com", "password": "ManagerPassword123!"},
    )
    mgr_headers = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}
    assert (await client.get("/api/v1/employees", headers=mgr_headers)).status_code == 403

    staff_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "hari@everest.example.com", "password": "StaffPassword123!"},
    )
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
    staff_refresh = client.cookies["stockwise_refresh_token"]
    assert (await client.get("/api/v1/employees", headers=staff_headers)).status_code == 403

    # Deactivate staff -> revokes refresh tokens and blocks login
    deact_staff = await client.patch(
        f"/api/v1/employees/{staff_id}/status",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert deact_staff.status_code == 200
    assert deact_staff.json()["is_active"] is False

    client.cookies.clear()
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": staff_refresh})
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "hari@everest.example.com", "password": "StaffPassword123!"},
        )
    ).status_code == 401

    # Reactivate staff
    react_staff = await client.patch(
        f"/api/v1/employees/{staff_id}/status",
        headers=admin_headers,
        json={"is_active": True},
    )
    assert react_staff.status_code == 200
    assert react_staff.json()["is_active"] is True

    # Cross-business resource isolation: query non-existent / other-business UUID returns 404
    other_id = uuid.uuid4()
    assert (
        await client.get(f"/api/v1/employees/{other_id}", headers=admin_headers)
    ).status_code == 404


@pytest.mark.asyncio
async def test_business_settings_rbac_and_validation(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    admin_token, _ = await _register_and_login_admin(client)
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Initial defaults: NPR and Asia/Kathmandu
    get_res = await client.get("/api/v1/settings", headers=admin_headers)
    assert get_res.status_code == 200
    assert get_res.json()["currency_code"] == "NPR"
    assert get_res.json()["timezone"] == "Asia/Kathmandu"

    # Admin updates settings
    patch_res = await client.patch(
        "/api/v1/settings",
        headers=admin_headers,
        json={
            "currency_code": "usd",
            "currency_symbol": "$",
            "timezone": "UTC",
            "default_tax_rate": "13.00",
            "default_low_stock_threshold": 15,
            "invoice_prefix": "evr",
        },
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["currency_code"] == "USD"
    assert updated["invoice_prefix"] == "EVR"
    assert updated["default_tax_rate"] == "13.00"
    assert updated["next_invoice_seq"] == 1

    # Invalid tax rate, threshold, and timezone rejected
    assert (
        await client.patch(
            "/api/v1/settings",
            headers=admin_headers,
            json={"default_tax_rate": "120.00"},
        )
    ).status_code == 422
    assert (
        await client.patch(
            "/api/v1/settings",
            headers=admin_headers,
            json={"default_low_stock_threshold": -5},
        )
    ).status_code == 422
    assert (
        await client.patch(
            "/api/v1/settings",
            headers=admin_headers,
            json={"timezone": "Mars/Olympus"},
        )
    ).status_code == 422

    # Manager can read settings but cannot update them
    await client.post(
        "/api/v1/employees",
        headers=admin_headers,
        json={
            "full_name": "Ops Manager",
            "email": "ops@everest.example.com",
            "password": "ManagerPassword123!",
            "role": "manager",
        },
    )
    mgr_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "ops@everest.example.com", "password": "ManagerPassword123!"},
    )
    mgr_headers = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}
    assert (await client.get("/api/v1/settings", headers=mgr_headers)).status_code == 200
    assert (
        await client.patch(
            "/api/v1/settings",
            headers=mgr_headers,
            json={"business_name": "Hacked Name"},
        )
    ).status_code == 403

    # Verify audit log recorded settings update
    logs = (
        (
            await db_session.execute(
                select(AuditLog).where(AuditLog.event_type == "SETTINGS_UPDATED")
            )
        )
        .scalars()
        .all()
    )
    assert len(logs) == 1
    assert "currency_code" in logs[0].metadata_json["updated_fields"]


@pytest.mark.asyncio
async def test_last_active_admin_protection(client: AsyncClient, db_session: AsyncSession) -> None:
    _, reg_data = await _register_and_login_admin(client)
    business_id = uuid.UUID(reg_data["business_id"])

    # Create a second non-initial admin directly in DB, then login as second admin
    admin_role = (await db_session.execute(select(Role).where(Role.name == "admin"))).scalar_one()
    second_admin = User(
        business_id=business_id,
        role_id=admin_role.id,
        full_name="Second Admin",
        email="admin2@everest.example.com",
        password_hash=hash_password("SecondAdmin123!"),
        is_active=True,
        is_initial_admin=False,
    )
    db_session.add(second_admin)
    await db_session.flush()

    # Initial admin cannot be deactivated even when another admin exists
    initial_id = reg_data["admin"]["id"]
    login2 = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin2@everest.example.com", "password": "SecondAdmin123!"},
    )
    headers2 = {"Authorization": f"Bearer {login2.json()['access_token']}"}
    assert (
        await client.patch(
            f"/api/v1/employees/{initial_id}/status",
            headers=headers2,
            json={"is_active": False},
        )
    ).status_code == 409

    # Business object remains active
    biz = (
        await db_session.execute(select(Business).where(Business.id == business_id))
    ).scalar_one()
    assert biz.is_active is True
