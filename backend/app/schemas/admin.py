from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AdminLoginRequest(BaseModel):
    email: EmailStr = Field(..., description="Superadmin email")
    password: str = Field(..., max_length=100)

    model_config = ConfigDict(extra="forbid")


class AdminResponse(BaseModel):
    id: int
    email: str
    last_login_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True, extra="forbid")


class AdminTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    admin: AdminResponse

    model_config = ConfigDict(extra="forbid")
