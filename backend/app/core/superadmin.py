"""Superadmin CLI (S78, GH#186): `python -m app.core.superadmin create|reset-password|deactivate|activate|list`.

Run it on the server (in the container: `docker exec -it <container> python -m app.core.superadmin create
--email you@example.com`). It is the only way to create or change a superadmin: no endpoint does it. The
password is read without echo (asked twice) or, for scripts, from standard input with `--password-stdin`; it is
never a command-line argument, so it does not show in the process list or the shell history.
"""
import argparse
import getpass
import sys
from datetime import datetime, timezone

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError

from app.core.admin_auth import MIN_ADMIN_PASSWORD_LENGTH, normalize_admin_email
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.admin import AdminUser
from app.schemas.validators import validate_password_bytes

_EMAIL = TypeAdapter(EmailStr)


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass("Password: ")
        if getpass.getpass("Repeat password: ") != password:
            raise ValueError("The two passwords differ.")
    if len(password) < MIN_ADMIN_PASSWORD_LENGTH:
        raise ValueError(f"The password must have at least {MIN_ADMIN_PASSWORD_LENGTH} characters.")
    try:
        return validate_password_bytes(password)
    except ValueError as exc:
        raise ValueError(str(exc)) from None


def _find(db, email: str):
    return db.query(AdminUser).filter(AdminUser.email == normalize_admin_email(email)).first()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.core.superadmin", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("create", "create a superadmin"), ("reset-password", "set a new password; ends its sessions")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--email", required=True)
        p.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    for name, text in (("deactivate", "refuse the login and end its sessions"), ("activate", "allow the login again")):
        sub.add_parser(name, help=text).add_argument("--email", required=True)
    sub.add_parser("list", help="show every superadmin (email, state, last login)")
    args = parser.parse_args(argv)

    db = SessionLocal()
    try:
        if args.command == "list":
            rows = db.query(AdminUser).order_by(AdminUser.id).all()
            if not rows:
                print("No superadmins.")
            for row in rows:
                last = f"{row.last_login_at:%Y-%m-%d %H:%M}" if row.last_login_at else "never"
                print(f"{row.email:<40} {'active' if row.is_active else 'inactive':<9} last login: {last}")
            return 0

        try:
            email = normalize_admin_email(str(_EMAIL.validate_python(args.email)))
        except ValidationError:
            print("Error: not a valid email address.", file=sys.stderr)
            return 2
        admin = _find(db, email)

        if args.command == "create":
            if admin is not None:
                print("Error: a superadmin with this email already exists.", file=sys.stderr)
                return 1
            try:
                password = _read_password(args.password_stdin)
            except ValueError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 2
            db.add(AdminUser(email=email, password_hash=hash_password(password)))
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                print("Error: a superadmin with this email already exists.", file=sys.stderr)
                return 1
            print(f"Superadmin {email} created.")
            return 0

        if admin is None:
            print("Error: no superadmin with this email.", file=sys.stderr)
            return 1
        if args.command == "reset-password":
            try:
                password = _read_password(args.password_stdin)
            except ValueError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 2
            admin.password_hash = hash_password(password)
            admin.token_version = AdminUser.token_version + 1  # atomic in SQL, like the household password change
        elif args.command == "deactivate":
            admin.is_active = False
            admin.token_version = AdminUser.token_version + 1
        else:  # activate
            admin.is_active = True
        admin.updated_at = datetime.now(timezone.utc)
        db.commit()
        print(f"Superadmin {email}: {args.command} done.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
