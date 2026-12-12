from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.validators import validate_password_bytes


class HouseholdRegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, description="Household family name")
    email: EmailStr = Field(..., description="Login email of the first owner")
    password: str = Field(..., min_length=8, max_length=100, description="Account password")
    member_name: Optional[str] = Field(
        default=None, min_length=1, max_length=100,
        description="Name of the owner's family member profile (defaults to the household name)")
    invite_code: Optional[str] = Field(
        default=None, max_length=64,
        description="Single-use invite code (S72); not needed only for the very first household of an empty database")

    model_config = ConfigDict(extra="forbid")

    @field_validator("password")
    @classmethod
    def validate_password_length_in_bytes(cls, v: str) -> str:
        # SEC-F11: bcrypt raises on more than 72 bytes (40 accented characters are 80 bytes): 422, not 500.
        return validate_password_bytes(v)

    @field_validator("member_name")
    @classmethod
    def strip_member_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        if not v:
            raise ValueError("Member name must not be blank.")
        return v


class HouseholdLoginRequest(BaseModel):
    email: EmailStr = Field(..., description="User email")
    password: str = Field(..., description="Account password")

    model_config = ConfigDict(extra="forbid")


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., max_length=100)
    new_password: str = Field(..., min_length=8, max_length=100)

    model_config = ConfigDict(extra="forbid")

    @field_validator("new_password")
    @classmethod
    def validate_new_password_bytes(cls, v: str) -> str:
        return validate_password_bytes(v)


class HouseholdResponse(BaseModel):
    id: int
    name: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserResponse(BaseModel):
    id: int
    email: str
    role: str
    member_id: int
    is_active: bool
    must_change_password: bool

    model_config = ConfigDict(from_attributes=True)


class MeResponse(HouseholdResponse):
    user: UserResponse


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    household: HouseholdResponse
    user: UserResponse
