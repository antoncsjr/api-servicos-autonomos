"""
Endpoints de pedidos: o cliente solicita um serviço e o prestador responde.

Todas as rotas exigem login. Cada pessoa só enxerga os pedidos em que
ela participa (como cliente ou como prestador).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.dependencias import get_cliente_atual, get_usuario_atual
from app.regras_pedido import SemPermissao, TransicaoInvalida, validar_transicao

router = APIRouter(prefix="/pedidos", tags=["Pedidos"])


def buscar_pedido_do_usuario(pedido_id: int, usuario: models.Usuario, db: Session) -> models.Pedido:
    """
    Busca o pedido, mas só se o usuário participar dele.
    Se não participar, respondemos 404 (e não 403) de propósito: assim ninguém
    consegue nem descobrir se o pedido de número X existe.
    """
    pedido = db.get(models.Pedido, pedido_id)
    if not pedido or usuario.id not in (pedido.cliente_id, pedido.prestador_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido não encontrado")
    return pedido


@router.post("", response_model=schemas.PedidoResposta, status_code=status.HTTP_201_CREATED)
def criar_pedido(
    dados: schemas.PedidoCriar,
    cliente: models.Usuario = Depends(get_cliente_atual),
    db: Session = Depends(get_db),
):
    servico = db.get(models.Servico, dados.servico_id)
    if not servico:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serviço não encontrado")

    pedido = models.Pedido(
        **dados.model_dump(),
        cliente_id=cliente.id,
        prestador_id=servico.prestador_id,
        preco_no_pedido=servico.preco,  # congela o preço atual
        status=models.StatusPedido.PENDENTE,
    )
    db.add(pedido)
    db.commit()
    db.refresh(pedido)
    return pedido


@router.get("", response_model=list[schemas.PedidoResposta])
def listar_meus_pedidos(
    status_pedido: models.StatusPedido | None = None,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Cliente: vê os pedidos que FEZ. Prestador: vê os pedidos que RECEBEU.
    Filtro opcional por status: /pedidos?status_pedido=pendente
    """
    consulta = select(models.Pedido).where(
        or_(models.Pedido.cliente_id == usuario.id, models.Pedido.prestador_id == usuario.id)
    )
    if status_pedido:
        consulta = consulta.where(models.Pedido.status == status_pedido)
    return db.scalars(consulta.order_by(models.Pedido.criado_em.desc())).all()


@router.get("/{pedido_id}", response_model=schemas.PedidoResposta)
def ver_pedido(
    pedido_id: int,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    return buscar_pedido_do_usuario(pedido_id, usuario, db)


@router.patch("/{pedido_id}/status", response_model=schemas.PedidoResposta)
def mudar_status(
    pedido_id: int,
    dados: schemas.PedidoMudarStatus,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Aceitar, recusar, iniciar, concluir ou cancelar um pedido.
    As regras de quem pode o quê estão em app/regras_pedido.py.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)

    # Traduzimos as exceções da regra de negócio para respostas HTTP
    try:
        validar_transicao(pedido.status, dados.status, usuario.tipo)
    except TransicaoInvalida as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro))
    except SemPermissao as erro:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(erro))

    pedido.status = dados.status
    db.commit()
    db.refresh(pedido)
    return pedido
