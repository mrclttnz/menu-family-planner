"""Response schemas of the superadmin statistics (S79, GH#186).

The privacy boundary is these classes: every field is listed on purpose and `extra="forbid"` keeps anything
else out. They hold counts, dates and the household's name, never user, member or dish names, emails, notes or
any other text the families entered (`tests/test_admin_stats.py` checks it with sentinel values)."""
from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HouseholdStats(_Strict):
    id: int
    name: str
    created_at: datetime
    users_total: int
    owners: int
    member_users: int
    users_active: int
    users_inactive: int
    members: int
    dishes: int
    tags: int
    planned_meals: int = Field(description="Meal slots with at least one dish")
    first_meal_date: Optional[date] = None
    last_meal_date: Optional[date] = None
    planned_meals_last_4_weeks: int
    last_login_at: Optional[datetime] = None


class HouseholdsPage(_Strict):
    total: int
    page: int
    page_size: int
    items: List[HouseholdStats]


class OverviewStats(_Strict):
    households: int
    households_inactive: int = Field(description="Last access recorded and older than 30 days")
    households_no_access_data: int = Field(description="No access recorded yet (accounts older than the tracking)")
    inactive_after_days: int
    users_total: int
    owners: int
    member_users: int
    users_active: int
    users_inactive: int
    members: int
    dishes: int
    tags: int
    planned_meals: int
    first_meal_date: Optional[date] = None
    last_meal_date: Optional[date] = None
    planned_meals_last_4_weeks: int
    generated_at: datetime
