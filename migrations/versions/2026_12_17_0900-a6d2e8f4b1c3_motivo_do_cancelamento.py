"""motivo do cancelamento: quem recusou/cancelou o pedido e por quê

Revision ID: a6d2e8f4b1c3
Revises: f4a8b2c6d1e7
Create Date: 2026-12-17 09:00:00.000000

- pedidos.cancelado_por: "cliente" ou "prestador" (vazio nos pedidos antigos)
- pedidos.motivo_cancelamento: o porquê, até 200 caracteres
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a6d2e8f4b1c3'
down_revision: Union[str, Sequence[str], None] = 'f4a8b2c6d1e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('cancelado_por', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('motivo_cancelamento', sa.String(length=200), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.drop_column('motivo_cancelamento')
        batch_op.drop_column('cancelado_por')
