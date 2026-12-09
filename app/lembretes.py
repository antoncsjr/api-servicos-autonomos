"""
Lembretes de horário: um aviso no celular do cliente E do profissional
  - na VÉSPERA (24 horas antes do serviço) e
  - 1 HORA ANTES.

Só para pedidos ACEITOS (combinados e ainda não começados). Se o pedido ainda
não foi pago, o lembrete diz isso: o cliente lembra de pagar e o profissional
sabe que não deve sair de casa antes (o código de início só aparece depois do
pagamento).

QUEM MANDA: diferente do prazo de 48h (que é aplicado quando alguém abre o
app), o lembrete tem HORA CERTA, então precisa de um "relógio" rodando sozinho.
Quando a API liga, ela começa uma thread que chama enviar_lembretes() de minuto
em minuto (veja iniciar_relogio, chamado em app/main.py).

NUNCA DUAS VEZES: cada pedido guarda quando cada lembrete saiu. Antes de mandar,
um UPDATE "marca SE ainda estiver vazio": com dois servidores rodando ao mesmo
tempo, só um consegue marcar, e só esse manda.

O MESMO RELÓGIO também:
  - conclui os pedidos cujo prazo de confirmação venceu (e avisa os dois), sem
    esperar alguém abrir o app (veja concluir_prazos_vencidos);
  - lembra o cliente de AVALIAR, uma vez, 1 dia depois do serviço concluído.

Privacidade: como todo push, o texto não leva endereço, telefone nem valores.
Para rodar uma vez na mão: python -m app.lembretes
"""
import logging
import threading
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import config, models, notificacoes
from app.pagamentos import esta_pago
from app.security import agora_utc

log = logging.getLogger(__name__)

# Véspera: a partir de 24h antes. Se faltar menos de 2h, nem manda: o de
# "1 hora antes" já vai sair (dois avisos seguidos só incomodam).
VESPERA = timedelta(hours=24)
VESPERA_ATE = timedelta(hours=2)
UMA_HORA = timedelta(hours=1)
# Avaliar: 1 dia depois de concluir (dá tempo de avaliar sozinho, sem ser
# cobrado). Depois de 7 dias não lembra mais: aviso de serviço antigo é chato.
AVALIAR_DEPOIS = timedelta(days=1)
AVALIAR_ATE = timedelta(days=7)


def hora_curta(quando: datetime) -> str:
    """10:00 -> "10h"; 10:30 -> "10h30" (o jeito que se fala)."""
    return f"{quando.hour}h" if quando.minute == 0 else f"{quando.hour}h{quando.minute:02d}"


def dia_falado(quando: datetime, agora: datetime) -> str:
    """ "hoje", "amanhã" ou "dia 15/01" """
    dias = (quando.date() - agora.date()).days
    if dias == 0:
        return "hoje"
    if dias == 1:
        return "amanhã"
    return f"dia {quando:%d/%m}"


def _marcar(db: Session, pedido: models.Pedido, coluna, agora: datetime) -> bool:
    """
    Marca o lembrete como enviado SÓ SE ainda estiver vazio. Devolve True se
    fomos nós que marcamos (quem marca é quem manda o aviso).
    """
    resultado = db.execute(
        update(models.Pedido)
        .where(models.Pedido.id == pedido.id, coluna.is_(None),
               models.Pedido.data_desejada == pedido.data_desejada)  # o horário não mudou no meio
        .values({coluna.key: agora})
    )
    db.commit()
    return resultado.rowcount == 1


def _avisar_os_dois(db: Session, pedido: models.Pedido, titulo: str, agora: datetime) -> None:
    cliente, prestador = pedido.cliente, pedido.prestador
    servico = pedido.servico.titulo
    quando = f"{dia_falado(pedido.data_desejada, agora)} às {hora_curta(pedido.data_desejada)}"
    if esta_pago(pedido):
        texto_cliente = (f"\"{servico}\" com {notificacoes.primeiro_nome(prestador)}, {quando}. "
                         "Quando o profissional chegar, passe o código de início que está no app.")
        texto_prestador = (f"\"{servico}\" para {notificacoes.primeiro_nome(cliente)}, {quando}. "
                           "Ao chegar, peça o código de início. O endereço está no pedido.")
    else:
        texto_cliente = (f"\"{servico}\" com {notificacoes.primeiro_nome(prestador)}, {quando}. "
                         "Falta pagar pelo app: sem o pagamento, o profissional não vai até você.")
        texto_prestador = (f"\"{servico}\" para {notificacoes.primeiro_nome(cliente)}, {quando}. "
                           f"{notificacoes.primeiro_nome(cliente)} ainda não pagou: espere o pagamento antes de sair.")
    notificacoes.avisar(db, cliente, "lembrete_horario", titulo, texto_cliente, pedido)
    notificacoes.avisar(db, prestador, "lembrete_horario", titulo, texto_prestador, pedido)


