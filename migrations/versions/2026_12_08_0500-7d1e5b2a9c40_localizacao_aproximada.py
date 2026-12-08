"""localizacao aproximada (busca perto de mim)

Revision ID: 7d1e5b2a9c40
Revises: 3c49e66caa4d
Create Date: 2026-12-08 05:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7d1e5b2a9c40'
down_revision: Union[str, Sequence[str], None] = '3c49e66caa4d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Tudo opcional: só tem localização quem ativar a busca por distância
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.add_column(sa.Column('latitude', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('longitude', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('localizacao_em', sa.DateTime(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('usuarios', schema=None) as batch_op:
        batch_op.drop_column('localizacao_em')
        batch_op.drop_column('longitude')
        batch_op.drop_column('latitude')
