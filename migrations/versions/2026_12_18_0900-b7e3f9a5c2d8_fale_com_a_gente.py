"""fale com a gente: mensagens para a equipe e as respostas

Revision ID: b7e3f9a5c2d8
Revises: a6d2e8f4b1c3
Create Date: 2026-12-18 09:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b7e3f9a5c2d8'
down_revision: Union[str, Sequence[str], None] = 'a6d2e8f4b1c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'chamados',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=True),
        sa.Column('email_contato', sa.String(length=254), nullable=True),
        sa.Column('assunto', sa.Enum('CONTA', 'PAGAMENTO', 'PEDIDO', 'SUGESTAO', 'OUTRO', name='assuntochamado'),
                  nullable=False),
        sa.Column('mensagem', sa.Text(), nullable=False),
        sa.Column('pedido_id', sa.Integer(), nullable=True),
        sa.Column('criado_em', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('resposta', sa.Text(), nullable=True),
        sa.Column('respondido_em', sa.DateTime(), nullable=True),
        sa.Column('respondido_por_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['pedido_id'], ['pedidos.id'], name=op.f('fk_chamados_pedido_id_pedidos')),
        sa.ForeignKeyConstraint(['respondido_por_id'], ['usuarios.id'],
                                name=op.f('fk_chamados_respondido_por_id_usuarios')),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], name=op.f('fk_chamados_usuario_id_usuarios')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_chamados')),
    )
    with op.batch_alter_table('chamados', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_chamados_usuario_id'), ['usuario_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('chamados', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_chamados_usuario_id'))
    op.drop_table('chamados')
    # No PostgreSQL o enum é um TIPO do banco, que fica para trás quando a tabela
    # é apagada (e atrapalharia recriá-la). No SQLite não faz nada.
    sa.Enum(name='assuntochamado').drop(op.get_bind(), checkfirst=True)
