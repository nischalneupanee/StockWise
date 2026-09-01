import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.rbac import RoleName
from app.schemas.auth import _validate_password_strength


class EmployeeCreateRequest(BaseModel):
    """Admin request to create a new employee."""

    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    role: RoleName
    phone: str | None = Field(default=None, max_length=30)

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return _validate_password_strength(value)


class EmployeeUpdateRequest(BaseModel):
    """Admin request to update an employee's profile or role."""

    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    role: RoleName | None = None


class EmployeeStatusUpdateRequest(BaseModel):
    """Admin request to activate or deactivate an employee."""

    is_active: bool


class EmployeeResponse(BaseModel):
    """Safe employee representation."""

    id: uuid.UUID
    business_id: uuid.UUID
    full_name: str
    email: EmailStr
    phone: str | None = None
    role: str
    is_active: bool
    is_initial_admin: bool
    last_login_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
