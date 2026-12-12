"""users (S35, GH#5)

Per-person logins. Creates `users` (one Member each), gives every household one owner user built from its
credential (same email and password hash, so existing logins keep working) and empties the legacy
`households.email` / `password_hash` so they are not a second login path. Dropping those two columns is
left to a later revision.

Owner's Member: the household's only Member when it has exactly one; otherwise a new TEMPORARY Member named
"<household> (TEMPORANEO)" and flagged `members.is_temporary` (never a guess among several existing ones): an
owner relinks their user to the right Member from the user management page and then deletes the temporary one.

Downgrade restores the household credential from its oldest owner user and drops `users`; Members created
by the backfill stay.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12
"""
from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MAX_NAME = 100


TEMPORARY_LABEL = "TEMPORANEO"


def _temporary_member_name(taken: set[str], household_name: str) -> str:
    """"<household> (TEMPORANEO)", or "(TEMPORANEO 2)", ... when taken; the household part is cut to fit 100."""
    n = 1
    while True:
        label = f"({TEMPORARY_LABEL})" if n == 1 else f"({TEMPORARY_LABEL} {n})"
        base = ((household_name or "").strip() or "Owner")[: MAX_NAME - len(label) - 1]
        candidate = f"{base} {label}"
        if candidate.lower() not in taken:
            return candidate
        n += 1


