"""fotos do pedido: o cliente mostra o que precisa ser feito (até 3, privadas)

Revision ID: d9a5b1c7e4f0
Revises: c8f4a0b6d3e9
Create Date: 2026-12-20 09:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd9a5b1c7e4f0'
down_revision: Union[str, Sequence[str], None] = 'c8f4a0b6d3e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'fotos_pedido',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('pedido_id', sa.Integer(), nullable=False),
        sa.Column('arquivo', sa.String(length=100), nullable=False),
        sa.Column('enviada_em', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.ForeignKeyConstraint(['pedido_id'], ['pedidos.id'], name=op.f('fk_fotos_pedido_pedido_id_pedidos')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_fotos_pedido')),
    )
    with op.batch_alter_table('fotos_pedido', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_fotos_pedido_pedido_id'), ['pedido_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('fotos_pedido', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_fotos_pedido_pedido_id'))
    op.drop_table('fotos_pedido')
