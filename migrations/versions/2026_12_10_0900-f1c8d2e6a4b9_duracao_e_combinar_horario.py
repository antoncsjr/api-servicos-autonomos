"""duracao do servico e combinar o horario do pedido

Revision ID: f1c8d2e6a4b9
Revises: e4b7c1d9f3a2
Create Date: 2026-12-10 09:00:00.000000

- servicos.duracao_minutos: quanto tempo o trabalho costuma levar (vazio = a combinar).
- pedidos.duracao_minutos: quanto tempo o pedido segura da agenda.
- pedidos.horario_proposto / duracao_proposta / horario_proposto_em /
  horario_aceito / horario_respondido_em: o profissional propõe outro horário
  e o cliente aceita ou recusa.

Os anúncios e pedidos que JÁ existem ficam com 60 minutos: era quanto um
pedido segurava da agenda antes desta mudança, então nada muda para eles.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f1c8d2e6a4b9'
down_revision: Union[str, Sequence[str], None] = 'e4b7c1d9f3a2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('servicos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('duracao_minutos', sa.Integer(), nullable=True))
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('duracao_minutos', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('horario_proposto', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('duracao_proposta', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('horario_proposto_em', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('horario_aceito', sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column('horario_respondido_em', sa.DateTime(), nullable=True))
    op.execute("UPDATE servicos SET duracao_minutos = 60")
    op.execute("UPDATE pedidos SET duracao_minutos = 60")


def downgrade() -> None:
    with op.batch_alter_table('pedidos', schema=None) as batch_op:
        batch_op.drop_column('horario_respondido_em')
        batch_op.drop_column('horario_aceito')
        batch_op.drop_column('horario_proposto_em')
        batch_op.drop_column('duracao_proposta')
        batch_op.drop_column('horario_proposto')
        batch_op.drop_column('duracao_minutos')
    with op.batch_alter_table('servicos', schema=None) as batch_op:
        batch_op.drop_column('duracao_minutos')
