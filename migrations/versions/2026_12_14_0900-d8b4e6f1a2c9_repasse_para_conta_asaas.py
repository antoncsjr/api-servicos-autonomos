"""repasse para a conta de recebimento (Asaas) no lugar da carteira com saque

Revision ID: d8b4e6f1a2c9
Revises: c5f2a9d7e3b8
Create Date: 2026-12-14 09:00:00.000000

ANTES: o dinheiro dos serviços concluídos ficava numa "carteira" dentro do app
e o profissional sacava por Pix para a chave que cadastrava aqui.
AGORA: quando o serviço é concluído, a parte dele vai direto para a conta de
recebimento DELE no Asaas (uma subconta). Ele vê o saldo e transfere para o
banco pelo próprio Asaas.

- usuarios: entram asaas_conta_id, asaas_wallet_id e recebimento_situacao;
  saem pix_tipo e pix_chave (o app não guarda mais chave Pix: menos dado pessoal).
- pagamentos: entram os campos do repasse (status, número no Asaas, motivo, data).
- saques: a tabela sai (estava vazia: o app ainda não foi lançado).

Pagamentos já LIBERADOS antes desta mudança são marcados como repasse FEITO
(eram do intermediador simulado: não há nada a transferir).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd8b4e6f1a2c9'
down_revision: Union[str, Sequence[str], None] = 'c5f2a9d7e3b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STATUS_REPASSE = sa.Enum('ENVIANDO', 'FEITO', 'FALHOU', 'VERIFICAR', name='statusrepasse')


def upgrade() -> None:
    # No PostgreSQL o enum é um TIPO do banco, criado antes da coluna que o usa
    # (no SQLite não faz nada: lá o enum é só um texto com CHECK).
    STATUS_REPASSE.create(op.get_bind(), checkfirst=True)
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.add_column(sa.Column('asaas_conta_id', sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column('asaas_wallet_id', sa.String(length=60), nullable=True))
        batch_op.add_column(sa.Column('recebimento_situacao', sa.String(length=20), nullable=True))
        batch_op.drop_column('pix_chave')
        batch_op.drop_column('pix_tipo')

    with op.batch_alter_table('pagamentos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('repasse_status', STATUS_REPASSE, nullable=True))
        batch_op.add_column(sa.Column('repasse_id_externo', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('repasse_motivo', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('repassado_em', sa.DateTime(), nullable=True))
        batch_op.create_unique_constraint('uq_pagamentos_repasse_id_externo', ['repasse_id_externo'])

    op.execute("UPDATE pagamentos SET repasse_status = 'FEITO', repassado_em = liberado_em WHERE status = 'LIBERADO'")

    with op.batch_alter_table('saques', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_saques_usuario_id'))
    op.drop_table('saques')
    # No PostgreSQL o enum é um TIPO do banco, que fica para trás quando a tabela
    # é apagada (e atrapalharia recriá-la). No SQLite não faz nada.
    sa.Enum(name='statussaque').drop(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    # Volta a ESTRUTURA da carteira (vazia). Os dados do repasse se perdem.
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

    with op.batch_alter_table('pagamentos', schema=None) as batch_op:
        batch_op.drop_constraint('uq_pagamentos_repasse_id_externo', type_='unique')
        batch_op.drop_column('repassado_em')
        batch_op.drop_column('repasse_motivo')
        batch_op.drop_column('repasse_id_externo')
        batch_op.drop_column('repasse_status')
    STATUS_REPASSE.drop(op.get_bind(), checkfirst=True)

    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.add_column(sa.Column('pix_tipo', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('pix_chave', sa.String(length=100), nullable=True))
        batch_op.drop_column('recebimento_situacao')
        batch_op.drop_column('asaas_wallet_id')
        batch_op.drop_column('asaas_conta_id')
