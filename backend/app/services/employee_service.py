import math
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError, StockWiseError
from app.core.rbac import RoleName
from app.core.security import hash_password
from app.models.auth import RefreshToken
from app.models.user import Role, User
from app.schemas.common import PaginatedResponse
from app.schemas.employee import (
    EmployeeCreateRequest,
    EmployeeResponse,
    EmployeeStatusUpdateRequest,
    EmployeeUpdateRequest,
)
from app.services.audit_service import record_audit_event


def to_employee_response(user: User) -> EmployeeResponse:
    return EmployeeResponse(
        id=user.id,
        business_id=user.business_id,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        role=user.role.name,
        is_active=user.is_active,
        is_initial_admin=user.is_initial_admin,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


async def _get_role_by_name(db: AsyncSession, role_name: RoleName) -> Role:
    result = await db.execute(select(Role).where(Role.name == str(role_name)))
    role = result.scalar_one_or_none()
    if role is None:
        raise StockWiseError(
            message=f"Role '{role_name}' is not configured.",
            code="INVALID_ROLE",
            status_code=400,
        )
    return role


async def _count_other_active_admins(
    db: AsyncSession, business_id: uuid.UUID, exclude_user_id: uuid.UUID
) -> int:
    stmt = (
        select(func.count(User.id))
        .join(Role, User.role_id == Role.id)
        .where(
            User.business_id == business_id,
            User.id != exclude_user_id,
            User.is_active.is_(True),
            Role.name == str(RoleName.ADMIN),
        )
    )
    result = await db.execute(stmt)
    return int(result.scalar_one())


async def list_employees(
    db: AsyncSession,
    business_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
    role: RoleName | None = None,
    is_active: bool | None = None,
) -> PaginatedResponse[EmployeeResponse]:
    """List employees in the business with search, filters, and pagination."""
    filters = [User.business_id == business_id]
    if search:
        pattern = f"%{search.strip()}%"
        filters.append(or_(User.full_name.ilike(pattern), User.email.ilike(pattern)))
    if is_active is not None:
        filters.append(User.is_active.is_(is_active))
    if role is not None:
        filters.append(Role.name == str(role))

    count_stmt = (
        select(func.count(User.id))
        .join(Role, User.role_id == Role.id)
        .where(*filters)
    )
    total = int((await db.execute(count_stmt)).scalar_one())

    stmt = (
        select(User)
        .join(Role, User.role_id == Role.id)
        .options(selectinload(User.role))
        .where(*filters)
        .order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.execute(stmt)).scalars().all()
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    return PaginatedResponse[EmployeeResponse](
        items=[to_employee_response(u) for u in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


async def get_employee(
    db: AsyncSession, business_id: uuid.UUID, employee_id: uuid.UUID
) -> User:
    stmt = (
        select(User)
        .options(selectinload(User.role))
        .where(User.id == employee_id, User.business_id == business_id)
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        raise NotFoundError(message="Employee not found.", code="EMPLOYEE_NOT_FOUND")
    return user


async def create_employee(
    db: AsyncSession,
    actor: User,
    payload: EmployeeCreateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> EmployeeResponse:
    """Create a new employee within the actor's business."""
    normalized_email = payload.email.strip().lower()
    existing = await db.execute(select(User.id).where(User.email == normalized_email))
    if existing.scalar_one_or_none() is not None:
        raise ConflictError(
            message="An account with this email already exists.",
            code="EMAIL_ALREADY_EXISTS",
        )

    role = await _get_role_by_name(db, payload.role)
    employee = User(
        business_id=actor.business_id,
        role_id=role.id,
        full_name=payload.full_name.strip(),
        email=normalized_email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        is_active=True,
        is_initial_admin=False,
    )
    db.add(employee)
    await db.flush()
    employee.role = role

    await record_audit_event(
        db,
        event_type="EMPLOYEE_CREATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="user",
        entity_id=employee.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"email": normalized_email, "role": role.name},
    )
    await db.commit()
    await db.refresh(employee)
    return to_employee_response(employee)


async def update_employee(
    db: AsyncSession,
    actor: User,
    employee_id: uuid.UUID,
    payload: EmployeeUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> EmployeeResponse:
    """Update an employee's profile or role with self/last-admin safeguards."""
    employee = await get_employee(db, actor.business_id, employee_id)
    old_role = employee.role.name

    if payload.role is not None and str(payload.role) != old_role:
        if employee.id == actor.id:
            raise ConflictError(
                message="You cannot change your own role.",
                code="CANNOT_CHANGE_OWN_ROLE",
            )
        if employee.is_initial_admin:
            raise ConflictError(
                message="The initial administrator's role cannot be changed.",
                code="INITIAL_ADMIN_PROTECTED",
            )
        if old_role == str(RoleName.ADMIN) and str(payload.role) != str(RoleName.ADMIN):
            other_admins = await _count_other_active_admins(
                db, actor.business_id, employee.id
            )
            if other_admins == 0:
                raise ConflictError(
                    message="Cannot demote the last active administrator.",
                    code="LAST_ADMIN_PROTECTED",
                )
        new_role = await _get_role_by_name(db, payload.role)
        employee.role_id = new_role.id
        employee.role = new_role

    if payload.full_name is not None:
        employee.full_name = payload.full_name.strip()
    if payload.phone is not None:
        employee.phone = payload.phone

    event_type = (
        "EMPLOYEE_ROLE_CHANGED"
        if payload.role is not None and str(payload.role) != old_role
        else "EMPLOYEE_UPDATED"
    )
    await record_audit_event(
        db,
        event_type=event_type,
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="user",
        entity_id=employee.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"old_role": old_role, "new_role": employee.role.name},
    )
    await db.commit()
    await db.refresh(employee)
    return to_employee_response(employee)


async def update_employee_status(
    db: AsyncSession,
    actor: User,
    employee_id: uuid.UUID,
    payload: EmployeeStatusUpdateRequest,
    *,
    request_id: str | None = None,
    ip_address: str | None = None,
) -> EmployeeResponse:
    """Activate or deactivate an employee, revoking refresh sessions on deactivation."""
    employee = await get_employee(db, actor.business_id, employee_id)

    if not payload.is_active:
        if employee.id == actor.id:
            raise ConflictError(
                message="You cannot deactivate your own account.",
                code="CANNOT_DEACTIVATE_SELF",
            )
        if employee.is_initial_admin:
            raise ConflictError(
                message="The initial administrator account cannot be deactivated.",
                code="INITIAL_ADMIN_PROTECTED",
            )
        if employee.role.name == str(RoleName.ADMIN):
            other_admins = await _count_other_active_admins(
                db, actor.business_id, employee.id
            )
            if other_admins == 0:
                raise ConflictError(
                    message="Cannot deactivate the last active administrator.",
                    code="LAST_ADMIN_PROTECTED",
                )

    employee.is_active = payload.is_active
    if not payload.is_active:
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == employee.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )

    await record_audit_event(
        db,
        event_type="EMPLOYEE_ACTIVATED" if payload.is_active else "EMPLOYEE_DEACTIVATED",
        business_id=actor.business_id,
        actor_id=actor.id,
        entity_type="user",
        entity_id=employee.id,
        request_id=request_id,
        ip_address=ip_address,
        metadata={"is_active": payload.is_active},
    )
    await db.commit()
    await db.refresh(employee)
    return to_employee_response(employee)
