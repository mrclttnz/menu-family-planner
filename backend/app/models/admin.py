from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Integer, String, true

from app.core.database import Base


class AdminUser(Base):
    """Application superadmin (S78, GH#186): a login that belongs to no household.

    Deliberately a separate table from `users`: no household_id, no member, no role column, so no household
    route can ever resolve one (their dependencies look up `users`). Created and managed only from the CLI
    (`python -m app.core.superadmin`), never through the API."""
    __tablename__ = "admin_users"

    id = Column(Integer, primary_key=True)
    email = Column(String(255), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True, server_default=true())
    token_version = Column(Integer, nullable=False, default=0, server_default="0")
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc), nullable=False)
