"""S71 (GH#152): the invite code maintenance is safe under concurrency on PostgreSQL.

Two sessions (two requests, possibly two processes) find "a batch is due" at the same time. The advisory lock
in `ensure_invite_codes` makes the second wait, re-read and find the batch of the first, so exactly one batch of
20 exists. The in-process lock is replaced by a no-op so the test exercises the database lock alone.
Mutation check: without `pg_advisory_xact_lock` the test fails (two batches). See docs/TEST_PLAN.md.
"""
import contextlib
import threading
import time

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.db_bootstrap import upgrade_database
from app.models.invite import InviteCode
from app.services import invites

pytestmark = pytest.mark.postgres
WAIT_SECONDS = 15


def test_two_concurrent_maintenances_create_one_batch(postgres_engine_factory, monkeypatch):
    engine = postgres_engine_factory()
    upgrade_database(engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(invites, "_process_lock", contextlib.nullcontext())

    session_a, session_b = factory(), factory()
    pid_b = session_b.execute(text("SELECT pg_backend_pid()")).scalar()
    session_b.rollback()
    a_in_batch, results = threading.Event(), {}
    real_generate = invites.generate_batch

    def slow_generate(db, count=invites.BATCH_SIZE, now=None):
        rows = real_generate(db, count, now)
        if threading.current_thread().name == "A":
            a_in_batch.set()  # A holds the lock with its batch not yet committed
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:  # wait until B is seen blocked on the lock (never without it)
                with factory() as probe:
                    if probe.execute(text("SELECT wait_event_type = 'Lock' FROM pg_stat_activity WHERE pid = :p"),
                                     {"p": pid_b}).scalar():
                        break
                time.sleep(0.05)
        return rows

    monkeypatch.setattr(invites, "generate_batch", slow_generate)

    def run(name, session):
        try:
            results[name] = invites.ensure_invite_codes(session)
        except Exception as exc:  # noqa: BLE001 - reported below
            results[name] = exc

    thread_a = threading.Thread(target=run, args=("A", session_a), name="A")
    thread_b = threading.Thread(target=run, args=("B", session_b), name="B")
    thread_a.start()
    assert a_in_batch.wait(WAIT_SECONDS)
    thread_b.start()
    for t in (thread_a, thread_b):
        t.join(WAIT_SECONDS * 2)
    assert not thread_a.is_alive() and not thread_b.is_alive()
    session_a.close()
    session_b.close()

    assert results["A"] == (20, 0) and results["B"] == (0, 0), results
    with factory() as check:
        assert check.scalar(select(func.count()).select_from(InviteCode)) == 20
