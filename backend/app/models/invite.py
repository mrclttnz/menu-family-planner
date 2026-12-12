from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from app.core.database import Base


class InviteCode(Base):
    """Single-use code that allows one registration (S71, GH#152, SEC-F21).

    Stored in plaintext on purpose: the operator reads the codes on the server (`python -m app.core.invites
    list`) to hand them out, and no endpoint or screen exposes them. A code is deleted once `expires_at` has
    passed, used or not. Codes are never logged."""
    __tablename__ = "invite_codes"

    id = Column(Integer, primary_key=True)
    code = Column(String(32), nullable=False, unique=True, index=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    # The household created with the code; SET NULL so deleting that household does not need the code row.
    used_by_household_id = Column(Integer, ForeignKey("households.id", ondelete="SET NULL"), nullable=True)
