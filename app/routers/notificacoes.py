"""
Avisos (o "sininho" do app) e os celulares que recebem push.

- GET  /me/notificacoes              -> os avisos mais recentes (ou só os novos, com ?depois_de=)
- GET  /me/notificacoes/nao-lidas    -> quantos não lidos (o sininho) e de quais pedidos (aba Serviços)
- POST /me/notificacoes/lidas        -> marca como lidos (todos, ou só os de um pedido)
- PUT  /me/aparelhos                 -> registra este celular para receber push
- POST /me/aparelhos/remover         -> este celular para de receber (ao sair da conta)
- GET  /me/preferencias-de-avisos    -> quais avisos opcionais tocam no celular
- PUT  /me/preferencias-de-avisos    -> muda essa escolha

Os avisos em si são criados em app/notificacoes.py, quando algo acontece no pedido.
"""
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.security import agora_utc

router = APIRouter(prefix="/me", tags=["Notificações"])


@router.get("/notificacoes", response_model=list[schemas.NotificacaoResposta])
def meus_avisos(
    depois_de: int | None = Query(None, description="Só avisos com id maior que este (os novos)"),
    limite: int = Query(50, ge=1, le=100),
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Mais novos primeiro. Cada pessoa só vê os PRÓPRIOS avisos."""
    consulta = select(models.Notificacao).where(models.Notificacao.usuario_id == usuario.id)
    if depois_de is not None:
        consulta = consulta.where(models.Notificacao.id > depois_de)
    return db.scalars(consulta.order_by(models.Notificacao.id.desc()).limit(limite)).all()


@router.get("/notificacoes/nao-lidas", response_model=schemas.NotificacoesNaoLidas)
def quantos_nao_lidos(
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    total = db.scalar(
        select(func.count(models.Notificacao.id)).where(
            models.Notificacao.usuario_id == usuario.id,
            models.Notificacao.lida_em.is_(None),
        )
    )
    por_pedido = db.execute(
        select(models.Notificacao.pedido_id, func.count(models.Notificacao.id))
        .where(
            models.Notificacao.usuario_id == usuario.id,
            models.Notificacao.lida_em.is_(None),
            models.Notificacao.pedido_id.is_not(None),
            models.Notificacao.tipo != "mensagem",
        )
        .group_by(models.Notificacao.pedido_id)
        .order_by(models.Notificacao.pedido_id)
    ).all()
    return schemas.NotificacoesNaoLidas(
        total=total,
        por_pedido=[schemas.AvisosDoPedido(pedido_id=pid, quantidade=n) for pid, n in por_pedido],
    )


@router.post("/notificacoes/lidas", status_code=status.HTTP_204_NO_CONTENT)
def marcar_como_lidos(
    dados: schemas.MarcarNotificacoesLidas,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    comando = update(models.Notificacao).where(
        models.Notificacao.usuario_id == usuario.id,  # nunca mexe nos avisos de outra pessoa
        models.Notificacao.lida_em.is_(None),
    )
    if dados.pedido_id is not None:
        comando = comando.where(models.Notificacao.pedido_id == dados.pedido_id)
    db.execute(comando.values(lida_em=agora_utc()))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/aparelhos", status_code=status.HTTP_204_NO_CONTENT)
def registrar_aparelho(
    dados: schemas.AparelhoEntrada,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Pode chamar sempre que o app abrir (repetir não cria duplicado).
    Se o celular estava ligado a OUTRA conta (alguém saiu sem avisar a API e
    outra pessoa entrou), ele passa para a conta de agora: os avisos de uma
    pessoa nunca aparecem no celular de outra.
    """
    aparelho = db.scalar(select(models.AparelhoPush).where(models.AparelhoPush.token == dados.token))
    if aparelho is None:
        db.add(models.AparelhoPush(usuario_id=usuario.id, token=dados.token))
    else:
        aparelho.usuario_id = usuario.id
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/preferencias-de-avisos", response_model=schemas.PreferenciasDeAvisos)
def ver_preferencias(usuario: models.Usuario = Depends(get_usuario_atual)):
    return usuario


@router.put("/preferencias-de-avisos", response_model=schemas.PreferenciasDeAvisos)
def mudar_preferencias(
    dados: schemas.PreferenciasDeAvisos,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Só os opcionais (chat, lembretes, respostas às avaliações). Pedido,
    pagamento e segurança da conta não dá para desligar: são o que mantém o
    serviço e o dinheiro andando, e avisos de conta protegem contra invasão."""
    usuario.push_mensagens = dados.push_mensagens
    usuario.push_lembretes = dados.push_lembretes
    usuario.push_avaliacoes = dados.push_avaliacoes
    db.commit()
    return usuario


@router.post("/aparelhos/remover", status_code=status.HTTP_204_NO_CONTENT)
def remover_aparelho(
    dados: schemas.AparelhoEntrada,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """O app chama ao sair da conta: este celular para de receber os avisos dela."""
    db.execute(
        delete(models.AparelhoPush).where(
            models.AparelhoPush.token == dados.token,
            models.AparelhoPush.usuario_id == usuario.id,
        )
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
