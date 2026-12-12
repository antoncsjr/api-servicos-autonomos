"""cartão de crédito e débito: forma de pagamento, taxa do cartão e chargeback

- pagamentos.forma: "pix_boleto" ou "cartao"
- pagamentos.valor_taxa_cartao: a taxa do cartão paga pelo cliente (já dentro de "valor")
- pagamentos.chargeback_status / chargeback_em: contestação no banco do cartão
- pagamentos.repasse_desconto: quanto do repasse pagou um chargeback perdido antes
- usuarios.debito_chargeback: quanto ainda falta descontar do profissional

Revision ID: c5f0a2b7d9e3
Revises: b4e9f1a6c8d2
Create Date: 2026-12-25 09:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c5f0a2b7d9e3'
down_revision: Union[str, Sequence[str], None] = 'b4e9f1a6c8d2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("pagamentos") as tabela:
        tabela.add_column(sa.Column("forma", sa.String(20), nullable=False, server_default="pix_boleto"))
        tabela.add_column(sa.Column("valor_taxa_cartao", sa.Numeric(10, 2), nullable=False, server_default="0"))
        tabela.add_column(sa.Column("chargeback_status", sa.String(20), nullable=True))
        tabela.add_column(sa.Column("chargeback_em", sa.DateTime(), nullable=True))
        tabela.add_column(sa.Column("repasse_desconto", sa.Numeric(10, 2), nullable=True))
    with op.batch_alter_table("usuarios") as tabela:
        tabela.add_column(sa.Column("debito_chargeback", sa.Numeric(10, 2), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("usuarios") as tabela:
        tabela.drop_column("debito_chargeback")
    with op.batch_alter_table("pagamentos") as tabela:
        tabela.drop_column("repasse_desconto")
        tabela.drop_column("chargeback_em")
        tabela.drop_column("chargeback_status")
        tabela.drop_column("valor_taxa_cartao")
        tabela.drop_column("forma")
