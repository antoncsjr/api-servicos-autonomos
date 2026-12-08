"""horario por dia, em minutos

Revision ID: e4b7c1d9f3a2
Revises: d9a3b5c7e2f4
Create Date: 2026-12-09 08:00:00.000000

Antes: um horário só para todos os dias, em horas inteiras, podendo ter
várias faixas (8h-12h e 13h-18h).
Agora: cada dia marcado tem o SEU horário, em minutos (8h30 = 510), com uma
pausa opcional. O horário padrão (o que o app sugere) fica em
horarios_atendimento, uma linha por pessoa.

Quem já tinha agenda não perde nada: as faixas viram "do começo da primeira
ao fim da última", e o buraco entre a 1ª e a 2ª vira a pausa. Esse horário é
copiado para cada dia que a pessoa já tinha marcado.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e4b7c1d9f3a2'
down_revision: Union[str, Sequence[str], None] = 'd9a3b5c7e2f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _padroes_antigos(conexao) -> dict[int, tuple[int, int, int | None, int | None]]:
    """usuario_id -> (inicio, fim, pausa_inicio, pausa_fim) em minutos, a partir das faixas em horas."""
    faixas: dict[int, list[tuple[int, int]]] = {}
    for usuario_id, inicio, fim in conexao.execute(sa.text(
        "SELECT usuario_id, hora_inicio, hora_fim FROM horarios_atendimento ORDER BY usuario_id, hora_inicio"
    )):
        faixas.setdefault(usuario_id, []).append((inicio, fim))
    padroes = {}
    for usuario_id, lista in faixas.items():
        inicio, fim = lista[0][0] * 60, lista[-1][1] * 60
        pausa = (lista[0][1] * 60, lista[1][0] * 60) if len(lista) > 1 and lista[1][0] > lista[0][1] else (None, None)
        padroes[usuario_id] = (inicio, fim, *pausa)
    return padroes


def upgrade() -> None:
    conexao = op.get_bind()
    padroes = _padroes_antigos(conexao)

    with op.batch_alter_table('horarios_atendimento', schema=None) as batch_op:
        batch_op.drop_column('hora_inicio')
        batch_op.drop_column('hora_fim')
        batch_op.add_column(sa.Column('inicio_min', sa.Integer(), nullable=False, server_default='480'))
        batch_op.add_column(sa.Column('fim_min', sa.Integer(), nullable=False, server_default='1080'))
        batch_op.add_column(sa.Column('pausa_inicio_min', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('pausa_fim_min', sa.Integer(), nullable=True))
    with op.batch_alter_table('dias_atendimento', schema=None) as batch_op:
        batch_op.add_column(sa.Column('inicio_min', sa.Integer(), nullable=False, server_default='480'))
        batch_op.add_column(sa.Column('fim_min', sa.Integer(), nullable=False, server_default='1080'))
        batch_op.add_column(sa.Column('pausa_inicio_min', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('pausa_fim_min', sa.Integer(), nullable=True))

    # Uma linha de horário padrão por pessoa, e o mesmo horário em cada dia dela
    conexao.execute(sa.text("DELETE FROM horarios_atendimento"))
    for usuario_id, (inicio, fim, pausa_inicio, pausa_fim) in padroes.items():
        valores = {"u": usuario_id, "i": inicio, "f": fim, "pi": pausa_inicio, "pf": pausa_fim}
        conexao.execute(sa.text(
            "INSERT INTO horarios_atendimento (usuario_id, inicio_min, fim_min, pausa_inicio_min, pausa_fim_min) "
            "VALUES (:u, :i, :f, :pi, :pf)"
        ), valores)
        conexao.execute(sa.text(
            "UPDATE dias_atendimento SET inicio_min = :i, fim_min = :f, pausa_inicio_min = :pi, pausa_fim_min = :pf "
            "WHERE usuario_id = :u"
        ), valores)

    # Os valores padrão só serviam para preencher as linhas que já existiam
    for tabela in ('horarios_atendimento', 'dias_atendimento'):
        with op.batch_alter_table(tabela, schema=None) as batch_op:
            batch_op.alter_column('inicio_min', server_default=None)
            batch_op.alter_column('fim_min', server_default=None)


def downgrade() -> None:
    conexao = op.get_bind()
    padroes = list(conexao.execute(sa.text(
        "SELECT usuario_id, inicio_min, fim_min, pausa_inicio_min, pausa_fim_min FROM horarios_atendimento"
    )))
    with op.batch_alter_table('dias_atendimento', schema=None) as batch_op:
        for coluna in ('pausa_fim_min', 'pausa_inicio_min', 'fim_min', 'inicio_min'):
            batch_op.drop_column(coluna)
    with op.batch_alter_table('horarios_atendimento', schema=None) as batch_op:
        for coluna in ('pausa_fim_min', 'pausa_inicio_min', 'fim_min', 'inicio_min'):
            batch_op.drop_column(coluna)
        batch_op.add_column(sa.Column('hora_inicio', sa.Integer(), nullable=False, server_default='8'))
        batch_op.add_column(sa.Column('hora_fim', sa.Integer(), nullable=False, server_default='18'))
    # Volta para faixas em horas inteiras (os minutos são arredondados)
    conexao.execute(sa.text("DELETE FROM horarios_atendimento"))
    for usuario_id, inicio, fim, pausa_inicio, pausa_fim in padroes:
        faixas = [(inicio, pausa_inicio), (pausa_fim, fim)] if pausa_inicio is not None else [(inicio, fim)]
        for de, ate in faixas:
            hora_de, hora_ate = de // 60, max(de // 60 + 1, -(-ate // 60))
            conexao.execute(sa.text(
                "INSERT INTO horarios_atendimento (usuario_id, hora_inicio, hora_fim) VALUES (:u, :i, :f)"
            ), {"u": usuario_id, "i": hora_de, "f": hora_ate})
    with op.batch_alter_table('horarios_atendimento', schema=None) as batch_op:
        batch_op.alter_column('hora_inicio', server_default=None)
        batch_op.alter_column('hora_fim', server_default=None)
