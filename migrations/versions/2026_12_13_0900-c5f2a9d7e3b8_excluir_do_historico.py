"""excluir do histórico

Revision ID: c5f2a9d7e3b8
Revises: b3e8f1a6d2c4
Create Date: 2026-12-13 09:00:00.000000

- pedidos.excluido_cliente_em / excluido_prestador_em: quando cada lado
  excluiu o pedido do PRÓPRIO Histórico (antes dos 14 dias). Some do app
  só para quem excluiu; o registro continua guardado no servidor.

As duas colunas começam vazias: nada muda nos pedidos que já existem.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c5f2a9d7e3b8'
down_revision: Union[str, Sequence[str], None] = 'b3e8f1a6d2c4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('excluido_cliente_em', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('excluido_prestador_em', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.drop_column('excluido_prestador_em')
        batch_op.drop_column('excluido_cliente_em')
