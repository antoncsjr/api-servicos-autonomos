"""
Avaliações: depois que o pedido é concluído, o cliente dá uma nota de 1 a 5,
pode escrever um comentário e marcar até 3 pontos fortes do prestador.

E o contrário: o PROFISSIONAL dá uma nota ao cliente (só a nota). Quem vai
entrar na casa de alguém merece saber como foi para os colegas.

Regras de negócio:
  - Só o CLIENTE do pedido pode avaliar.
  - Só pedidos CONCLUÍDOS podem ser avaliados.
  - Cada pedido recebe no máximo UMA avaliação.
Ver as avaliações de um prestador é público (como no iFood).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, notificacoes, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.routers.pedidos import buscar_pedido_do_usuario, para_resposta
from app.routers.prestadores import buscar_prestador_publico, contar_pontos_fortes
from app.security import agora_utc

router = APIRouter(tags=["Avaliações"])


@router.post(
    "/pedidos/{pedido_id}/avaliacao",
    response_model=schemas.AvaliacaoResposta,
    status_code=status.HTTP_201_CREATED,
)
def avaliar_pedido(
    pedido_id: int,
    dados: schemas.AvaliacaoCriar,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    # Reaproveitamos a função dos pedidos: quem não participa recebe 404
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)

    if usuario.id != pedido.cliente_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Apenas o cliente do pedido pode avaliar")
    if pedido.status != models.StatusPedido.CONCLUIDO:
        raise HTTPException(status.HTTP_409_CONFLICT, "Só é possível avaliar pedidos concluídos")
    # Conferimos aqui para dar uma mensagem clara. O unique=True no banco é a
    # "segunda camada": garante a regra mesmo se esta checagem falhar um dia.
    if pedido.avaliacao is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este pedido já foi avaliado")

    avaliacao = models.Avaliacao(
        nota=dados.nota,
        comentario=dados.comentario,
        pedido_id=pedido.id,
        # Cada ponto forte vira uma linha na tabela avaliacao_pontos_fortes.
        # O SQLAlchemy grava tudo junto quando a avaliação for salva.
        pontos_fortes_registros=[
            models.AvaliacaoPontoForte(ponto_forte=ponto) for ponto in dados.pontos_fortes
        ],
    )
    db.add(avaliacao)
    db.commit()
    db.refresh(avaliacao)
    return avaliacao


@router.post("/pedidos/{pedido_id}/avaliacao-cliente", response_model=schemas.PedidoResposta)
def avaliar_cliente(
    pedido_id: int,
    dados: schemas.AvaliacaoClienteCriar,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """O profissional avalia o cliente: só pedido concluído, uma vez por pedido."""
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)
    if usuario.id != pedido.prestador_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Apenas o profissional do pedido avalia o cliente")
    if pedido.status != models.StatusPedido.CONCLUIDO:
        raise HTTPException(status.HTTP_409_CONFLICT, "Só é possível avaliar o cliente depois de concluído")
    if pedido.nota_cliente is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Você já avaliou este cliente neste pedido")
    pedido.nota_cliente = dados.nota
    pedido.cliente_avaliado_em = agora_utc()
    db.commit()
    db.refresh(pedido)
    # Sem aviso ao cliente, de propósito: a nota é para outros profissionais
    return para_resposta(pedido, usuario)


@router.get("/prestadores/{prestador_id}/avaliacoes", response_model=schemas.AvaliacoesDoPrestador)
def avaliacoes_do_prestador(prestador_id: int, db: Session = Depends(get_db)):
    # As duas funções abaixo ficam em prestadores.py, porque o perfil usa as mesmas
    prestador = buscar_prestador_publico(prestador_id, db)

    avaliacoes = db.scalars(
        select(models.Avaliacao)
        .join(models.Avaliacao.pedido)
        .where(models.Pedido.prestador_id == prestador_id)
        .order_by(models.Avaliacao.criado_em.desc(), models.Avaliacao.id.desc())
    ).all()

    return schemas.AvaliacoesDoPrestador(
        prestador_id=prestador.id,
        media=prestador.media_avaliacoes,
        total=prestador.total_avaliacoes,
        pontos_fortes=contar_pontos_fortes(prestador_id, db),
        avaliacoes=avaliacoes,
    )


@router.post("/avaliacoes/{avaliacao_id}/resposta", response_model=schemas.AvaliacaoResposta)
def responder_avaliacao(
    avaliacao_id: int,
    dados: schemas.RespostaAvaliacao,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O profissional responde PUBLICAMENTE uma avaliação que recebeu. Uma vez só:
    a resposta fica junto da avaliação, no perfil dele, para todos verem.
    (Como num comentário do Google: responder com educação conta pontos.)
    """
    avaliacao = db.get(models.Avaliacao, avaliacao_id)
    # Quem não é o profissional avaliado recebe 404: nem fica sabendo se existe
    if avaliacao is None or avaliacao.pedido.prestador_id != usuario.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Avaliação não encontrada")
    if avaliacao.resposta is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Você já respondeu esta avaliação")
    avaliacao.resposta = dados.texto
    avaliacao.respondida_em = agora_utc()
    db.commit()
    db.refresh(avaliacao)
    notificacoes.avisar(
        db, avaliacao.pedido.cliente, "avaliacao_respondida", "Sua avaliação foi respondida",
        f"{notificacoes.primeiro_nome(usuario)} respondeu a sua avaliação de \"{avaliacao.pedido.servico.titulo}\".",
        avaliacao.pedido,
    )
    return avaliacao
