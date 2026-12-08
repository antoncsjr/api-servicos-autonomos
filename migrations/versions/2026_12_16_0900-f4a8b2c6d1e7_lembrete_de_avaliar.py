"""lembrete de avaliar: quando o cliente foi lembrado de avaliar o serviço

Revision ID: f4a8b2c6d1e7
Revises: e3c7a1b9d4f2
Create Date: 2026-12-16 09:00:00.000000

- pedidos.lembrete_avaliar_em: vazio = ainda não lembrado.

Começa vazia. Pedidos concluídos há mais de 7 dias nunca são lembrados (veja
app/lembretes.py), então ninguém recebe aviso de um serviço antigo ao atualizar.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f4a8b2c6d1e7'
down_revision: Union[str, Sequence[str], None] = 'e3c7a1b9d4f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lembrete_avaliar_em', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.drop_column('lembrete_avaliar_em')
