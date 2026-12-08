"""email confirmado, codigos de e-mail e versao da sessao

Revision ID: b4e8a1c2d3f5
Revises: 7d1e5b2a9c40
Create Date: 2026-12-08 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b4e8a1c2d3f5'
down_revision: Union[str, Sequence[str], None] = '7d1e5b2a9c40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.add_column(sa.Column('email_confirmado_em', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('sessao_versao', sa.Integer(), server_default='0', nullable=False))
    # Contas que já existiam contam como confirmadas: não faz sentido cobrar o
    # código de quem já usava o app antes desta regra existir
    op.execute("UPDATE usuarios SET email_confirmado_em = criado_em WHERE anonimizado_em IS NULL")

    op.create_table(
        'codigos_email',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('codigo_hash', sa.String(length=64), nullable=False),
        sa.Column('expira_em', sa.DateTime(), nullable=False),
        sa.Column('tentativas', sa.Integer(), server_default='0', nullable=False),
        sa.Column('usado_em', sa.DateTime(), nullable=True),
        sa.Column('criado_em', sa.DateTime(), server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('codigos_email', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_codigos_email_usuario_id'), ['usuario_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('codigos_email', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_codigos_email_usuario_id'))
    op.drop_table('codigos_email')
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.drop_column('sessao_versao')
        batch_op.drop_column('email_confirmado_em')
