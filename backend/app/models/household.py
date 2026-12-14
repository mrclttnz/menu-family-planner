from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


class Household(Base):
    __tablename__ = "households"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    # Legacy credential (S35, #5): login identity moved to `users`. Both columns are emptied by migration
    # 0003 and never written again; a later revision drops them.
    email = Column(String(255), unique=True, index=True, nullable=True)
    password_hash = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    users = relationship("User", back_populates="household", cascade="all, delete-orphan")
    members = relationship("Member", back_populates="household", cascade="all, delete-orphan")
    dishes = relationship("Dish", back_populates="household", cascade="all, delete-orphan")
    dish_statuses = relationship("DishStatus", back_populates="household", cascade="all, delete-orphan")
    meal_slots = relationship("MealSlot", back_populates="household", cascade="all, delete-orphan")
    attendances = relationship("Attendance", back_populates="household", cascade="all, delete-orphan")
    default_attendances = relationship("DefaultAttendance", back_populates="household", cascade="all, delete-orphan")


class Member(Base):
    __tablename__ = "members"

    id = Column(Integer, primary_key=True, index=True)
    household_id = Column(Integer, ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    avatar_color = Column(String(20), nullable=True, default="#3B82F6")
    is_child = Column(Boolean, nullable=False, default=False)
    # Created by migration 0003 for an owner whose household had zero or several members; the owner relinks
    # their user to the right member and deletes this one (S36).
    is_temporary = Column(Boolean, nullable=False, default=False, server_default=false())
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    # Relationships
    household = relationship("Household", back_populates="members")
    preferences = relationship("DishMemberPreference", back_populates="member", cascade="all, delete-orphan")
    attendances = relationship("Attendance", back_populates="member", cascade="all, delete-orphan")
    default_attendances = relationship("DefaultAttendance", back_populates="member", cascade="all, delete-orphan")
    user = relationship("User", back_populates="member", uselist=False, overlaps="household,users")

    @property
    def has_user(self) -> bool:
        return self.user is not None

    __table_args__ = (
        UniqueConstraint("household_id", "name", name="uq_household_member_name"),
        # Target of the composite foreign key of `users`: a user's member must be in the user's household.
        UniqueConstraint("household_id", "id", name="uq_members_household_id_id"),
    )


ROLE_OWNER = "owner"
ROLE_MEMBER = "member"


class User(Base):
    """A person who can log in (S35, #5). Always linked to exactly one Member of the same household;
    a Member may have no user (small children)."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    household_id = Column(Integer, ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    member_id = Column(Integer, nullable=False, unique=True)
    email = Column(String(255), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default=ROLE_MEMBER, server_default=ROLE_MEMBER)
    is_active = Column(Boolean, nullable=False, default=True, server_default=true())
    must_change_password = Column(Boolean, nullable=False, default=False, server_default=false())
    token_version = Column(Integer, nullable=False, default=0, server_default="0")
    # Set at registration and at every login (S79): the superadmin sees only the latest per household.
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    household = relationship("Household", back_populates="users", overlaps="member,user")
    # `household_id` is shared by the two composite/simple foreign keys: tell SQLAlchemy the overlap is intended.
    member = relationship("Member", back_populates="user", overlaps="household,users")

    __table_args__ = (
        CheckConstraint("role IN ('owner', 'member')", name="ck_users_role"),
        # The database itself refuses a user whose member belongs to another household.
        ForeignKeyConstraint(["household_id", "member_id"], ["members.household_id", "members.id"],
                             ondelete="CASCADE", name="fk_users_household_member"),
    )
