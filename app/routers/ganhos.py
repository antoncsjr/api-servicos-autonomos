"""
Ganhos do profissional e a conta de recebimento dele.

- GET  /me/ganhos             -> a receber, recebido no mês, últimos 6 meses e cada serviço pago
- POST /me/conta-recebimento  -> abre a conta de recebimento (subconta no Asaas)

Como o dinheiro chega: o cliente paga (fica RETIDO na conta do Home In Work), o
serviço é confirmado e a parte do profissional é REPASSADA para a conta de
recebimento dele (veja app/pagamentos.py). O app não tem saldo nem saque: o
profissional vê o dinheiro e transfere para o banco pelo próprio Asaas.
"""
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.pagamentos import ErroProvedor, atualizar_repasses_pendentes, provedor_atual
from app.routers.painel import ganhos_por_mes
from app.security import verificar_senha

router = APIRouter(tags=["Ganhos"])

REPASSES_NA_LISTA = 50
SITUACAO_DO_REPASSE = {
    models.StatusRepasse.ENVIANDO: "enviando",
    models.StatusRepasse.FEITO: "recebido",
    models.StatusRepasse.FALHOU: "falhou",
    models.StatusRepasse.VERIFICAR: "verificar",
}


def conta_recebimento_de(usuario: models.Usuario) -> schemas.ContaRecebimentoResposta:
    return schemas.ContaRecebimentoResposta(
        situacao=usuario.recebimento_situacao or "nao_cadastrada",
        exigida=provedor_atual().exige_conta_recebimento,
    )


def para_repasse_resposta(pagamento: models.Pagamento) -> schemas.RepasseResposta:
    pedido = pagamento.pedido
    if pagamento.status == models.StatusPagamento.RETIDO:
        situacao = "a_receber"
    else:
        situacao = SITUACAO_DO_REPASSE.get(pagamento.repasse_status, "recebido")
    return schemas.RepasseResposta(
        pedido_id=pedido.id, servico=pedido.servico.titulo, data_servico=pedido.data_desejada,
        valor=pagamento.valor, valor_taxa=pagamento.valor_taxa, valor_prestador=pagamento.valor_prestador,
        situacao=situacao, recebido_em=pagamento.repassado_em,
    )


def repasses_de(db: Session, prestador_id: int, limite: int | None = REPASSES_NA_LISTA) -> list[models.Pagamento]:
    """Os pagamentos de serviços deste profissional que já entraram (retidos ou liberados)."""
    consulta = (
        select(models.Pagamento).join(models.Pagamento.pedido)
        .where(models.Pedido.prestador_id == prestador_id,
               models.Pagamento.status.in_([models.StatusPagamento.RETIDO, models.StatusPagamento.LIBERADO]))
        .order_by(models.Pagamento.pago_em.desc(), models.Pagamento.id.desc())
    )
    if limite:
        consulta = consulta.limit(limite)
    return list(db.scalars(consulta))


def _soma(db: Session, *condicoes) -> Decimal:
    return Decimal(db.scalar(
        select(func.coalesce(func.sum(models.Pagamento.valor_prestador), 0))
        .join(models.Pagamento.pedido).where(*condicoes)
    ) or 0)


@router.get("/me/ganhos", response_model=schemas.GanhosResposta)
def meus_ganhos(eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    # Transferência ainda "enviando"? Pergunta ao intermediador se já caiu
    atualizar_repasses_pendentes(db, eu.id)
    hoje = datetime.now()
    inicio_do_mes = datetime(hoje.year, hoje.month, 1)
    return schemas.GanhosResposta(
        a_receber=_soma(db, models.Pedido.prestador_id == eu.id,
                        models.Pagamento.status == models.StatusPagamento.RETIDO),
        recebido_no_mes=_soma(db, models.Pedido.prestador_id == eu.id,
                              models.Pagamento.repasse_status == models.StatusRepasse.FEITO,
                              models.Pagamento.repassado_em >= inicio_do_mes),
        meses=ganhos_por_mes(db, eu.id),
        repasses=[para_repasse_resposta(p) for p in repasses_de(db, eu.id)],
        conta_recebimento=conta_recebimento_de(eu),
    )


@router.post("/me/conta-recebimento", response_model=schemas.ContaRecebimentoResposta,
             status_code=status.HTTP_201_CREATED)
def abrir_conta_recebimento(
    dados: schemas.ContaRecebimentoCriar,
    eu: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Abre a conta de recebimento do profissional no intermediador.
    Pede a senha: é a conta para onde vai o dinheiro (quem pegasse o celular
    destravado não pode abrir uma conta em nome da pessoa).
    Uma por pessoa: trocar os dados depois é pelo próprio Asaas.
    """
    if not verificar_senha(dados.senha, eu.senha_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Senha incorreta")
    if eu.asaas_conta_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Você já tem uma conta de recebimento.")
    if not eu.telefone:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cadastre seu celular em Dados pessoais antes.")
    try:
        provedor_atual().criar_conta_recebimento(eu, dados)
    except ErroProvedor as erro:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"O intermediador recusou: {erro}")
    db.commit()
    return conta_recebimento_de(eu)
