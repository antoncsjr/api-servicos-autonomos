"""conta unica sem tipo de usuario

Revision ID: 3bec1b87fcf8
Revises: fb9686780942
Create Date: 2026-12-07 19:53:25.856375

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3bec1b87fcf8'
down_revision: Union[str, Sequence[str], None] = 'fb9686780942'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Conta única: "ser prestador" agora é ter serviço cadastrado (calculado),
    # então a coluna "tipo" deixa de existir. Nenhum dado se perde: quem era
    # prestador continua com os serviços dele.
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.drop_column('tipo')


def downgrade() -> None:
    """Downgrade schema."""
    # Volta a coluna. server_default: sem ele, o banco recusaria criar uma
    # coluna obrigatória numa tabela que já tem usuários.
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.add_column(sa.Column('tipo', sa.VARCHAR(length=9), nullable=False, server_default='CLIENTE'))
    # Quem tem serviço volta a ser prestador
    op.execute(
        "UPDATE usuarios SET tipo = 'PRESTADOR' "
        "WHERE id IN (SELECT DISTINCT prestador_id FROM servicos)"
    )
