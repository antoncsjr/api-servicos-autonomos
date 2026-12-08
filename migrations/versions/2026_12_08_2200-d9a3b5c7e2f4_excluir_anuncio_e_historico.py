"""excluir anuncio e historico de pedidos

Revision ID: d9a3b5c7e2f4
Revises: c7f2a9d4e1b6
Create Date: 2026-12-08 22:00:00.000000

- servicos.excluido_em: anúncio excluído que já teve pedidos (some de tudo,
  mas os pedidos antigos continuam apontando para ele).
- pedidos.arquivado_cliente_em / arquivado_prestador_em: "tirar da lista".
  Cada lado tem o seu Histórico.

Todas as colunas começam vazias: nada muda para o que já existe.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd9a3b5c7e2f4'
down_revision: Union[str, Sequence[str], None] = 'c7f2a9d4e1b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('servicos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('excluido_em', sa.DateTime(), nullable=True))
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('arquivado_cliente_em', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('arquivado_prestador_em', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.drop_column('arquivado_prestador_em')
        batch_op.drop_column('arquivado_cliente_em')
    with op.batch_alter_table('servicos', schema=None) as batch_op:
        batch_op.drop_column('excluido_em')