def enviar_lembretes(db: Session, agora: datetime | None = None) -> int:
    """
    Manda os lembretes que já estão na hora. Devolve quantos pedidos foram lembrados.
    'agora' é o horário LOCAL (como data_desejada é guardada); os testes passam um fixo.
    """
    agora = agora or datetime.now()
    # Só olha o que pode precisar de lembrete: aceito, ainda não começou, nas próximas 24h
    candidatos = db.scalars(
        select(models.Pedido).where(
            models.Pedido.status == models.StatusPedido.ACEITO,
            models.Pedido.data_desejada > agora,
            models.Pedido.data_desejada <= agora + VESPERA,
        )
    ).all()
    lembrados = 0
    for pedido in candidatos:
        falta = pedido.data_desejada - agora
        if falta <= UMA_HORA:
            if _marcar(db, pedido, models.Pedido.lembrete_uma_hora_em, agora):
                # Se a véspera não saiu (pedido combinado em cima da hora), também não sai mais
                _marcar(db, pedido, models.Pedido.lembrete_vespera_em, agora)
                _avisar_os_dois(db, pedido, f"Daqui a pouco: {hora_curta(pedido.data_desejada)}", agora)
                lembrados += 1
        elif falta > VESPERA_ATE:
            if _marcar(db, pedido, models.Pedido.lembrete_vespera_em, agora):
                _avisar_os_dois(db, pedido, f"Lembrete: {dia_falado(pedido.data_desejada, agora)} "
                                            f"às {hora_curta(pedido.data_desejada)}", agora)
                lembrados += 1
    return lembrados


def enviar_lembretes_de_avaliar(db: Session, agora: datetime | None = None) -> int:
    """
    Lembra o cliente de avaliar, UMA vez. Só pedidos concluídos sem avaliação,
    que o cliente não tirou da lista (tirar da lista = "não quero mais ver").
    'agora' em UTC, como concluido_em.
    """
    agora = agora or agora_utc()
    candidatos = db.scalars(
        select(models.Pedido).where(
            models.Pedido.status == models.StatusPedido.CONCLUIDO,
            models.Pedido.concluido_em <= agora - AVALIAR_DEPOIS,
            models.Pedido.concluido_em > agora - AVALIAR_ATE,
            models.Pedido.lembrete_avaliar_em.is_(None),
            models.Pedido.arquivado_cliente_em.is_(None),
            ~models.Pedido.avaliacao.has(),
        )
    ).all()
    lembrados = 0
    for pedido in candidatos:
        marcou = db.execute(
            update(models.Pedido)
            .where(models.Pedido.id == pedido.id, models.Pedido.lembrete_avaliar_em.is_(None))
            .values(lembrete_avaliar_em=agora)
        ).rowcount == 1
        db.commit()
        if marcou:
            notificacoes.avisar(
                db, pedido.cliente, "lembrete_avaliar", "Como foi o serviço?",
                f"Conte como foi \"{pedido.servico.titulo}\" com {notificacoes.primeiro_nome(pedido.prestador)}. "
                "Sua avaliação ajuda outras pessoas a escolher.", pedido,
            )
            lembrados += 1
    return lembrados


def rodar_uma_vez(db: Session) -> None:
    """Uma volta do relógio: prazos vencidos, lembretes, e faxina (tentativas e registros de acesso velhos)."""
    from app import limite
    from app.registro_acesso import apagar_registros_antigos
    from app.routers.pedidos import concluir_prazos_vencidos  # aqui dentro: evita import circular

    concluir_prazos_vencidos(db)
    enviar_lembretes(db)
    enviar_lembretes_de_avaliar(db)
    limite.apagar_antigas(db)
    # Marco Civil: guardar 6 meses; LGPD: não guardar além disso. Num servidor de
    # hospedagem não há agendador (cron), então a faxina mora aqui no relógio.
    apagar_registros_antigos(db)


# ---------------------------------------------------------------------------
# O relógio: uma thread que acorda de minuto em minuto
# ---------------------------------------------------------------------------
_parar = threading.Event()


def _rodar_em_loop() -> None:
    from app.database import SessionLocal  # aqui dentro: roda fora de qualquer requisição

    while not _parar.wait(config.LEMBRETES_INTERVALO_SEGUNDOS):
        try:
            with SessionLocal() as db:
                rodar_uma_vez(db)
        except Exception:  # um erro (ex.: banco ocupado) não pode matar o relógio
            log.exception("Falha numa volta do relógio; tento de novo no próximo minuto")


def iniciar_relogio() -> None:
    """Chamado quando a API liga. Desligado com LEMBRETES_ATIVOS=0 (e nos testes)."""
    if not config.LEMBRETES_ATIVOS:
        return
    _parar.clear()
    threading.Thread(target=_rodar_em_loop, name="lembretes", daemon=True).start()


def parar_relogio() -> None:
    _parar.set()


if __name__ == "__main__":
    from app.database import SessionLocal

    with SessionLocal() as sessao:
        rodar_uma_vez(sessao)
    print("Prazos e lembretes em dia.")
