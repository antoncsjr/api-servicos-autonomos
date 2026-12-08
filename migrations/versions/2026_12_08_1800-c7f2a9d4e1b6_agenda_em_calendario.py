"""agenda em calendario (dias marcados + um horario so)

Revision ID: c7f2a9d4e1b6
Revises: b4e8a1c2d3f5
Create Date: 2026-12-08 18:00:00.000000

Antes: agenda SEMANAL ("segunda das 8h às 12h") + folgas.
Agora: o profissional marca no CALENDÁRIO os dias em que atende, e o horário
é um só para todos eles.

Quem já tinha agenda não perde nada: os dias da semana dele viram dias
marcados nos próximos 60 dias (menos as folgas), e o horário vem do dia da
semana em que ele atendia mais horas.
"""
from datetime import date, timedelta
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c7f2a9d4e1b6'
down_revision: Union[str, Sequence[str], None] = 'b4e8a1c2d3f5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DIAS_CONVERTIDOS = 60


def upgrade() -> None:
    """Upgrade schema."""
    dias_atendimento = op.create_table(
        'dias_atendimento',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=False),
        sa.Column('data', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], name=op.f('fk_dias_atendimento_usuario_id_usuarios')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_dias_atendimento')),
        sa.UniqueConstraint('usuario_id', 'data', name='dia_atendimento_unico'),
    )
    with op.batch_alter_table('dias_atendimento', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_dias_atendimento_usuario_id'), ['usuario_id'], unique=False)

    # ----- Converte as agendas semanais que já existem -----
    conexao = op.get_bind()
    faixas = conexao.execute(sa.text(
        "SELECT usuario_id, dia_semana, hora_inicio, hora_fim FROM horarios_atendimento"
    )).fetchall()
    folgas = conexao.execute(sa.text("SELECT usuario_id, data FROM folgas")).fetchall()
    folgas_por_usuario: dict[int, set[str]] = {}
    for usuario_id, data in folgas:
        folgas_por_usuario.setdefault(usuario_id, set()).add(str(data))

    semana_por_usuario: dict[int, dict[int, list[tuple[int, int]]]] = {}
    for usuario_id, dia_semana, inicio, fim in faixas:
        semana_por_usuario.setdefault(usuario_id, {}).setdefault(dia_semana, []).append((inicio, fim))

    hoje = date.today()
    novos_dias = []
    horario_escolhido: dict[int, list[tuple[int, int]]] = {}
    for usuario_id, semana in semana_por_usuario.items():
        # O horário que vale para todos: o do dia da semana com mais horas de atendimento
        horario_escolhido[usuario_id] = max(semana.values(), key=lambda fs: sum(f - i for i, f in fs))
        for i in range(DIAS_CONVERTIDOS):
            dia = hoje + timedelta(days=i)
            if dia.weekday() in semana and str(dia) not in folgas_por_usuario.get(usuario_id, set()):
                novos_dias.append({"usuario_id": usuario_id, "data": dia})
    if novos_dias:
        op.bulk_insert(dias_atendimento, novos_dias)

    # Fica só o horário escolhido de cada pessoa (uma vez, sem dia da semana)
    conexao.execute(sa.text("DELETE FROM horarios_atendimento"))
    with op.batch_alter_table('horarios_atendimento', schema=None) as batch_op:
        batch_op.drop_column('dia_semana')
    for usuario_id, horario in horario_escolhido.items():
        for inicio, fim in sorted(set(horario)):
            conexao.execute(
                sa.text("INSERT INTO horarios_atendimento (usuario_id, hora_inicio, hora_fim) VALUES (:u, :i, :f)"),
                {"u": usuario_id, "i": inicio, "f": fim},
            )

    with op.batch_alter_table('folgas', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_folgas_usuario_id'))
    op.drop_table('folgas')


def downgrade() -> None:
    """Downgrade schema."""
    # Volta ao formato semanal. Os dias marcados não têm como virar uma semana
    # exata: o horário passa a valer para os dias da semana que tinham dia marcado.
    op.create_table(
        'folgas',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=False),
        sa.Column('data', sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], name=op.f('fk_folgas_usuario_id_usuarios')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_folgas')),
        sa.UniqueConstraint('usuario_id', 'data', name='folga_unica'),
    )
    with op.batch_alter_table('folgas', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_folgas_usuario_id'), ['usuario_id'], unique=False)

    conexao = op.get_bind()
    horarios = conexao.execute(sa.text(
        "SELECT usuario_id, hora_inicio, hora_fim FROM horarios_atendimento"
    )).fetchall()
    dias = conexao.execute(sa.text("SELECT usuario_id, data FROM dias_atendimento")).fetchall()
    semanas: dict[int, set[int]] = {}
    for usuario_id, data in dias:
        semanas.setdefault(usuario_id, set()).add(date.fromisoformat(str(data)).weekday())

    conexao.execute(sa.text("DELETE FROM horarios_atendimento"))
    with op.batch_alter_table('horarios_atendimento', schema=None) as batch_op:
        batch_op.add_column(sa.Column('dia_semana', sa.Integer(), nullable=False, server_default='0'))
    for usuario_id, inicio, fim in horarios:
        for dia_semana in sorted(semanas.get(usuario_id, set())):
            conexao.execute(
                sa.text("INSERT INTO horarios_atendimento (usuario_id, dia_semana, hora_inicio, hora_fim) "
                        "VALUES (:u, :d, :i, :f)"),
                {"u": usuario_id, "d": dia_semana, "i": inicio, "f": fim},
            )

    with op.batch_alter_table('dias_atendimento', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_dias_atendimento_usuario_id'))
    op.drop_table('dias_atendimento')
