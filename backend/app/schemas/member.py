from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.validators import validate_hex_color


class MemberCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Member display name")
    avatar_color: Optional[str] = Field(default="#3B82F6", max_length=20, description="Badge/avatar color hex")
    is_child: bool = Field(default=False, description="True if child diner")

    model_config = ConfigDict(extra="forbid")

    @field_validator("avatar_color")
    @classmethod
    def validate_avatar_color(cls, v: Optional[str]) -> Optional[str]:
        return validate_hex_color(v, what="Avatar color") or "#3B82F6"


class MemberUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    avatar_color: Optional[str] = Field(None, max_length=20)
    is_child: Optional[bool] = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("avatar_color")
    @classmethod
    def validate_avatar_color(cls, v: Optional[str]) -> Optional[str]:
        return validate_hex_color(v, what="Avatar color")


class MemberResponse(BaseModel):
    id: int
    household_id: int
    name: str
    avatar_color: Optional[str]
    is_child: bool
    is_temporary: bool = False
    has_user: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
