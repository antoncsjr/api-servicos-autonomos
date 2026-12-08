"""
Agenda do profissional: em que dias e horas ele atende, e quais horários
ainda estão livres para um pedido novo.

Regras (Python puro, como em regras_pedido.py, fácil de testar):
- A agenda é um CALENDÁRIO: o profissional marca os dias em que vai atender.
- O horário (ex.: das 8h às 18h, com almoço) é um só, igual em todos esses dias.
- Um horário fica OCUPADO quando já existe um pedido ativo do profissional
  naquele dia e hora (pendente, aceito ou em andamento).
- Quem não montou a agenda continua como antes: o cliente escolhe qualquer horário.
"""
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models

# Status que "seguram" o horário do profissional
STATUS_QUE_OCUPAM = (
    models.StatusPedido.PENDENTE,
    models.StatusPedido.ACEITO,
    models.StatusPedido.EM_ANDAMENTO,
)
DIAS_A_FRENTE = 60  # o cliente vê o calendário dos próximos ~2 meses
# Até quando o profissional pode marcar dias (3 meses): agenda muito longa
# fica desatualizada, e o cliente marcaria algo que o profissional já esqueceu
DIAS_MAXIMOS_NA_AGENDA = 92


def tem_agenda(db: Session, prestador_id: int) -> bool:
    return db.scalar(
        select(models.HorarioAtendimento.id).where(models.HorarioAtendimento.usuario_id == prestador_id).limit(1)
    ) is not None


def horas_de_atendimento(db: Session, prestador_id: int) -> set[int]:
    """{8, 9, 10, 11, 13, ...}: as horas em que ele atende (iguais em todos os dias marcados)."""
    horas: set[int] = set()
    for faixa in db.scalars(
        select(models.HorarioAtendimento).where(models.HorarioAtendimento.usuario_id == prestador_id)
    ):
        horas.update(range(faixa.hora_inicio, faixa.hora_fim))
    return horas


def dias_marcados(db: Session, prestador_id: int, de: date, ate: date) -> set[date]:
    return set(db.scalars(
        select(models.DiaAtendimento.data).where(
            models.DiaAtendimento.usuario_id == prestador_id,
            models.DiaAtendimento.data >= de,
            models.DiaAtendimento.data <= ate,
        )
    ))


def ocupados(db: Session, prestador_id: int, de: datetime, ate: datetime) -> set[tuple[date, int]]:
    """(dia, hora) que já têm pedido ativo deste profissional."""
    datas = db.scalars(
        select(models.Pedido.data_desejada).where(
            models.Pedido.prestador_id == prestador_id,
            models.Pedido.status.in_(STATUS_QUE_OCUPAM),
            models.Pedido.data_desejada >= de,
            models.Pedido.data_desejada < ate,
        )
    )
    return {(d.date(), d.hour) for d in datas}


def horarios_livres(db: Session, prestador_id: int, agora: datetime | None = None) -> list[tuple[date, list[int]]]:
    """
    Os dias marcados dos próximos 60 dias, A PARTIR DE AMANHÃ (o profissional
    precisa de tempo para responder), com as horas livres de cada um. Dia sem
    hora livre não entra na lista.
    """
    agora = agora or datetime.now()
    primeiro = agora.date() + timedelta(days=1)
    ultimo = primeiro + timedelta(days=DIAS_A_FRENTE - 1)
    horas = horas_de_atendimento(db, prestador_id)
    tomados = ocupados(db, prestador_id, datetime.combine(primeiro, datetime.min.time()),
                       datetime.combine(ultimo + timedelta(days=1), datetime.min.time()))
    resultado = []
    for dia in sorted(dias_marcados(db, prestador_id, primeiro, ultimo)):
        livres = sorted(h for h in horas if (dia, h) not in tomados)
        if livres:
            resultado.append((dia, livres))
    return resultado


def horario_disponivel(db: Session, prestador_id: int, quando: datetime) -> bool:
    """O cliente pode pedir para ESTE dia e hora? (Só vale para quem tem agenda.)"""
    if quando.minute or quando.second:
        return False  # a agenda é de hora em hora
    if quando.hour not in horas_de_atendimento(db, prestador_id):
        return False
    if not dias_marcados(db, prestador_id, quando.date(), quando.date()):
        return False
    return (quando.date(), quando.hour) not in ocupados(
        db, prestador_id, quando.replace(minute=0), quando.replace(minute=0) + timedelta(hours=1),
    )
