"""
Agenda do profissional: em que dias e horários ele atende, e quais horários
ainda estão livres para um pedido novo.

Regras (Python puro, como em regras_pedido.py, fácil de testar):
- A agenda é um CALENDÁRIO: o profissional marca os dias em que vai atender,
  e CADA DIA tem o seu horário (ex.: segunda das 8h às 17h30, sábado das 8h às 12h).
- Os horários são guardados em MINUTOS desde a meia-noite (8h30 = 510).
- O cliente escolhe o começo do serviço de 30 em 30 minutos, a partir do
  começo do dia, até antes do fim, pulando a pausa (almoço).
- Um pedido ativo (pendente, aceito ou em andamento) segura 1 hora: os
  começos a menos de 1 hora dele ficam ocupados.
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
INTERVALO_MINUTOS = 30  # de quanto em quanto tempo o cliente pode marcar o começo
DURACAO_RESERVA_MINUTOS = 60  # quanto tempo um pedido "segura" da agenda


def texto_hora(minutos: int) -> str:
    """510 -> "08:30" """
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def tem_agenda(db: Session, prestador_id: int) -> bool:
    """Agenda ligada = tem um horário padrão salvo."""
    return db.scalar(
        select(models.HorarioAtendimento.id).where(models.HorarioAtendimento.usuario_id == prestador_id).limit(1)
    ) is not None


def dias_marcados(db: Session, prestador_id: int, de: date, ate: date) -> list[models.DiaAtendimento]:
    return list(db.scalars(
        select(models.DiaAtendimento)
        .where(
            models.DiaAtendimento.usuario_id == prestador_id,
            models.DiaAtendimento.data >= de,
            models.DiaAtendimento.data <= ate,
        )
        .order_by(models.DiaAtendimento.data)
    ))


def ocupados(db: Session, prestador_id: int, de: datetime, ate: datetime) -> list[datetime]:
    """Os começos dos pedidos ativos deste profissional no período."""
    return list(db.scalars(
        select(models.Pedido.data_desejada).where(
            models.Pedido.prestador_id == prestador_id,
            models.Pedido.status.in_(STATUS_QUE_OCUPAM),
            models.Pedido.data_desejada >= de,
            models.Pedido.data_desejada < ate,
        )
    ))


def comecos_do_dia(dia: models.DiaAtendimento) -> list[int]:
    """Todos os começos possíveis do dia (em minutos), sem olhar os pedidos."""
    comecos = []
    for minuto in range(dia.inicio_min, dia.fim_min, INTERVALO_MINUTOS):
        na_pausa = dia.pausa_inicio_min is not None and dia.pausa_inicio_min <= minuto < dia.pausa_fim_min
        if not na_pausa:
            comecos.append(minuto)
    return comecos


def livres_do_dia(dia: models.DiaAtendimento, pedidos: list[datetime]) -> list[int]:
    """Os começos do dia que nenhum pedido ativo está segurando."""
    tomados = [p.hour * 60 + p.minute for p in pedidos if p.date() == dia.data]
    return [
        minuto for minuto in comecos_do_dia(dia)
        if all(abs(minuto - t) >= DURACAO_RESERVA_MINUTOS for t in tomados)
    ]


def horarios_livres(db: Session, prestador_id: int, agora: datetime | None = None) -> list[tuple[date, list[int]]]:
    """
    Os dias marcados dos próximos 60 dias, A PARTIR DE AMANHÃ (o profissional
    precisa de tempo para responder), com os começos livres de cada um (em minutos).
    Dia sem nenhum horário livre não entra na lista.
    """
    agora = agora or datetime.now()
    primeiro = agora.date() + timedelta(days=1)
    ultimo = primeiro + timedelta(days=DIAS_A_FRENTE - 1)
    pedidos = ocupados(db, prestador_id, datetime.combine(primeiro, datetime.min.time()),
                       datetime.combine(ultimo + timedelta(days=1), datetime.min.time()))
    resultado = []
    for dia in dias_marcados(db, prestador_id, primeiro, ultimo):
        livres = livres_do_dia(dia, pedidos)
        if livres:
            resultado.append((dia.data, livres))
    return resultado


def horario_disponivel(db: Session, prestador_id: int, quando: datetime) -> bool:
    """O cliente pode pedir para ESTE dia e horário? (Só vale para quem tem agenda.)"""
    if quando.second or quando.microsecond:
        return False
    dias = dias_marcados(db, prestador_id, quando.date(), quando.date())
    if not dias:
        return False
    inicio_do_dia = datetime.combine(quando.date(), datetime.min.time())
    pedidos = ocupados(db, prestador_id, inicio_do_dia, inicio_do_dia + timedelta(days=1))
    return quando.hour * 60 + quando.minute in livres_do_dia(dias[0], pedidos)
