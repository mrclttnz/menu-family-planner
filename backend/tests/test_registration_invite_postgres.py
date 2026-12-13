"""S72 (GH#152): two registrations racing on the same invite code, on PostgreSQL: exactly one wins.

A consumes the code and keeps its transaction open; B (the same code) must be seen waiting on the row, then, once A
commits, is refused. Mutation check: a read-then-write consume (read `used_at IS NULL`, then update by id) lets both
registrations through and fails this test. See docs/TEST_PLAN.md.
"""
import threading
import time
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.db_bootstrap import upgrade_database
from app.models.household import Household, User
from app.models.invite import InviteCode
from app.routers.auth import register_household
from app.schemas.auth import HouseholdRegisterRequest
from app.services import invites

pytestmark = [pytest.mark.postgres, pytest.mark.own_invite_codes]
WAIT_SECONDS = 15


def test_two_registrations_with_one_code_only_one_succeeds(postgres_engine_factory):
    engine = postgres_engine_factory()
    upgrade_database(engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    now = datetime.now(timezone.utc)
    with factory() as setup:
        setup.add(Household(name="Esistente"))  # not an empty database: the code is required
        code = invites.new_code()
        setup.add(InviteCode(code=code, created_at=now, expires_at=now + invites.VALIDITY))
        setup.commit()

    session_a, session_b = factory(), factory()
    pid_b = session_b.execute(text("SELECT pg_backend_pid()")).scalar()  # the connection stays with B's session
    outcome = {}

    def request(email):
        return HouseholdRegisterRequest(name="Famiglia", email=email, password="Password123!", invite_code=code)

    # A: the registration is in progress, the code is consumed and not yet committed.
    assert invites.consume_code(session_a, code) is not None

    def b_registers():
        try:
            register_household(request("b@example.com"), session_b)
            outcome["b"] = 201
        except HTTPException as exc:
            outcome["b"] = exc.status_code

    thread = threading.Thread(target=b_registers)
    thread.start()
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        with factory() as probe:
            if probe.execute(text("SELECT wait_event_type = 'Lock' FROM pg_stat_activity WHERE pid = :p"),
                             {"p": pid_b}).scalar():
                break
        assert thread.is_alive(), f"B did not wait for the code, it ended with {outcome.get('b')!r}"
        assert time.monotonic() < deadline, "B never reached the lock wait"
        time.sleep(0.05)

    session_a.add(Household(name="Famiglia A"))
    session_a.commit()  # A's registration completes
    thread.join(WAIT_SECONDS)
    assert not thread.is_alive()
    session_a.close()
    session_b.close()

    assert outcome["b"] == 403
    with factory() as check:
        assert check.scalar(select(func.count()).select_from(Household)) == 2  # Esistente + A, nothing from B
        assert check.scalar(select(func.count()).select_from(User).where(User.email == "b@example.com")) == 0


def test_two_first_registrations_on_an_empty_database_do_not_both_skip_the_code(postgres_engine_factory):
    """SEC-F32 (#170): A is registering the first household (lock held, not yet committed); B, also without a code,
    must wait for it and then be refused. Mutation check: without `pg_advisory_xact_lock` B does not wait."""
    engine = postgres_engine_factory()
    upgrade_database(engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session_a, session_b = factory(), factory()
    pid_b = session_b.execute(text("SELECT pg_backend_pid()")).scalar()
    outcome = {}

    from app.routers import auth as auth_router
    assert auth_router._is_first_household(session_a) is True  # A takes the lock, empty database
    session_a.add(Household(name="Prima"))
    session_a.flush()

    def b_registers():
        try:
            register_household(HouseholdRegisterRequest(name="Seconda", email="b@example.com", password="Password123!"),
                               session_b)
            outcome["b"] = 201
        except HTTPException as exc:
            outcome["b"] = exc.status_code

    thread = threading.Thread(target=b_registers)
    thread.start()
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        with factory() as probe:
            if probe.execute(text("SELECT wait_event_type = 'Lock' FROM pg_stat_activity WHERE pid = :p"),
                             {"p": pid_b}).scalar():
                break
        assert thread.is_alive(), f"B did not wait for the first registration, it ended with {outcome.get('b')!r}"
        assert time.monotonic() < deadline, "B never reached the lock wait"
        time.sleep(0.05)

    session_a.commit()  # the first household exists now
    thread.join(WAIT_SECONDS)
    assert not thread.is_alive()
    session_a.close()
    session_b.close()

    assert outcome["b"] == 403
    with factory() as check:
        assert check.scalar(select(func.count()).select_from(Household)) == 1
