import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


def _validate_password_strength(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValueError("Password must not exceed 128 characters.")
    if password.strip() != password:
        raise ValueError("Password must not start or end with whitespace.")
    return password


class UserProfileResponse(BaseModel):
    """Safe authenticated user profile."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    business_id: uuid.UUID
    full_name: str
    email: EmailStr
    phone: str | None = None
    role: str
    is_active: bool
    is_initial_admin: bool
    created_at: datetime


class BusinessRegisterRequest(BaseModel):
    """Initial single-business registration request."""

    business_name: str = Field(..., min_length=2, max_length=150)
    business_email: EmailStr | None = None
    business_phone: str | None = Field(default=None, max_length=30)
    business_address: str | None = Field(default=None, max_length=500)
    admin_full_name: str = Field(..., min_length=2, max_length=120)
    admin_email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    password_confirmation: str = Field(..., min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return _validate_password_strength(value)

    @model_validator(mode="after")
    def check_passwords_match(self) -> "BusinessRegisterRequest":
        if self.password != self.password_confirmation:
            raise ValueError("Password and password confirmation do not match.")
        return self


class BusinessRegisterResponse(BaseModel):
    """Response returned after successful initial business registration."""

    business_id: uuid.UUID
    business_name: str
    walk_in_customer_id: uuid.UUID
    admin: UserProfileResponse


class LoginRequest(BaseModel):
    """User login credentials."""

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    """Access token response (refresh token is transported via HttpOnly cookie)."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserProfileResponse


class RefreshRequest(BaseModel):
    """Optional JSON body fallback for refresh/logout when not using cookies."""

    refresh_token: str | None = None


class UpdateProfileRequest(BaseModel):
    """Permitted self-service profile updates."""

    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=30)


class ChangePasswordRequest(BaseModel):
    """Self-service password change request."""

    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)
    new_password_confirmation: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def check_new_password(cls, value: str) -> str:
        return _validate_password_strength(value)

    @model_validator(mode="after")
    def check_passwords_match(self) -> "ChangePasswordRequest":
        if self.new_password != self.new_password_confirmation:
            raise ValueError("New password and confirmation do not match.")
        return self


class ForgotPasswordRequest(BaseModel):
    """Initiate password reset workflow."""

    email: EmailStr


class ForgotPasswordResponse(BaseModel):
    """Response for password reset request (never reveals account existence)."""

    message: str
    dev_reset_token: str | None = None


class ResetPasswordRequest(BaseModel):
    """Complete password reset using a single-use reset token."""

    token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)
    new_password_confirmation: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def check_new_password(cls, value: str) -> str:
        return _validate_password_strength(value)

    @model_validator(mode="after")
    def check_passwords_match(self) -> "ResetPasswordRequest":
        if self.new_password != self.new_password_confirmation:
            raise ValueError("New password and confirmation do not match.")
        return self
