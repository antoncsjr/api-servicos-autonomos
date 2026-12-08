"""
Agenda do profissional: em que dias e horários ele atende, e quais horários
ainda estão livres para um pedido novo.

Regras (Python puro, como em regras_pedido.py, fácil de testar):
- A agenda é um CALENDÁRIO: o profissional marca os dias em que vai atender,
  e CADA DIA tem o seu horário (ex.: segunda das 8h às 17h30, sábado das 8h às 12h).
- Os horários são guardados em MINUTOS desde a meia-noite (8h30 = 510).
- O cliente escolhe o começo do serviço de 30 em 30 minutos, a partir do
  começo do dia, pulando a pausa (almoço).
- Cada serviço tem uma DURAÇÃO (1h, meio período, dia inteiro...). Só aparecem
  os começos em que o trabalho CABE INTEIRO no dia. Se o trabalho atravessa a
  pausa, ele termina mais tarde (o profissional para para o almoço).
- Um pedido ativo (pendente, aceito ou em andamento) segura a agenda pelo
  tempo dele: nenhum outro trabalho pode se sobrepor. Assim que o cliente
  PEDE, o horário fica reservado; se o profissional recusa (ou o cliente
  cancela), ele volta a ficar livre; se aceita, continua ocupado.
- Serviço "a combinar" (sem duração) segura 1 hora até os dois combinarem.
- Quem não montou a agenda: o cliente escolhe o horário que quiser, desde que
  não bata em outro pedido ativo do profissional.
"""
import threading
from collections import defaultdict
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
# Quanto tempo segura um pedido "a combinar" (sem duração definida)
DURACAO_PADRAO_MINUTOS = 60
# Durações aceitas: de 30 em 30 minutos, de meia hora até 12 horas
DURACAO_MINIMA, DURACAO_MAXIMA = 30, 720

# Uma reserva por vez na agenda de cada profissional: dois clientes que pedem o
# MESMO horário no mesmo instante não podem passar os dois pela conferência.
# Quem chega primeiro reserva; o segundo já encontra o horário ocupado.
# (Com vários servidores, isso teria de ser uma trava no banco, como na carteira.)
_travas: dict[int, threading.Lock] = defaultdict(threading.Lock)


def trava_da_agenda(prestador_id: int) -> threading.Lock:
    return _travas[prestador_id]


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


def duracao_de(minutos: int | None) -> int:
    """A duração que vale para a agenda ("a combinar" = 1 hora)."""
    return minutos or DURACAO_PADRAO_MINUTOS


def fim_do_trabalho(comeco: int, duracao: int, dia: models.DiaAtendimento | None) -> int:
    """
    Em que minuto o trabalho termina. Se ele atravessa a pausa do dia, termina
    mais tarde: ex. começa 10h, leva 4h, almoço 12h-13h -> termina 15h.
    """
    fim = comeco + duracao
    if dia is not None and dia.pausa_inicio_min is not None and comeco < dia.pausa_inicio_min < fim:
        fim += dia.pausa_fim_min - dia.pausa_inicio_min
    return fim


def ocupados(
    db: Session, prestador_id: int, de: datetime, ate: datetime, ignorar_pedido_id: int | None = None,
) -> list[tuple[datetime, int]]:
    """Os pedidos ativos deste profissional no período: (começo, duração em minutos)."""
    consulta = select(models.Pedido.data_desejada, models.Pedido.duracao_minutos).where(
        models.Pedido.prestador_id == prestador_id,
        models.Pedido.status.in_(STATUS_QUE_OCUPAM),
        models.Pedido.data_desejada >= de,
        models.Pedido.data_desejada < ate,
    )
    if ignorar_pedido_id is not None:
        consulta = consulta.where(models.Pedido.id != ignorar_pedido_id)
    return [(quando, duracao_de(duracao)) for quando, duracao in db.execute(consulta)]


def comecos_do_dia(dia: models.DiaAtendimento) -> list[int]:
    """Todos os começos possíveis do dia (em minutos), sem olhar os pedidos."""
    comecos = []
    for minuto in range(dia.inicio_min, dia.fim_min, INTERVALO_MINUTOS):
        na_pausa = dia.pausa_inicio_min is not None and dia.pausa_inicio_min <= minuto < dia.pausa_fim_min
        if not na_pausa:
            comecos.append(minuto)
    return comecos


def _trechos_tomados(
    data: date, pedidos: list[tuple[datetime, int]], dia: models.DiaAtendimento | None,
) -> list[tuple[int, int]]:
    """Os pedidos daquele dia como trechos (começo, fim) em minutos."""
    trechos = []
    for quando, duracao in pedidos:
        if quando.date() == data:
            comeco = quando.hour * 60 + quando.minute
            trechos.append((comeco, fim_do_trabalho(comeco, duracao, dia)))
    return trechos


