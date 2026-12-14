"""Aggregate statistics for the superadmin (S79, GH#186).

Only COUNT / MIN / MAX / GROUP BY over tables and columns listed here. No query selects a name, email, title,
note or any other text of a household except `households.name`, which the superadmin is allowed to see. Each
metric is its own grouped query (never one wide join, so counts do not multiply) merged in Python by household id."""
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models.dish import Dish, Tag
from app.models.household import ROLE_MEMBER, ROLE_OWNER, Household, Member, User
from app.models.meal_plan import MealSlot, MealSlotDish
from app.schemas.admin_stats import HouseholdsPage, HouseholdStats, OverviewStats

INACTIVE_AFTER_DAYS = 30
RECENT_DAYS = 28  # "last 4 weeks": today and the 27 days before
MAX_PAGE_SIZE = 100


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)  # SQLite returns naive datetimes
    return value


def today() -> date:
    """One clock for the whole module: the UTC day, like the stored timestamps."""
    return datetime.now(timezone.utc).date()


def _count_by_household(db: Session, model, ids: Optional[List[int]] = None) -> Dict[int, int]:
    query = db.query(model.household_id, func.count())
    if ids is not None:
        query = query.filter(model.household_id.in_(ids))
    return dict(query.group_by(model.household_id).all())


def _user_counts(db: Session, ids: Optional[List[int]] = None) -> Dict[int, dict]:
    query = db.query(
        User.household_id,
        func.count(),
        func.sum(case((User.role == ROLE_OWNER, 1), else_=0)),
        func.sum(case((User.role == ROLE_MEMBER, 1), else_=0)),
        func.sum(case((User.is_active.is_(True), 1), else_=0)),
        func.max(User.last_login_at),
    )
    if ids is not None:
        query = query.filter(User.household_id.in_(ids))
    rows = query.group_by(User.household_id).all()
    return {hid: {"total": total, "owners": int(owners or 0), "member_users": int(members or 0),
                  "active": int(active or 0), "last_login_at": _as_utc(last)}
            for hid, total, owners, members, active, last in rows}


def _meal_stats(db: Session, since: date, ids: Optional[List[int]] = None) -> Dict[int, dict]:
    def scoped(query):
        return query if ids is None else query.filter(MealSlot.household_id.in_(ids))

    planned = (scoped(db.query(MealSlot.household_id, func.count(func.distinct(MealSlot.id)),
                               func.min(MealSlot.date), func.max(MealSlot.date))
                      .join(MealSlotDish, MealSlotDish.meal_slot_id == MealSlot.id))
               .group_by(MealSlot.household_id).all())
    recent = dict(scoped(db.query(MealSlot.household_id, func.count(func.distinct(MealSlot.id)))
                         .join(MealSlotDish, MealSlotDish.meal_slot_id == MealSlot.id)
                         .filter(MealSlot.date >= since, MealSlot.date <= today()))
                  .group_by(MealSlot.household_id).all())
    return {hid: {"planned": n, "first": first, "last": last, "recent": recent.get(hid, 0)}
            for hid, n, first, last in planned}


def households_page(db: Session, page: int, page_size: int) -> HouseholdsPage:
    page = max(page, 1)
    page_size = min(max(page_size, 1), MAX_PAGE_SIZE)
    total = db.query(func.count(Household.id)).scalar() or 0
    rows = (db.query(Household.id, Household.name, Household.created_at).order_by(Household.id)
            .offset((page - 1) * page_size).limit(page_size).all())
    ids = [hid for hid, _, _ in rows]  # the grouped queries only scan the households of this page (SEC-F40)
    users, members = _user_counts(db, ids), _count_by_household(db, Member, ids)
    dishes, tags = _count_by_household(db, Dish, ids), _count_by_household(db, Tag, ids)
    meals = _meal_stats(db, today() - timedelta(days=RECENT_DAYS - 1), ids)

    items = []
    for hid, name, created_at in rows:
        u = users.get(hid, {"total": 0, "owners": 0, "member_users": 0, "active": 0, "last_login_at": None})
        m = meals.get(hid, {"planned": 0, "first": None, "last": None, "recent": 0})
        items.append(HouseholdStats(
            id=hid, name=name, created_at=_as_utc(created_at),
            users_total=u["total"], owners=u["owners"], member_users=u["member_users"],
            users_active=u["active"], users_inactive=u["total"] - u["active"],
            members=members.get(hid, 0), dishes=dishes.get(hid, 0), tags=tags.get(hid, 0),
            planned_meals=m["planned"], first_meal_date=m["first"], last_meal_date=m["last"],
            planned_meals_last_4_weeks=m["recent"], last_login_at=u["last_login_at"],
        ))
    return HouseholdsPage(total=total, page=page, page_size=page_size, items=items)


OVERVIEW_CACHE_SECONDS = 30
_overview_cache: Optional[tuple] = None  # (monotonic time, OverviewStats); one value, the data is global
_overview_lock = threading.Lock()


def clear_cache() -> None:
    global _overview_cache
    with _overview_lock:
        _overview_cache = None


def overview(db: Session) -> OverviewStats:
    """The totals, cached for a few seconds: they scan the whole tables and the same person reloads the page
    (SEC-F40). `generated_at` tells how fresh they are."""
    global _overview_cache
    with _overview_lock:
        cached = _overview_cache
        if cached is not None and time.monotonic() - cached[0] < OVERVIEW_CACHE_SECONDS:
            return cached[1]
        result = _compute_overview(db)
        _overview_cache = (time.monotonic(), result)
        return result


def _compute_overview(db: Session) -> OverviewStats:
    now = datetime.now(timezone.utc)
    users = _user_counts(db)
    cutoff = now - timedelta(days=INACTIVE_AFTER_DAYS)
    household_ids = [hid for (hid,) in db.query(Household.id).all()]
    last_access = [users.get(hid, {}).get("last_login_at") for hid in household_ids]
    inactive = sum(1 for value in last_access if value is not None and value < cutoff)
    no_data = sum(1 for value in last_access if value is None)
    meals = _meal_stats(db, today() - timedelta(days=RECENT_DAYS - 1))
    firsts = [m["first"] for m in meals.values() if m["first"]]
    lasts = [m["last"] for m in meals.values() if m["last"]]
    return OverviewStats(
        households=len(household_ids), households_inactive=inactive, households_no_access_data=no_data, inactive_after_days=INACTIVE_AFTER_DAYS,
        users_total=sum(u["total"] for u in users.values()), owners=sum(u["owners"] for u in users.values()),
        member_users=sum(u["member_users"] for u in users.values()),
        users_active=sum(u["active"] for u in users.values()),
        users_inactive=sum(u["total"] - u["active"] for u in users.values()),
        members=sum(_count_by_household(db, Member).values()),
        dishes=sum(_count_by_household(db, Dish).values()), tags=sum(_count_by_household(db, Tag).values()),
        planned_meals=sum(m["planned"] for m in meals.values()),
        first_meal_date=min(firsts) if firsts else None, last_meal_date=max(lasts) if lasts else None,
        planned_meals_last_4_weeks=sum(m["recent"] for m in meals.values()), generated_at=now,
    )
