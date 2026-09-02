import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_permission
from app.core.rbac import Permission, RoleName
from app.db.session import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.employee import (
    EmployeeCreateRequest,
    EmployeeResponse,
    EmployeeStatusUpdateRequest,
    EmployeeUpdateRequest,
)
from app.services import employee_service

router = APIRouter(prefix="/employees", tags=["Employees"])


@router.get("", response_model=PaginatedResponse[EmployeeResponse])
async def list_employees(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=120),
    role: RoleName | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    current_user: User = Depends(require_permission(Permission.EMPLOYEES_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse[EmployeeResponse]:
    """List employees in the current business (Admin only)."""
    return await employee_service.list_employees(
        db,
        current_user.business_id,
        page=page,
        page_size=page_size,
        search=search,
        role=role,
        is_active=is_active,
    )


@router.post("", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED)
async def create_employee(
    payload: EmployeeCreateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.EMPLOYEES_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> EmployeeResponse:
    """Create a new employee in the current business (Admin only)."""
    request_id = getattr(request.state, "request_id", None)
    ip_address = request.client.host if request.client else None
    return await employee_service.create_employee(
        db,
        current_user,
        payload,
        request_id=request_id,
        ip_address=ip_address,
    )


@router.get("/{employee_id}", response_model=EmployeeResponse)
async def get_employee(
    employee_id: uuid.UUID,
    current_user: User = Depends(require_permission(Permission.EMPLOYEES_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> EmployeeResponse:
    """Retrieve a single employee within the current business (Admin only)."""
    employee = await employee_service.get_employee(
        db, current_user.business_id, employee_id
    )
    return employee_service.to_employee_response(employee)


@router.patch("/{employee_id}", response_model=EmployeeResponse)
async def update_employee(
    employee_id: uuid.UUID,
    payload: EmployeeUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.EMPLOYEES_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> EmployeeResponse:
    """Update employee profile or role (Admin only)."""
    request_id = getattr(request.state, "request_id", None)
    ip_address = request.client.host if request.client else None
    return await employee_service.update_employee(
        db,
        current_user,
        employee_id,
        payload,
        request_id=request_id,
        ip_address=ip_address,
    )


@router.patch("/{employee_id}/status", response_model=EmployeeResponse)
async def update_employee_status(
    employee_id: uuid.UUID,
    payload: EmployeeStatusUpdateRequest,
    request: Request,
    current_user: User = Depends(require_permission(Permission.EMPLOYEES_MANAGE)),
    db: AsyncSession = Depends(get_db),
) -> EmployeeResponse:
    """Activate or deactivate an employee account (Admin only)."""
    request_id = getattr(request.state, "request_id", None)
    ip_address = request.client.host if request.client else None
    return await employee_service.update_employee_status(
        db,
        current_user,
        employee_id,
        payload,
        request_id=request_id,
        ip_address=ip_address,
    )
