from datetime import date, timedelta
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_household
from app.core.database import get_db
from app.models.household import Household, Member
from app.models.meal_plan import Attendance, DefaultAttendance, MealSlot
from app.models.taxonomy import MealType
from app.routers.calendar import ensure_default_slots_for_dates
from app.schemas.meal_plan import (
    AbsentMemberRef,
    ApplyDefaultsRequest,
    AttendanceToggle,
    DefaultAbsenceEntry,
    DefaultAttendanceResponse,
    DefaultAttendanceUpdate,
    MealSlotAttendanceResponse,
    MemberAttendanceSummary,
    OverwritePreview,
    OverwritePreviewRow,
)
from app.schemas.taxonomy import MealTypeResponse

router = APIRouter(prefix="/attendance", tags=["Meal Attendance"])


def build_slot_attendance_response(
    slot: MealSlot,
    all_members: List[Member],
    db: Session
) -> MealSlotAttendanceResponse:
    # Fetch recorded absences for this slot
    absent_records = db.query(Attendance).filter(
        Attendance.meal_slot_id == slot.id,
        Attendance.is_attending.is_(False)
    ).all()
    absent_ids = {r.member_id for r in absent_records}

    member_summaries = [
        MemberAttendanceSummary(
            member_id=m.id,
            member_name=m.name,
            avatar_color=m.avatar_color,
            is_attending=(m.id not in absent_ids)  # Default: True (Present) unless in absent_ids
        )
        for m in all_members
    ]

    attendee_count = sum(1 for m in member_summaries if m.is_attending)

    return MealSlotAttendanceResponse(
        meal_slot_id=slot.id,
        date=slot.date,
        meal_type_id=slot.meal_type.id,
        meal_type_name=slot.meal_type.name,
        attendee_count=attendee_count,
        total_household_members=len(all_members),
        members=member_summaries,
    )


@router.get("", response_model=List[MealSlotAttendanceResponse])
def get_attendance_matrix(
    start_date: date = Query(..., description="Start date YYYY-MM-DD"),
    end_date: date = Query(..., description="End date YYYY-MM-DD"),
    current_household: Household = Depends(get_current_household),
    db: Session = Depends(get_db)
):
    """
    Returns attendance matrix across all planned meals for date range.
    Operates on Exception-Based Model: everyone is marked Present unless
    an explicit absence is recorded.
    """
    if end_date < start_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_date must be >= start_date")
    if (end_date - start_date).days > 31:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Date range maximum is 31 days")

    ensure_default_slots_for_dates(current_household.id, start_date, end_date, db)

    slots = (
        db.query(MealSlot)
        .filter(
            MealSlot.household_id == current_household.id,
            MealSlot.date >= start_date,
            MealSlot.date <= end_date
        )
        .order_by(MealSlot.date.asc(), MealSlot.sort_order.asc())
        .all()
    )
    members = db.query(Member).filter(Member.household_id == current_household.id).order_by(Member.name.asc()).all()

    return [build_slot_attendance_response(s, members, db) for s in slots]


@router.put("/{meal_slot_id}/members/{member_id}", response_model=MealSlotAttendanceResponse)
def toggle_member_attendance(
    meal_slot_id: int,
    member_id: int,
    req: AttendanceToggle,
    current_household: Household = Depends(get_current_household),
    db: Session = Depends(get_db)
):
    """
    Toggles a member's presence for a meal slot.
    - Setting is_attending=False records an absence exception.
    - Setting is_attending=True clears the absence exception (restoring default Present).
    """
    # Verify slot belongs to household
    slot = db.query(MealSlot).filter(
        MealSlot.id == meal_slot_id,
        MealSlot.household_id == current_household.id
    ).first()
    if not slot:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meal slot not found.")

    # Verify member belongs to household
    member = db.query(Member).filter(
        Member.id == member_id,
        Member.household_id == current_household.id
    ).first()
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")

    existing_att = db.query(Attendance).filter_by(meal_slot_id=slot.id, member_id=member.id).first()

    if req.is_attending is False:
        # Record absence exception
        if existing_att:
            existing_att.is_attending = False
        else:
            new_att = Attendance(
                household_id=current_household.id,
                meal_slot_id=slot.id,
                member_id=member.id,
                is_attending=False
            )
            db.add(new_att)
    else:
        # Present: remove absence record
        if existing_att:
            db.delete(existing_att)

    db.commit()

    all_members = db.query(Member).filter(Member.household_id == current_household.id).order_by(Member.name.asc()).all()
    return build_slot_attendance_response(slot, all_members, db)


# --- Weekly default attendance (S33 / #11) -------------------------------------------------------------------
# Static paths: declared before nothing that could shadow them (the only dynamic route is
# /{meal_slot_id}/members/{member_id}, which has a different shape).