def _sobrepoe(comeco: int, fim: int, trechos: list[tuple[int, int]]) -> bool:
    return any(comeco < fim_tomado and comeco_tomado < fim for comeco_tomado, fim_tomado in trechos)


def livres_do_dia(dia: models.DiaAtendimento, pedidos: list[tuple[datetime, int]], duracao: int) -> list[int]:
    """Os começos do dia em que um trabalho DESTA duração cabe sem bater em outro pedido."""
    tomados = _trechos_tomados(dia.data, pedidos, dia)
    livres = []
    for minuto in comecos_do_dia(dia):
        fim = fim_do_trabalho(minuto, duracao, dia)
        if fim <= dia.fim_min and not _sobrepoe(minuto, fim, tomados):
            livres.append(minuto)
    return livres


def _dia_inteiro(data: date) -> tuple[datetime, datetime]:
    comeco = datetime.combine(data, datetime.min.time())
    return comeco, comeco + timedelta(days=1)


def horarios_livres(
    db: Session, prestador_id: int, duracao: int | None = None, agora: datetime | None = None,
) -> list[tuple[date, list[int]]]:
    """
    Os dias marcados dos próximos 60 dias, A PARTIR DE AMANHÃ (o profissional
    precisa de tempo para responder), com os começos livres de cada um (em minutos)
    para um trabalho desta duração. Dia sem nenhum horário livre não entra na lista.
    """
    duracao = duracao_de(duracao)
    agora = agora or datetime.now()
    primeiro = agora.date() + timedelta(days=1)
    ultimo = primeiro + timedelta(days=DIAS_A_FRENTE - 1)
    pedidos = ocupados(db, prestador_id, _dia_inteiro(primeiro)[0], _dia_inteiro(ultimo)[1])
    resultado = []
    for dia in dias_marcados(db, prestador_id, primeiro, ultimo):
        livres = livres_do_dia(dia, pedidos, duracao)
        if livres:
            resultado.append((dia.data, livres))
    return resultado


def horarios_reservados(
    db: Session, prestador_id: int, duracao: int | None = None, agora: datetime | None = None,
) -> list[tuple[date, list[int]]]:
    """
    Para quem NÃO montou a agenda: os começos (de 30 em 30 minutos) que já não
    dá para pedir, porque um trabalho desta duração bateria num pedido ativo.
    Mesmo período de horarios_livres; só os dias que têm algum pedido.
    """
    duracao = duracao_de(duracao)
    agora = agora or datetime.now()
    primeiro = agora.date() + timedelta(days=1)
    ultimo = primeiro + timedelta(days=DIAS_A_FRENTE - 1)
    pedidos = ocupados(db, prestador_id, _dia_inteiro(primeiro)[0], _dia_inteiro(ultimo)[1])
    resultado = []
    for data in sorted({quando.date() for quando, _ in pedidos}):
        tomados = _trechos_tomados(data, pedidos, None)
        minutos = [
            m for m in range(0, 24 * 60, INTERVALO_MINUTOS)
            if _sobrepoe(m, m + duracao, tomados)
        ]
        resultado.append((data, minutos))
    return resultado


def horario_disponivel(db: Session, prestador_id: int, quando: datetime, duracao: int | None = None) -> bool:
    """O cliente pode pedir para ESTE dia e horário? (Só vale para quem tem agenda.)"""
    if quando.second or quando.microsecond:
        return False
    dias = dias_marcados(db, prestador_id, quando.date(), quando.date())
    if not dias:
        return False
    pedidos = ocupados(db, prestador_id, *_dia_inteiro(quando.date()))
    return quando.hour * 60 + quando.minute in livres_do_dia(dias[0], pedidos, duracao_de(duracao))


def choca_com_outro_pedido(
    db: Session, prestador_id: int, quando: datetime, duracao: int, ignorar_pedido_id: int | None = None,
) -> bool:
    """
    O trabalho bateria em OUTRO pedido ativo do profissional? Usado no pedido
    de quem não montou a agenda, ao combinar outro horário e ao estender o
    tempo. (Aqui não exigimos dia marcado.)
    """
    dias = dias_marcados(db, prestador_id, quando.date(), quando.date())
    dia = dias[0] if dias else None
    pedidos = ocupados(db, prestador_id, *_dia_inteiro(quando.date()), ignorar_pedido_id=ignorar_pedido_id)
    comeco = quando.hour * 60 + quando.minute
    return _sobrepoe(comeco, fim_do_trabalho(comeco, duracao, dia), _trechos_tomados(quando.date(), pedidos, dia))
