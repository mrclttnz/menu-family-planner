"""invite_codes: single-use registration codes (S71, GH#152, SEC-F21)

Creates the `invite_codes` table (skipped when it exists: the legacy path runs `create_all` first, like 0003). No data migration: the application creates the first batch at startup.
Downgrade drops the table (the codes are disposable).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if 'invite_codes' in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        'invite_codes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('code', sa.String(length=32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('used_by_household_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['used_by_household_id'], ['households.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_invite_codes_code'), 'invite_codes', ['code'], unique=True)


def downgrade() -> None:
    op.drop_index(op.f('ix_invite_codes_code'), table_name='invite_codes')
    op.drop_table('invite_codes')
