"""pedido de exclusão de conta pela página da web (link mandado ao e-mail)

Revision ID: a3d8e4f0b7c5
Revises: f2c7d3e9a6b4
Create Date: 2026-12-23 09:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a3d8e4f0b7c5'
down_revision: Union[str, Sequence[str], None] = 'f2c7d3e9a6b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'pedidos_exclusao_conta',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('expira_em', sa.DateTime(), nullable=False),
        sa.Column('usado_em', sa.DateTime(), nullable=True),
        sa.Column('criado_em', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'],
                                name=op.f('fk_pedidos_exclusao_conta_usuario_id_usuarios')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_pedidos_exclusao_conta')),
        sa.UniqueConstraint('token_hash', name=op.f('uq_pedidos_exclusao_conta_token_hash')),
    )
    with op.batch_alter_table('pedidos_exclusao_conta', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_pedidos_exclusao_conta_usuario_id'), ['usuario_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('pedidos_exclusao_conta', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_pedidos_exclusao_conta_usuario_id'))
    op.drop_table('pedidos_exclusao_conta')
