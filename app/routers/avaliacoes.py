"""
Avaliações: depois que o pedido é concluído, o cliente dá uma nota de 1 a 5,
pode escrever um comentário e marcar até 3 pontos fortes do prestador.

Regras de negócio:
  - Só o CLIENTE do pedido pode avaliar.
  - Só pedidos CONCLUÍDOS podem ser avaliados.
  - Cada pedido recebe no máximo UMA avaliação.
Ver as avaliações de um prestador é público (como no iFood).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.routers.pedidos import buscar_pedido_do_usuario
from app.routers.prestadores import buscar_prestador_publico, contar_pontos_fortes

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
