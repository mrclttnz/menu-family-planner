"""SEC-F30 (#163): the household row lock of the user management really serializes concurrent owners.

`_lock_household` (app/routers/users.py) takes `SELECT ... FOR UPDATE` on the household and re-reads the
caller after the lock. On SQLite that lock is a no-op (single writer), so these tests only make sense on
PostgreSQL 16: they run with the `postgres` marker and two real sessions on two distinct connections.
Mutation check: removing `.with_for_update()` makes every test here fail (see docs/TEST_PLAN.md).
"""
import threading
import time

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.core.db_bootstrap import upgrade_database
from app.models.household import ROLE_MEMBER, ROLE_OWNER, Household, Member, User
from app.routers.users import _lock_household, update_user
from app.schemas.users import UserUpdate

pytestmark = pytest.mark.postgres

WAIT_SECONDS = 15  # upper bound for every wait: a broken lock must fail the test, never hang CI


@pytest.fixture
def pg_sessions(postgres_engine_factory):
    """A migrated database with one household and two active owners, plus a session factory."""
    engine = postgres_engine_factory()
    upgrade_database(engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    with factory() as setup:
        household = Household(name="Famiglia Test")
        setup.add(household)
        setup.flush()
        ids = []
        for n in (1, 2):
            member = Member(household_id=household.id, name=f"Owner {n}")
            setup.add(member)
            setup.flush()
            user = User(household_id=household.id, member_id=member.id, email=f"owner{n}@example.com",
                        password_hash="x", role=ROLE_OWNER)
            setup.add(user)
            setup.flush()
            ids.append(user.id)
        setup.commit()
    return factory, ids


def _session(factory):
    session = factory()
    session.execute(text(f"SET lock_timeout = '{WAIT_SECONDS * 1000}ms'"))  # server-side safety net
    return session


def _is_waiting_on_lock(factory, pid: int) -> bool:
    with factory() as probe:
        return probe.execute(
            text("SELECT wait_event_type = 'Lock' FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid}
        ).scalar() is True


def _owners(factory, ids):
    with factory() as check:
        return check.query(User).filter(User.id.in_(ids), User.role == ROLE_OWNER, User.is_active.is_(True)).count()


@pytest.mark.parametrize("change, first_effect", [
    (UserUpdate(role="member"), lambda u: setattr(u, "role", ROLE_MEMBER)),
    (UserUpdate(is_active=False), lambda u: setattr(u, "is_active", False)),
], ids=["demote", "deactivate"])
def test_second_owner_waits_for_the_lock_then_is_refused(pg_sessions, change, first_effect):
    """A holds the household lock and takes B out; B (already inside the request) must wait, re-read after
    the lock and be refused, so A stays the active owner."""
    factory, (id_a, id_b) = pg_sessions
    session_a, session_b = _session(factory), _session(factory)
    try:
        owner_a = session_a.get(User, id_a)
        _lock_household(session_a, owner_a)  # transaction of A stays open, holding the row lock

        owner_b = session_b.get(User, id_b)
        pid_b = session_b.execute(text("SELECT pg_backend_pid()")).scalar()
        outcome = {}

        def b_tries_to_take_a_out():
            try:
                update_user(id_a, change, owner_b, session_b)
                outcome["result"] = "done"
            except HTTPException as exc:
                outcome["result"] = exc.status_code
            except Exception as exc:  # noqa: BLE001 - reported by the main thread
                outcome["result"] = exc

        thread = threading.Thread(target=b_tries_to_take_a_out)
        thread.start()

        deadline = time.monotonic() + WAIT_SECONDS
        while not _is_waiting_on_lock(factory, pid_b):
            assert thread.is_alive(), f"B did not wait for the lock, it ended with {outcome.get('result')!r}"
            assert time.monotonic() < deadline, "B never reached the lock wait"
            time.sleep(0.05)

        # A takes B out while B is blocked, then releases the lock.
        first_effect(session_a.get(User, id_b))
        session_a.commit()
        thread.join(WAIT_SECONDS)
        assert not thread.is_alive(), "B stayed blocked after A committed"
        assert outcome["result"] == 403  # B was demoted/deactivated while waiting: it can do nothing more
        assert _owners(factory, [id_a, id_b]) == 1
        with factory() as check:
            assert check.get(User, id_a).role == ROLE_OWNER and check.get(User, id_a).is_active
    finally:
        session_a.close()
        session_b.close()


@pytest.mark.parametrize("attempt", range(5))
def test_two_owners_demoting_each_other_keep_one_active_owner(pg_sessions, attempt):
    """Both owners demote each other at the same instant: exactly one change wins, one owner remains."""
    factory, (id_a, id_b) = pg_sessions
    barrier = threading.Barrier(2, timeout=WAIT_SECONDS)
    results = {}

    def demote(caller_id, target_id):
        session = _session(factory)
        try:
            caller = session.get(User, caller_id)
            barrier.wait()
            try:
                update_user(target_id, UserUpdate(role="member"), caller, session)
                results[caller_id] = 200
            except HTTPException as exc:
                results[caller_id] = exc.status_code
        except Exception as exc:  # noqa: BLE001 - reported by the main thread
            results[caller_id] = exc
        finally:
            session.close()

    threads = [threading.Thread(target=demote, args=(id_a, id_b)), threading.Thread(target=demote, args=(id_b, id_a))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(WAIT_SECONDS * 2)
    assert not any(t.is_alive() for t in threads), "a request stayed blocked"

    assert sorted(results.values(), key=str) == [200, 403], results  # the loser was refused after re-reading
    assert _owners(factory, [id_a, id_b]) == 1
