"""Invite codes CLI (S71, GH#152): `python -m app.core.invites list|generate [--count N]`.

Run it on the server (in the container: `docker exec <container> python -m app.core.invites list`). It is the
only place the codes are shown: no endpoint and no screen exposes them. `list` first runs the same lazy
maintenance as the login, so the output is current even if nobody logged in for days.
"""
import argparse
import sys

from app.core.database import SessionLocal
from app.services import invites


def _print_codes(rows, now) -> None:
    if not rows:
        print("No invite codes.")
        return
    print(f"{'CODE':<20} {'STATE':<10} EXPIRES (UTC)")
    for row in rows:
        print(f"{invites.format_code(row.code):<20} {invites.state_of(row, now):<10} "
              f"{invites._aware(row.expires_at):%Y-%m-%d %H:%M}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.core.invites", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="show every code with its state and expiry")
    gen = sub.add_parser("generate", help="create an extra batch now")
    gen.add_argument("--count", type=int, default=invites.BATCH_SIZE, help="codes to create (1-100)")
    args = parser.parse_args(argv)

    if args.command == "generate" and not 1 <= args.count <= 100:
        parser.error("--count must be between 1 and 100")

    db = SessionLocal()
    try:
        now = invites._utcnow()
        if args.command == "list":
            invites.ensure_invite_codes(db, now)
            _print_codes(invites.list_codes(db, now), now)
        else:
            invites.purge_expired(db, now)
            rows = invites.generate_batch(db, args.count, now)
            db.commit()
            _print_codes(rows, now)
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
