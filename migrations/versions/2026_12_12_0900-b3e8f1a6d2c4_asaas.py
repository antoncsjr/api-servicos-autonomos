"""asaas: cliente no intermediador e link de pagamento

Revision ID: b3e8f1a6d2c4
Revises: a7d3e9f2c5b1
Create Date: 2026-12-12 09:00:00.000000

- usuarios.asaas_cliente_id: o número da pessoa como cliente no Asaas
  (o CPF fica lá, não aqui).
- pagamentos.url_pagamento: a página de pagamento do intermediador.

As duas colunas começam vazias: nada muda nos pagamentos que já existem.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b3e8f1a6d2c4'
down_revision: Union[str, Sequence[str], None] = 'a7d3e9f2c5b1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.add_column(sa.Column('asaas_cliente_id', sa.String(length=40), nullable=True))
    with op.batch_alter_table('pagamentos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('url_pagamento', sa.String(length=300), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('pagamentos', schema=None) as batch_op:
        batch_op.drop_column('url_pagamento')
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.drop_column('asaas_cliente_id')