def upgrade() -> None:
    bind = op.get_bind()
    _refuse_duplicate_emails(bind)
    if 'is_temporary' not in {c['name'] for c in sa.inspect(bind).get_columns('members')}:
        with op.batch_alter_table('members', schema=None) as batch_op:
            batch_op.add_column(sa.Column('is_temporary', sa.Boolean(), server_default=sa.false(), nullable=False))
    # Target of the composite foreign key of `users` (a user's member must be in the user's household).
    if 'uq_members_household_id_id' not in {u['name'] for u in sa.inspect(bind).get_unique_constraints('members')}:
        with op.batch_alter_table('members', schema=None) as batch_op:
            batch_op.create_unique_constraint('uq_members_household_id_id', ['household_id', 'id'])
    # A pre-Alembic (legacy) database is first completed with `create_all` from the current models by
    # app.core.db_bootstrap, then stamped 0001: `users` (and the nullable columns) may already exist.
    if not sa.inspect(bind).has_table('users'):
        op.create_table('users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('household_id', sa.Integer(), nullable=False),
        sa.Column('member_id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('role', sa.String(length=20), server_default='member', nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('must_change_password', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('token_version', sa.Integer(), server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('owner', 'member')", name='ck_users_role'),
        sa.ForeignKeyConstraint(['household_id'], ['households.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['household_id', 'member_id'], ['members.household_id', 'members.id'],
                                ondelete='CASCADE', name='fk_users_household_member'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('member_id')
        )
        with op.batch_alter_table('users', schema=None) as batch_op:
            batch_op.create_index(batch_op.f('ix_users_email'), ['email'], unique=True)
            batch_op.create_index(batch_op.f('ix_users_household_id'), ['household_id'], unique=False)
            batch_op.create_index(batch_op.f('ix_users_id'), ['id'], unique=False)

    with op.batch_alter_table('households', schema=None) as batch_op:
        batch_op.alter_column('email', existing_type=sa.String(length=255), nullable=True)
        batch_op.alter_column('password_hash', existing_type=sa.String(length=255), nullable=True)

    _backfill(bind)


def _refuse_duplicate_emails(bind) -> None:
    """Two household emails that differ only by case or spaces would collide on `users.email`: stop before
    changing anything, with a message that says what to fix (register has always lowercased, so this is rare)."""
    dupes = bind.execute(sa.text(
        "SELECT lower(trim(email)) FROM households WHERE email IS NOT NULL "
        "GROUP BY lower(trim(email)) HAVING COUNT(*) > 1")).scalars().all()
    if dupes:
        raise RuntimeError("Migration 0003 stopped, nothing was changed: these household emails are duplicates "
                           f"once lowercased and trimmed: {', '.join(dupes)}. Fix them, then run it again.")


def _backfill(bind) -> None:
    now = datetime.now(timezone.utc)
    meta = sa.MetaData()
    households = sa.Table('households', meta, sa.Column('id', sa.Integer, primary_key=True),
                          sa.Column('name', sa.String), sa.Column('email', sa.String),
                          sa.Column('password_hash', sa.String))
    members = sa.Table('members', meta, sa.Column('id', sa.Integer, primary_key=True),
                       sa.Column('household_id', sa.Integer), sa.Column('name', sa.String),
                       sa.Column('avatar_color', sa.String), sa.Column('is_child', sa.Boolean),
                       sa.Column('is_temporary', sa.Boolean),
                       sa.Column('created_at', sa.DateTime(timezone=True)),
                       sa.Column('updated_at', sa.DateTime(timezone=True)))
    users = sa.Table('users', meta, sa.Column('id', sa.Integer, primary_key=True),
                     sa.Column('household_id', sa.Integer), sa.Column('member_id', sa.Integer),
                     sa.Column('email', sa.String), sa.Column('password_hash', sa.String),
                     sa.Column('role', sa.String), sa.Column('is_active', sa.Boolean),
                     sa.Column('must_change_password', sa.Boolean), sa.Column('token_version', sa.Integer),
                     sa.Column('created_at', sa.DateTime(timezone=True)),
                     sa.Column('updated_at', sa.DateTime(timezone=True)))

    rows = bind.execute(
        sa.select(households.c.id, households.c.name, households.c.email, households.c.password_hash)
        .where(households.c.email.is_not(None)).order_by(households.c.id)
    ).all()
    for hid, hname, email, pwd_hash in rows:
        if pwd_hash is None:
            continue
        if bind.execute(sa.select(users.c.id).where(users.c.household_id == hid)).first():
            # Already has a user: nothing to copy, but the old credential must not stay a login path.
            bind.execute(households.update().where(households.c.id == hid).values(email=None, password_hash=None))
            continue
        existing = bind.execute(sa.select(members.c.id, members.c.name).where(members.c.household_id == hid)
                                .order_by(members.c.id)).all()
        if len(existing) == 1:
            member_id = existing[0][0]
        else:
            name = _temporary_member_name({m[1].lower() for m in existing}, hname or "")
            member_id = bind.execute(members.insert().values(
                household_id=hid, name=name, avatar_color="#3B82F6", is_child=False, is_temporary=True,
                created_at=now, updated_at=now)).inserted_primary_key[0]
        bind.execute(users.insert().values(
            household_id=hid, member_id=member_id, email=email.strip().lower(), password_hash=pwd_hash,
            role='owner', is_active=True, must_change_password=False, token_version=0,
            created_at=now, updated_at=now))
        bind.execute(households.update().where(households.c.id == hid).values(email=None, password_hash=None))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text(
        "UPDATE households SET "
        "email = (SELECT u.email FROM users u WHERE u.household_id = households.id AND u.role = 'owner' "
        "         ORDER BY u.id LIMIT 1), "
        "password_hash = (SELECT u.password_hash FROM users u WHERE u.household_id = households.id "
        "         AND u.role = 'owner' ORDER BY u.id LIMIT 1) "
        "WHERE email IS NULL"))
    orphans = bind.execute(sa.text("SELECT COUNT(*) FROM households WHERE email IS NULL")).scalar()
    if orphans:
        raise RuntimeError(f"Cannot downgrade: {orphans} household(s) have no owner user to restore the credential from.")
    with op.batch_alter_table('households', schema=None) as batch_op:
        batch_op.alter_column('email', existing_type=sa.String(length=255), nullable=False)
        batch_op.alter_column('password_hash', existing_type=sa.String(length=255), nullable=False)
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_users_id'))
        batch_op.drop_index(batch_op.f('ix_users_household_id'))
        batch_op.drop_index(batch_op.f('ix_users_email'))
    op.drop_table('users')
    with op.batch_alter_table('members', schema=None) as batch_op:
        batch_op.drop_constraint('uq_members_household_id_id', type_='unique')
        batch_op.drop_column('is_temporary')
