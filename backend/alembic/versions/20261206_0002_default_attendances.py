"""default_attendances (S33, GH#11)

Weekly default absences per member, weekday (Monday = 0) and meal type. Additive: no data is touched.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A pre-Alembic (legacy) database is first completed with `create_all` from the current models by
    # app.core.db_bootstrap, then stamped 0001: the table may already exist when this revision runs.
    if sa.inspect(op.get_bind()).has_table('default_attendances'):
        return
    op.create_table('default_attendances',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('household_id', sa.Integer(), nullable=False),
    sa.Column('member_id', sa.Integer(), nullable=False),
    sa.Column('weekday', sa.Integer(), nullable=False),
    sa.Column('meal_type_id', sa.Integer(), nullable=False),
    sa.CheckConstraint('weekday BETWEEN 0 AND 6', name='ck_default_attendances_weekday'),
    sa.ForeignKeyConstraint(['household_id'], ['households.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['meal_type_id'], ['meal_types.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['member_id'], ['members.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('household_id', 'member_id', 'weekday', 'meal_type_id', name='uq_default_attendances')
    )
    with op.batch_alter_table('default_attendances', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_default_attendances_household_id'), ['household_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_default_attendances_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_default_attendances_member_id'), ['member_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('default_attendances', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_default_attendances_member_id'))
        batch_op.drop_index(batch_op.f('ix_default_attendances_id'))
        batch_op.drop_index(batch_op.f('ix_default_attendances_household_id'))

    op.drop_table('default_attendances')
