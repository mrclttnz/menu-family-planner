"""members.is_temporary, for databases that ran an earlier 0003 (S36, GH#5)

Revision 0003 was edited after it had been merged (the temporary Member of an owner and the `is_temporary`
column went into it, S36). A database that had already run the earlier 0003 is stamped 0003 but has no
`members.is_temporary`, so every query on `members` fails. This revision adds the column when it is missing
and does nothing otherwise (fresh databases get it from 0003).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-12
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if 'is_temporary' in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('members')}:
        return
    with op.batch_alter_table('members', schema=None) as batch_op:
        batch_op.add_column(sa.Column('is_temporary', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    # The column belongs to revision 0003 (its downgrade drops it): nothing to undo here.
    pass
