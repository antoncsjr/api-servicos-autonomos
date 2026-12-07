"""cidades com nome oficial do IBGE

Revision ID: af7aa58a3930
Revises: fa40d23ad06a
Create Date: 2026-12-07 20:48:14.116429

Só DADOS (nenhuma coluna muda). Para cada conta com cidade E estado:
  - a cidade existe naquele estado -> grava o nome oficial ("sao paulo" -> "São Paulo");
  - não existe (erro de digitação, cidade de outro estado...) -> a cidade fica vazia.
    Com a cidade vazia, cadastro_completo vira false e o app pede para a pessoa
    escolher de novo, agora na lista. Melhor do que inventar uma cidade por ela.
Contas sem estado ficam como estão: o app já pede para completar.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app import cidades

# revision identifiers, used by Alembic.
revision: str = 'af7aa58a3930'
down_revision: Union[str, Sequence[str], None] = 'fa40d23ad06a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conexao = op.get_bind()
    contas = conexao.execute(
        sa.text("SELECT id, cidade, uf FROM usuarios WHERE cidade IS NOT NULL AND uf IS NOT NULL")
    ).all()
    for id_, cidade, uf in contas:
        oficial = cidades.nome_oficial(cidade, uf)
        if oficial != cidade:
            conexao.execute(
                sa.text("UPDATE usuarios SET cidade = :cidade WHERE id = :id"),
                {"cidade": oficial, "id": id_},  # None quando não achou: a pessoa escolhe de novo
            )


def downgrade() -> None:
    # Não há como voltar ao texto antigo (e nem precisa: o nome oficial também
    # é um texto válido para a versão anterior da API).
    pass
