"""
Chat do pedido: cliente e prestador conversam dentro do pedido.

- GET  /pedidos/{id}/mensagens          -> a conversa (ou só as novas, com ?depois_de=)
- POST /pedidos/{id}/mensagens          -> envia uma mensagem
- POST /pedidos/{id}/mensagens/foto     -> envia uma FOTO (com legenda opcional)
- GET  /pedidos/{id}/mensagens/{m}/foto -> a foto (exige login: é privada)
- POST /pedidos/{id}/mensagens/lidas    -> marca como lidas as mensagens da outra pessoa
- GET  /me/mensagens-nao-lidas          -> quantas mensagens não lidas (para as "bolinhas")

Como o app recebe mensagens novas? Ele pergunta de tempos em tempos
("polling"): a cada poucos segundos, com a conversa aberta, chama
GET ...?depois_de=<id da última que já tem>. Só vem o que é novo, então a
resposta é pequena. É o jeito mais simples e funciona bem para começar;
um chat em tempo real de verdade usaria WebSocket (fica para o futuro).
"""
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app import arquivos, models, notificacoes, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.routers.pedidos import buscar_pedido_do_usuario
from app.routers.seguranca import ha_bloqueio
from app.security import agora_utc

router = APIRouter(tags=["Chat do pedido"])

# Pedido recusado ou cancelado: não aconteceu, então a conversa fecha
# (dá para LER o histórico, mas não escrever). Concluído continua aberto:
# o cliente pode precisar falar de garantia, um ajuste, etc.
STATUS_CONVERSA_FECHADA = [models.StatusPedido.RECUSADO, models.StatusPedido.CANCELADO]


def pedido_onde_pode_escrever(pedido_id: int, usuario: models.Usuario, db: Session) -> models.Pedido:
    """As mesmas regras para mandar texto ou foto."""
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)
    if pedido.status in STATUS_CONVERSA_FECHADA:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Conversa encerrada: este pedido foi recusado ou cancelado.",
        )
    if ha_bloqueio(db, pedido.cliente_id, pedido.prestador_id):
        # Ler o histórico continua possível (é prova); escrever, não
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Não é possível enviar mensagens nesta conversa. Se precisar, cancele ou conteste o pedido pelo app.",
        )
    return pedido


