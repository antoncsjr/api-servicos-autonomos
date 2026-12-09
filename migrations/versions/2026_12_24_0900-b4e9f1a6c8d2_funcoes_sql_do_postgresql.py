"""funções SQL da busca no PostgreSQL: sem_acento e distancia_km

No SQLite essas funções são feitas em Python e ensinadas ao banco a cada conexão
(database.py). No PostgreSQL elas moram dentro do banco: esta migration as cria.
No SQLite, não faz nada.

Revision ID: b4e9f1a6c8d2
Revises: a3d8e4f0b7c5
Create Date: 2026-12-24 09:00:00
"""
from typing import Sequence, Union

from alembic import op

from app import funcoes_sql

# revision identifiers, used by Alembic.
revision: str = 'b4e9f1a6c8d2'
down_revision: Union[str, Sequence[str], None] = 'a3d8e4f0b7c5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    funcoes_sql.criar_funcoes(op.get_bind())


def downgrade() -> None:
    funcoes_sql.apagar_funcoes(op.get_bind())
