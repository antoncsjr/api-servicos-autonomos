"""limite de tentativas no banco: vale para todos os processos da API

Revision ID: f2c7d3e9a6b4
Revises: e1b6c2d8f5a3
Create Date: 2026-12-22 09:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f2c7d3e9a6b4'
down_revision: Union[str, Sequence[str], None] = 'e1b6c2d8f5a3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'tentativas_limite',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('chave', sa.String(length=200), nullable=False),
        sa.Column('momento', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_tentativas_limite')),
    )
    with op.batch_alter_table('tentativas_limite', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_tentativas_limite_chave'), ['chave'], unique=False)
        batch_op.create_index(batch_op.f('ix_tentativas_limite_momento'), ['momento'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('tentativas_limite', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_tentativas_limite_momento'))
        batch_op.drop_index(batch_op.f('ix_tentativas_limite_chave'))
    op.drop_table('tentativas_limite')