MAX_RANGE_DAYS = 31


def _active_meal_types(db: Session) -> List[MealType]:
    return (
        db.query(MealType)
        .filter(MealType.is_default_active.is_(True))
        .order_by(MealType.default_sort_order.asc())
        .all()
    )


def _validate_range(start_date: date, end_date: date) -> None:
    if end_date < start_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_date must be >= start_date")
    if (end_date - start_date).days > MAX_RANGE_DAYS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Date range maximum is 31 days")


def _defaults_response(household_id: int, db: Session) -> DefaultAttendanceResponse:
    rows = (
        db.query(DefaultAttendance)
        .filter(DefaultAttendance.household_id == household_id)
        .order_by(DefaultAttendance.weekday.asc(), DefaultAttendance.meal_type_id.asc(), DefaultAttendance.member_id.asc())
        .all()
    )
    return DefaultAttendanceResponse(
        meal_types=[MealTypeResponse.model_validate(m) for m in _active_meal_types(db)],
        absences=[DefaultAbsenceEntry(member_id=r.member_id, weekday=r.weekday, meal_type_id=r.meal_type_id) for r in rows],
    )


@router.get("/defaults", response_model=DefaultAttendanceResponse)
def get_default_attendance(
    current_household: Household = Depends(get_current_household),
    db: Session = Depends(get_db),
):
    """Weekly default grid: default absences per member, weekday (Monday = 0) and active default meal type."""
    return _defaults_response(current_household.id, db)


@router.put("/defaults", response_model=DefaultAttendanceResponse)
def replace_default_attendance(
    req: DefaultAttendanceUpdate,
    current_household: Household = Depends(get_current_household),
    db: Session = Depends(get_db),
):
    """Replaces the whole default grid. All-or-nothing: any invalid entry leaves the stored grid untouched."""
    active_ids = {m.id for m in _active_meal_types(db)}
    member_ids = {
        m.id for m in db.query(Member.id).filter(Member.household_id == current_household.id).all()
    }
    unique = {(e.member_id, e.weekday, e.meal_type_id) for e in req.absences}
    for member_id, _weekday, meal_type_id in unique:
        if meal_type_id not in active_ids:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Meal type is not a default meal type.")
        if member_id not in member_ids:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")

    db.query(DefaultAttendance).filter(DefaultAttendance.household_id == current_household.id).delete()
    for member_id, weekday, meal_type_id in sorted(unique):
        db.add(DefaultAttendance(
            household_id=current_household.id, member_id=member_id, weekday=weekday, meal_type_id=meal_type_id,
        ))
    db.commit()
    return _defaults_response(current_household.id, db)


@router.get("/defaults/preview", response_model=OverwritePreview)
def preview_default_overwrite(
    start_date: date = Query(..., description="Start date YYYY-MM-DD"),
    end_date: date = Query(..., description="End date YYYY-MM-DD"),
    current_household: Household = Depends(get_current_household),
    db: Session = Depends(get_db),
):
    """
    What `apply-defaults` would do on the range, for the active default meal types: for every
    (date, meal type) the absences recorded now and the absences the defaults would set.
    Only rows where applying changes the recorded absences are returned (meals whose absences already equal
    the defaults are left out). `has_existing_absences` tells whether the range has any recorded absence
    at all (AC6). Feeds the confirmation modal.
    """
    _validate_range(start_date, end_date)
    household_id = current_household.id
    meal_types = _active_meal_types(db)
    if not meal_types:
        return OverwritePreview(has_existing_absences=False, rows=[])
    type_ids = [m.id for m in meal_types]
    members = {m.id: m for m in db.query(Member).filter(Member.household_id == household_id).all()}

    current: dict[tuple[date, int], set[int]] = {}
    recorded = (
        db.query(MealSlot.date, MealSlot.meal_type_id, Attendance.member_id)
        .join(Attendance, Attendance.meal_slot_id == MealSlot.id)
        .filter(
            MealSlot.household_id == household_id,
            Attendance.household_id == household_id,
            MealSlot.date >= start_date,
            MealSlot.date <= end_date,
            MealSlot.meal_type_id.in_(type_ids),
            Attendance.is_attending.is_(False),
        )
        .all()
    )
    for slot_date, meal_type_id, member_id in recorded:
        if member_id in members:
            current.setdefault((slot_date, meal_type_id), set()).add(member_id)

    default_absent = {
        (r.member_id, r.weekday, r.meal_type_id)
        for r in db.query(DefaultAttendance).filter(DefaultAttendance.household_id == household_id).all()
    }

    def refs(ids: set[int]) -> List[AbsentMemberRef]:
        return [
            AbsentMemberRef(member_id=i, member_name=members[i].name)
            for i in sorted(ids, key=lambda i: (members[i].name, i))
        ]

    rows: List[OverwritePreviewRow] = []
    day = start_date
    while day <= end_date:
        for mt in meal_types:
            now = current.get((day, mt.id), set())
            after = {m for m in members if (m, day.weekday(), mt.id) in default_absent}
            if now != after:
                rows.append(OverwritePreviewRow(
                    date=day, meal_type_id=mt.id, meal_type_name=mt.name,
                    current_absent=refs(now), default_absent=refs(after),
                ))
        day += timedelta(days=1)
    return OverwritePreview(has_existing_absences=bool(current), rows=rows)