@router.get("/pedidos/{pedido_id}/mensagens", response_model=list[schemas.MensagemResposta])
def ver_mensagens(
    pedido_id: int,
    depois_de: int | None = Query(None, description="Só mensagens com id maior que este (as novas)"),
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    # Mesma regra do pedido: quem não participa recebe 404
    buscar_pedido_do_usuario(pedido_id, usuario, db)

    consulta = select(models.Mensagem).where(models.Mensagem.pedido_id == pedido_id)
    if depois_de is not None:
        consulta = consulta.where(models.Mensagem.id > depois_de)
    # Ordem pelo id: é crescente e nunca empata (duas mensagens no mesmo segundo
    # teriam o mesmo enviada_em, mas ids diferentes)
    return db.scalars(consulta.order_by(models.Mensagem.id)).all()


@router.post(
    "/pedidos/{pedido_id}/mensagens",
    response_model=schemas.MensagemResposta,
    status_code=status.HTTP_201_CREATED,
)
def enviar_mensagem(
    pedido_id: int,
    dados: schemas.MensagemCriar,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    pedido = pedido_onde_pode_escrever(pedido_id, usuario, db)
    mensagem = models.Mensagem(pedido_id=pedido.id, autor_id=usuario.id, texto=dados.texto)
    db.add(mensagem)
    db.commit()
    db.refresh(mensagem)
    notificacoes.avisar_mensagem(db, pedido, usuario)
    return mensagem


@router.post(
    "/pedidos/{pedido_id}/mensagens/foto",
    response_model=schemas.MensagemResposta,
    status_code=status.HTTP_201_CREATED,
)
async def enviar_foto(
    pedido_id: int,
    foto: UploadFile = File(..., description="Imagem JPG, PNG ou WEBP de até 5 MB"),
    texto: str = Form("", max_length=schemas.LIMITE_MENSAGEM, description="Legenda (opcional)"),
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Ex.: o cliente mostra o vazamento ANTES do orçamento; o prestador mostra
    como ficou. A foto fica na pasta PRIVADA: só os dois do pedido veem.
    """
    pedido = pedido_onde_pode_escrever(pedido_id, usuario, db)
    conteudo, extensao = await arquivos.ler_imagem(foto)
    mensagem = models.Mensagem(
        pedido_id=pedido.id, autor_id=usuario.id, texto=texto.strip(),
        foto=arquivos.salvar_imagem_privada(conteudo, extensao),
    )
    db.add(mensagem)
    db.commit()
    db.refresh(mensagem)
    notificacoes.avisar_mensagem(db, pedido, usuario)
    return mensagem


@router.get("/pedidos/{pedido_id}/mensagens/{mensagem_id}/foto", response_class=FileResponse)
def ver_foto(
    pedido_id: int,
    mensagem_id: int,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)  # quem não participa: 404
    mensagem = db.get(models.Mensagem, mensagem_id)
    if mensagem is None or mensagem.pedido_id != pedido.id or not mensagem.foto:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto não encontrada")
    caminho = arquivos.caminho_privado(mensagem.foto)
    if not caminho.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto não encontrada")
    return FileResponse(caminho, headers={"Cache-Control": "private, max-age=3600"})


@router.post("/pedidos/{pedido_id}/mensagens/lidas", status_code=status.HTTP_204_NO_CONTENT)
def marcar_como_lidas(
    pedido_id: int,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O app chama ao abrir a conversa. Por que uma rota separada, e não marcar
    dentro do GET? Por regra, GET só LÊ e nunca muda nada: assim ele pode ser
    repetido à vontade (o polling faz isso o tempo todo) sem efeitos escondidos.
    """
    buscar_pedido_do_usuario(pedido_id, usuario, db)
    # UPDATE direto no banco: marca todas de uma vez, sem carregar uma por uma.
    # Só as da OUTRA pessoa: as minhas eu já "li" quando escrevi.
    db.execute(
        update(models.Mensagem)
        .where(
            models.Mensagem.pedido_id == pedido_id,
            models.Mensagem.autor_id != usuario.id,
            models.Mensagem.lida_em.is_(None),
        )
        .values(lida_em=agora_utc())
    )
    # Leu a conversa: o aviso "Nova mensagem" deste pedido também está lido
    # (e a próxima mensagem volta a gerar aviso)
    db.execute(
        update(models.Notificacao)
        .where(
            models.Notificacao.usuario_id == usuario.id,
            models.Notificacao.pedido_id == pedido_id,
            models.Notificacao.tipo == "mensagem",
            models.Notificacao.lida_em.is_(None),
        )
        .values(lida_em=agora_utc())
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me/mensagens-nao-lidas", response_model=schemas.MensagensNaoLidas)
def mensagens_nao_lidas(
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Mensagens que OUTRAS pessoas me mandaram e eu ainda não li, contadas por
    pedido com GROUP BY (uma linha por pedido, com a quantidade).
    """
    quantidade = func.count(models.Mensagem.id).label("quantidade")
    linhas = db.execute(
        select(models.Mensagem.pedido_id, quantidade)
        .join(models.Mensagem.pedido)
        .where(
            or_(models.Pedido.cliente_id == usuario.id, models.Pedido.prestador_id == usuario.id),
            models.Mensagem.autor_id != usuario.id,
            models.Mensagem.lida_em.is_(None),
        )
        .group_by(models.Mensagem.pedido_id)
        .order_by(models.Mensagem.pedido_id)
    ).all()
    por_pedido = [schemas.NaoLidasDoPedido(pedido_id=p, quantidade=q) for p, q in linhas]
    return schemas.MensagensNaoLidas(total=sum(item.quantidade for item in por_pedido), por_pedido=por_pedido)
