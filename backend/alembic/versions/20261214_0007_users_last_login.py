"""users.last_login_at: when a user last logged in (S79, GH#186)

Nullable and not backfilled: existing users show "never" until their next login. Read only in aggregate by the
superadmin statistics (the latest value per household), never shown to other households.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-14
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0007'
down_revision: Union[str, Sequence[str], None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if 'last_login_at' in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('users')}:
        return  # legacy path: create_all already built the table from the models
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('last_login_at')
