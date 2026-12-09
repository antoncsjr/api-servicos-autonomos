"""carteira: chave pix e saques

Revision ID: a7d3e9f2c5b1
Revises: f1c8d2e6a4b9
Create Date: 2026-12-11 09:00:00.000000

- usuarios.pix_tipo / pix_chave: para onde vai o saque.
- saques: cada saque da carteira (valor, chave usada, status).

Nada muda no que já existe: o saldo de cada prestador é calculado a partir
dos pagamentos já liberados.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7d3e9f2c5b1'
down_revision: Union[str, Sequence[str], None] = 'f1c8d2e6a4b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.add_column(sa.Column('pix_tipo', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('pix_chave', sa.String(length=100), nullable=True))
    op.create_table(
        'saques',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=False),
        sa.Column('valor', sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column('status', sa.Enum('SOLICITADO', 'PAGO', 'FALHOU', name='statussaque'), nullable=False),
        sa.Column('pix_tipo', sa.String(length=10), nullable=False),
        sa.Column('pix_chave', sa.String(length=100), nullable=False),
        sa.Column('provedor', sa.String(length=30), nullable=False),
        sa.Column('id_externo', sa.String(length=100), nullable=True),
        sa.Column('motivo_falha', sa.String(length=200), nullable=True),
        sa.Column('criado_em', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('pago_em', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id_externo'),
    )
    with op.batch_alter_table('saques', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_saques_usuario_id'), ['usuario_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('saques', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_saques_usuario_id'))
    op.drop_table('saques')
    # No PostgreSQL o enum é um TIPO do banco, que fica para trás quando a tabela
    # é apagada (e atrapalharia recriá-la). No SQLite não faz nada.
    sa.Enum(name='statussaque').drop(op.get_bind(), checkfirst=True)
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.drop_column('pix_chave')
        batch_op.drop_column('pix_tipo')
