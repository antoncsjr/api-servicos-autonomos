"""profissional avalia o cliente: a nota (1 a 5) que o profissional deu ao cliente

Revision ID: c8f4a0b6d3e9
Revises: b7e3f9a5c2d8
Create Date: 2026-12-19 09:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c8f4a0b6d3e9'
down_revision: Union[str, Sequence[str], None] = 'b7e3f9a5c2d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('nota_cliente', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('cliente_avaliado_em', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.drop_column('cliente_avaliado_em')
        batch_op.drop_column('nota_cliente')
