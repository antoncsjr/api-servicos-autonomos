"""preferências de avisos: escolher quais avisos opcionais tocam no celular

Revision ID: e1b6c2d8f5a3
Revises: d9a5b1c7e4f0
Create Date: 2026-12-21 09:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e1b6c2d8f5a3'
down_revision: Union[str, Sequence[str], None] = 'd9a5b1c7e4f0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Todas começam ligadas: quem já usa o app continua recebendo como antes
COLUNAS = ('push_mensagens', 'push_lembretes', 'push_avaliacoes')


def upgrade() -> None:
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        for coluna in COLUNAS:
            batch_op.add_column(sa.Column(coluna, sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        for coluna in reversed(COLUNAS):
            batch_op.drop_column(coluna)
