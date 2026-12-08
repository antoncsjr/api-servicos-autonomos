"""
Agenda do profissional: em que dias e horas ele atende, e quais horários
ainda estão livres para um pedido novo.

Regras (Python puro, como em regras_pedido.py, fácil de testar):
- A agenda é SEMANAL: "segunda das 8h às 12h", "sábado das 9h às 13h"...
- Folgas são dias específicos em que ele não atende.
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
DIAS_A_FRENTE = 14  # o app mostra as próximas 2 semanas


def tem_agenda(db: Session, prestador_id: int) -> bool:
    return db.scalar(
        select(models.HorarioAtendimento.id).where(models.HorarioAtendimento.usuario_id == prestador_id).limit(1)
    ) is not None


def horas_da_semana(db: Session, prestador_id: int) -> dict[int, set[int]]:
    """{0: {8, 9, 10, 11}, ...}: em que horas ele atende em cada dia da semana."""
    horas: dict[int, set[int]] = {}
    for faixa in db.scalars(
        select(models.HorarioAtendimento).where(models.HorarioAtendimento.usuario_id == prestador_id)
    ):
        horas.setdefault(faixa.dia_semana, set()).update(range(faixa.hora_inicio, faixa.hora_fim))
    return horas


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


def folgas(db: Session, prestador_id: int, de: date, ate: date) -> set[date]:
    return set(db.scalars(
        select(models.Folga.data).where(
            models.Folga.usuario_id == prestador_id, models.Folga.data >= de, models.Folga.data <= ate,
        )
    ))


def horarios_livres(db: Session, prestador_id: int, agora: datetime | None = None) -> list[tuple[date, list[int]]]:
    """
    Os próximos 14 dias, A PARTIR DE AMANHÃ (como no app: o profissional precisa
    de tempo para responder), com as horas livres de cada um. Dia sem hora livre
    não entra na lista.
    """
    agora = agora or datetime.now()
    primeiro = agora.date() + timedelta(days=1)
    ultimo = primeiro + timedelta(days=DIAS_A_FRENTE - 1)
    semana = horas_da_semana(db, prestador_id)
    dias_de_folga = folgas(db, prestador_id, primeiro, ultimo)
    tomados = ocupados(db, prestador_id, datetime.combine(primeiro, datetime.min.time()),
                       datetime.combine(ultimo + timedelta(days=1), datetime.min.time()))
    resultado = []
    for i in range(DIAS_A_FRENTE):
        dia = primeiro + timedelta(days=i)
        if dia in dias_de_folga:
            continue
        horas = sorted(h for h in semana.get(dia.weekday(), set()) if (dia, h) not in tomados)
        if horas:
            resultado.append((dia, horas))
    return resultado


def horario_disponivel(db: Session, prestador_id: int, quando: datetime) -> bool:
    """O cliente pode pedir para ESTE dia e hora? (Só vale para quem tem agenda.)"""
    if quando.minute or quando.second:
        return False  # a agenda é de hora em hora
    if quando.hour not in horas_da_semana(db, prestador_id).get(quando.weekday(), set()):
        return False
    if quando.date() in folgas(db, prestador_id, quando.date(), quando.date()):
        return False
    return (quando.date(), quando.hour) not in ocupados(
        db, prestador_id, quando.replace(minute=0), quando.replace(minute=0) + timedelta(hours=1),
    )
