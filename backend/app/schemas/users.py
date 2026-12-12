"""Schemas of the user management API (S36, GH#5): owner only."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.schemas.validators import validate_password_bytes

Role = Literal["owner", "member"]


def _password(v: str) -> str:
    return validate_password_bytes(v)


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=100, description="Temporary password; the user must change it")
    role: Role = "member"
    # Exactly one of the two: link an existing member without a user, or create the member together with the user.
    member_id: Optional[int] = None
    new_member_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    new_member_is_child: bool = False

    model_config = ConfigDict(extra="forbid")

    _check_password = field_validator("password")(_password)

    @field_validator("new_member_name")
    @classmethod
    def strip_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        if not v:
            raise ValueError("Member name must not be blank.")
        return v

    @model_validator(mode="after")
    def exactly_one_member_choice(self):
        if (self.member_id is None) == (self.new_member_name is None):
            raise ValueError("Give either member_id or new_member_name.")
        return self


class UserUpdate(BaseModel):
    role: Optional[Role] = None
    is_active: Optional[bool] = None
    member_id: Optional[int] = None

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def something_to_change(self):
        if self.role is None and self.is_active is None and self.member_id is None:
            raise ValueError("Nothing to update.")
        return self


class ResetPasswordRequest(BaseModel):
    password: str = Field(..., min_length=8, max_length=100, description="New temporary password")

    model_config = ConfigDict(extra="forbid")

    _check_password = field_validator("password")(_password)


class MemberRef(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class UserListItem(BaseModel):
    id: int
    email: str
    role: str
    is_active: bool
    must_change_password: bool
    member_id: int
    member_name: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UserUpdateResponse(UserListItem):
    # Set when the user was moved off a temporary member: the caller may offer to delete it (never done here).
    freed_temporary_member: Optional[MemberRef] = None
