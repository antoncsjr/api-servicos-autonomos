"""
Painel do profissional: os números do negócio dele numa tela só.

GET /me/painel -> ganhos dos últimos 6 meses, quanto tem a receber, pedidos
esperando resposta, nota e visitas no perfil.

Tudo é calculado na hora, a partir dos pedidos e pagamentos (nada novo é
guardado, então os números nunca ficam "desatualizados").
"""
from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual

router = APIRouter(tags=["Minha conta"])

MESES_NO_GRAFICO = 6


def primeiro_dia(ano: int, mes: int) -> datetime:
    return datetime(ano, mes, 1)


def mes_anterior(ano: int, mes: int) -> tuple[int, int]:
    return (ano - 1, 12) if mes == 1 else (ano, mes - 1)


def mes_seguinte(ano: int, mes: int) -> tuple[int, int]:
    return (ano + 1, 1) if mes == 12 else (ano, mes + 1)


def ganhos_por_mes(db: Session, prestador_id: int) -> list[schemas.ResumoDoMes]:
    """Os últimos 6 meses (usado no painel e na aba Ganhos)."""
    hoje = datetime.now()
    # Os 6 meses: começa 5 meses atrás e vai até o atual
    ano, mes = hoje.year, hoje.month
    for _ in range(MESES_NO_GRAFICO - 1):
        ano, mes = mes_anterior(ano, mes)
    meses = []
    for _ in range(MESES_NO_GRAFICO):
        inicio = primeiro_dia(ano, mes)
        fim = primeiro_dia(*mes_seguinte(ano, mes))
        # GANHO = o que ele recebe (sem a taxa) dos pedidos CONCLUÍDOS naquele mês
        ganhos, quantos = db.execute(
            select(func.coalesce(func.sum(models.Pedido.valor_prestador), 0), func.count(models.Pedido.id)).where(
                models.Pedido.prestador_id == prestador_id,
                models.Pedido.status == models.StatusPedido.CONCLUIDO,
                models.Pedido.concluido_em >= inicio,
                models.Pedido.concluido_em < fim,
            )
        ).one()
        meses.append(schemas.ResumoDoMes(mes=f"{ano}-{mes:02d}", ganhos=Decimal(ganhos), servicos_concluidos=quantos))
        ano, mes = mes_seguinte(ano, mes)
    return meses


@router.get("/me/painel", response_model=schemas.PainelPrestador)
def meu_painel(eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    meses = ganhos_por_mes(db, eu.id)

    # A RECEBER = já pago pelo cliente e guardado (retido) esperando a confirmação
    a_receber = db.scalar(
        select(func.coalesce(func.sum(models.Pagamento.valor_prestador), 0))
        .join(models.Pagamento.pedido)
        .where(models.Pedido.prestador_id == eu.id, models.Pagamento.status == models.StatusPagamento.RETIDO)
    )

    def contar(*condicoes) -> int:
        return db.scalar(select(func.count(models.Pedido.id)).where(models.Pedido.prestador_id == eu.id, *condicoes))

    sem_resposta = db.scalar(
        select(func.count(models.Avaliacao.id))
        .join(models.Avaliacao.pedido)
        .where(models.Pedido.prestador_id == eu.id, models.Avaliacao.resposta.is_(None))
    )
    visitas = db.scalar(
        select(func.coalesce(func.sum(models.VisitaPerfil.total), 0)).where(
            models.VisitaPerfil.prestador_id == eu.id,
            models.VisitaPerfil.dia > date.today() - timedelta(days=30),
        )
    )
    return schemas.PainelPrestador(
        meses=meses,
        a_receber=Decimal(a_receber),
        pedidos_esperando_resposta=contar(models.Pedido.status == models.StatusPedido.PENDENTE),
        servicos_em_andamento=contar(models.Pedido.status.in_([
            models.StatusPedido.ACEITO, models.StatusPedido.EM_ANDAMENTO, models.StatusPedido.AGUARDANDO_CONFIRMACAO,
        ])),
        media_avaliacoes=eu.media_avaliacoes,
        total_avaliacoes=eu.total_avaliacoes,
        avaliacoes_sem_resposta=sem_resposta,
        visitas_perfil_30_dias=visitas,
    )