@router.post("/apply-defaults", response_model=List[MealSlotAttendanceResponse])
def apply_default_attendance(
    req: ApplyDefaultsRequest,
    current_household: Household = Depends(get_current_household),
    db: Session = Depends(get_db),
):
    """
    Copies the weekly defaults into the attendance of every (date, active default meal type) in the range,
    overwriting what was recorded. Missing slots are created for each such pair (even on days that already
    have other slots). One transaction: everything is applied or nothing. Other meal types are untouched.
    """
    _validate_range(req.start_date, req.end_date)
    household_id = current_household.id
    meal_types = _active_meal_types(db)
    members = db.query(Member).filter(Member.household_id == household_id).order_by(Member.name.asc()).all()
    if not meal_types:
        return []

    default_absent = {
        (r.member_id, r.weekday, r.meal_type_id)
        for r in db.query(DefaultAttendance).filter(DefaultAttendance.household_id == household_id).all()
    }
    type_ids = [m.id for m in meal_types]
    existing_slots = {
        (s.date, s.meal_type_id): s
        for s in db.query(MealSlot).filter(
            MealSlot.household_id == household_id,
            MealSlot.date >= req.start_date,
            MealSlot.date <= req.end_date,
            MealSlot.meal_type_id.in_(type_ids),
        ).all()
    }

    scope: List[MealSlot] = []
    try:
        day = req.start_date
        while day <= req.end_date:
            for mt in meal_types:
                slot = existing_slots.get((day, mt.id))
                if slot is None:
                    slot = MealSlot(household_id=household_id, date=day, meal_type_id=mt.id, sort_order=mt.default_sort_order)
                    db.add(slot)
                scope.append(slot)
            day += timedelta(days=1)
        db.flush()

        existing_att = {
            (a.meal_slot_id, a.member_id): a
            for a in db.query(Attendance).filter(
                Attendance.household_id == household_id,
                Attendance.meal_slot_id.in_([s.id for s in scope]),
            ).all()
        }
        for slot in scope:
            for member in members:
                row = existing_att.get((slot.id, member.id))
                if (member.id, slot.date.weekday(), slot.meal_type_id) in default_absent:
                    if row is None:
                        db.add(Attendance(household_id=household_id, meal_slot_id=slot.id, member_id=member.id, is_attending=False))
                    else:
                        row.is_attending = False
                elif row is not None:
                    db.delete(row)
        # Capture what the response needs before commit expires the instances (avoids one refresh per slot)
        scope.sort(key=lambda s: (s.date, s.sort_order))
        meal_type_by_id = {mt.id: mt for mt in meal_types}
        slot_rows = [(s.id, s.date, s.meal_type_id) for s in scope]
        db.commit()
    except IntegrityError:
        # Two concurrent applies on a range with missing slots can both insert the same one
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Attendance was changed concurrently. Retry.",
        )
    except Exception:
        db.rollback()
        raise

    # One query for all absences of the scope instead of one per slot
    absent_by_slot: dict[int, set[int]] = {}
    for slot_id, member_id in db.query(Attendance.meal_slot_id, Attendance.member_id).filter(
        Attendance.household_id == household_id,
        Attendance.meal_slot_id.in_([row[0] for row in slot_rows]),
        Attendance.is_attending.is_(False),
    ):
        absent_by_slot.setdefault(slot_id, set()).add(member_id)

    responses = []
    for slot_id, slot_date, meal_type_id in slot_rows:
        absent = absent_by_slot.get(slot_id, set())
        summaries = [
            MemberAttendanceSummary(
                member_id=m.id, member_name=m.name, avatar_color=m.avatar_color, is_attending=(m.id not in absent),
            )
            for m in members
        ]
        responses.append(MealSlotAttendanceResponse(
            meal_slot_id=slot_id,
            date=slot_date,
            meal_type_id=meal_type_id,
            meal_type_name=meal_type_by_id[meal_type_id].name,
            attendee_count=sum(1 for m in summaries if m.is_attending),
            total_household_members=len(members),
            members=summaries,
        ))
    return responses
