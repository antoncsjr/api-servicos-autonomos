"""lembretes de horário: quando cada lembrete do pedido foi mandado

Revision ID: e3c7a1b9d4f2
Revises: d8b4e6f1a2c9
Create Date: 2026-12-15 09:00:00.000000

- pedidos.lembrete_vespera_em: lembrete da véspera (24 horas antes)
- pedidos.lembrete_uma_hora_em: lembrete de 1 hora antes

Começam vazias. Pedidos já aceitos para os próximos dias também recebem os
lembretes (é justamente para eles que o lembrete serve).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e3c7a1b9d4f2'
down_revision: Union[str, Sequence[str], None] = 'd8b4e6f1a2c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lembrete_vespera_em', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('lembrete_uma_hora_em', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.drop_column('lembrete_uma_hora_em')
        batch_op.drop_column('lembrete_vespera_em')
