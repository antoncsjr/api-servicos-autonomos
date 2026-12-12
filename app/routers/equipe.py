"""
Área da EQUIPE do Home In Work: resolver disputas sem acordo.

Quando o cliente contesta, o pagamento fica retido e os dois tentam se acertar
pelo chat (o cliente pode retirar a contestação; o prestador pode devolver o
dinheiro). Se ninguém ceder, o pedido ficaria parado para sempre. Aqui a equipe:

- GET  /admin/disputas                       -> a fila: as mais antigas primeiro
- GET  /admin/disputas/{id}                  -> tudo para julgar: linha do tempo,
                                                motivo, resposta, fotos e chat
- GET  /admin/disputas/{id}/fotos/{foto_id}  -> uma foto-prova (privada)
- POST /admin/disputas/{id}/decidir          -> "liberar" ou "devolver", com justificativa
- PUT  /admin/usuarios/{id}/verificacao       -> dá ou tira o selo de perfil verificado
- GET  /admin/chargebacks                    -> pagamentos no cartão contestados no banco
- POST /admin/chargebacks/{pagamento_id}     -> registra o andamento (em disputa, revertido, perdido)

Só quem tem eh_admin = True entra (veja get_admin). E ninguém julga a própria
causa: um administrador que é cliente ou prestador do pedido não pode decidir.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import arquivos, models, notificacoes, schemas
from app.database import get_db
from app.dependencias import get_admin
from app.pagamentos import aplicar_chargeback, sincronizar_pagamentos
from app.routers.pedidos import concluir_prazos_vencidos
from app.security import agora_utc

router = APIRouter(prefix="/admin", tags=["Equipe: disputas"])


def buscar_disputa(pedido_id: int, db: Session) -> models.Pedido:
    """Pedido EM DISPUTA. Qualquer outro (ou inexistente) dá 404: não há o que julgar."""
    pedido = db.get(models.Pedido, pedido_id)
    if pedido is None or pedido.status != models.StatusPedido.EM_DISPUTA:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Disputa não encontrada")
    return pedido


def resposta_da_equipe(pedido: models.Pedido) -> schemas.PedidoResposta:
    """
    O pedido como a equipe vê. O código de início NUNCA sai daqui: ele é a prova
    de que o prestador esteve no local, e só o cliente pode conhecê-lo.
    """
    resposta = schemas.PedidoResposta.model_validate(pedido)
    resposta.codigo_inicio = None
    return resposta


@router.get("/disputas", response_model=list[schemas.DisputaResumo])
def fila_de_disputas(admin: models.Usuario = Depends(get_admin), db: Session = Depends(get_db)):
    """As mais antigas primeiro: quem espera há mais tempo é atendido antes."""
    concluir_prazos_vencidos(db)
    pedidos = db.scalars(
        select(models.Pedido)
        .where(models.Pedido.status == models.StatusPedido.EM_DISPUTA)
        .order_by(models.Pedido.contestado_em, models.Pedido.id)
    ).all()
    return [
        schemas.DisputaResumo(
            pedido_id=p.id,
            servico=p.servico.titulo,
            cliente=p.cliente.nome,
            prestador=p.prestador.nome,
            valor=p.preco_no_pedido,
            contestado_em=p.contestado_em,
            prestador_respondeu=p.respondido_em is not None,
        )
        for p in pedidos
    ]


@router.get("/disputas/{pedido_id}", response_model=schemas.DisputaDetalhe)
def detalhe_da_disputa(pedido_id: int, admin: models.Usuario = Depends(get_admin), db: Session = Depends(get_db)):
    pedido = buscar_disputa(pedido_id, db)
    fotos = [
        schemas.FotoContestacaoResposta(
            id=f.id, lado=f.lado, enviada_em=f.enviada_em,
            url=f"/admin/disputas/{pedido.id}/fotos/{f.id}",  # a rota da equipe, não a dos participantes
        )
        for f in pedido.fotos_contestacao
    ]
    mensagens = db.scalars(
        select(models.Mensagem).where(models.Mensagem.pedido_id == pedido.id).order_by(models.Mensagem.id)
    ).all()
    return schemas.DisputaDetalhe(
        pedido=resposta_da_equipe(pedido),
        fotos=fotos,
        mensagens=[
            schemas.MensagemResposta.model_validate(m).model_copy(
                update={"foto_url": f"/admin/disputas/{pedido.id}/mensagens/{m.id}/foto" if m.foto else None},
            )
            for m in mensagens
        ],
    )


@router.get("/disputas/{pedido_id}/mensagens/{mensagem_id}/foto", response_class=Response)
def foto_do_chat_da_disputa(
    pedido_id: int, mensagem_id: int, admin: models.Usuario = Depends(get_admin), db: Session = Depends(get_db),
):
    """Uma foto do chat, para a equipe analisar a disputa (mesmas regras das fotos-prova)."""
    pedido = buscar_disputa(pedido_id, db)
    mensagem = db.get(models.Mensagem, mensagem_id)
    if mensagem is None or mensagem.pedido_id != pedido.id or not mensagem.foto:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto não encontrada")
    return arquivos.entregar_foto("privado", mensagem.foto, cache="private, no-store")


@router.get("/disputas/{pedido_id}/fotos/{foto_id}", response_class=Response)
def foto_da_disputa(
    pedido_id: int, foto_id: int, admin: models.Usuario = Depends(get_admin), db: Session = Depends(get_db),
):
    pedido = buscar_disputa(pedido_id, db)
    foto = db.get(models.FotoContestacao, foto_id)
    if foto is None or foto.pedido_id != pedido.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto não encontrada")
    # "no-store": computador da equipe pode ser compartilhado; nada fica guardado
    return arquivos.entregar_foto("privado", foto.arquivo, cache="private, no-store")


@router.post("/disputas/{pedido_id}/decidir", response_model=schemas.PedidoResposta)
def decidir_disputa(
    pedido_id: int,
    dados: schemas.DecisaoDisputa,
    admin: models.Usuario = Depends(get_admin),
    db: Session = Depends(get_db),
):
    """
    "liberar"  -> o pedido vira CONCLUÍDO e o pagamento vai para o prestador.
    "devolver" -> o pedido vira CANCELADO e o dinheiro volta para o cliente.

    Quem move o dinheiro continua sendo sincronizar_pagamentos (o mesmo caminho
    de sempre): a equipe decide o STATUS do pedido, e o dinheiro segue o status.
    """
    concluir_prazos_vencidos(db)
    pedido = buscar_disputa(pedido_id, db)
    if admin.id in (pedido.cliente_id, pedido.prestador_id):
        # Conflito de interesses: ninguém julga a própria causa
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Você participa deste pedido: outra pessoa da equipe precisa decidir")

    agora = agora_utc()
    if dados.decisao == "liberar":
        pedido.status = models.StatusPedido.CONCLUIDO
        pedido.concluido_em = agora
    else:
        pedido.status = models.StatusPedido.CANCELADO
    pedido.decisao_disputa = dados.decisao
    pedido.justificativa_decisao = dados.justificativa
    pedido.decidido_em = agora
    pedido.decidido_por_id = admin.id
    db.commit()
    sincronizar_pagamentos(db)  # libera ou devolve, de acordo com o novo status
    db.refresh(pedido)

    # Os DOIS lados são avisados. O texto do push é curto; a justificativa
    # completa aparece dentro do app, no pedido.
    servico = pedido.servico.titulo
    if dados.decisao == "liberar":
        textos = {
            pedido.cliente: f"Analisamos \"{servico}\": o pagamento foi liberado ao profissional. Veja o motivo no app.",
            pedido.prestador: f"Analisamos \"{servico}\": o pagamento foi liberado para você. Veja o motivo no app.",
        }
    else:
        textos = {
            pedido.cliente: f"Analisamos \"{servico}\": o seu pagamento será devolvido. Veja o motivo no app.",
            pedido.prestador: f"Analisamos \"{servico}\": o pagamento foi devolvido ao cliente. Veja o motivo no app.",
        }
    for pessoa, texto in textos.items():
        notificacoes.avisar(db, pessoa, "disputa_decidida", "Disputa resolvida", texto, pedido)
    return resposta_da_equipe(pedido)


# ---------- Selo de perfil verificado ----------
# A equipe confere a identidade do profissional POR FORA do app (ex.: documento
# com foto numa chamada de vídeo) e marca aqui. O app não recebe documentos:
# guardar RG/CPF de todo mundo seria um risco grande (LGPD, art. 6º, III).
@router.put(
    "/usuarios/{usuario_id}/verificacao", response_model=schemas.VerificacaoResposta,
    tags=["Equipe: perfil verificado"],
)
def marcar_verificacao(
    usuario_id: int,
    dados: schemas.Verificacao,
    admin: models.Usuario = Depends(get_admin),
    db: Session = Depends(get_db),
):
    pessoa = db.get(models.Usuario, usuario_id)
    if pessoa is None or pessoa.anonimizado_em is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pessoa não encontrada")
    # Ninguém dá selo para si mesmo (o mesmo cuidado das disputas e denúncias)
    if pessoa.id == admin.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Outra pessoa da equipe precisa verificar o seu perfil")

    ja_era = pessoa.verificado
    if dados.verificado and not ja_era:
        pessoa.verificado_em = agora_utc()
        pessoa.verificado_por_id = admin.id
    elif not dados.verificado:
        pessoa.verificado_em = None
        pessoa.verificado_por_id = None
    db.commit()

    if dados.verificado and not ja_era:
        notificacoes.avisar(
            db, pessoa, "perfil_verificado", "Seu perfil foi verificado",
            "A equipe conferiu seus dados. Agora seu perfil mostra o selo de verificado.",
        )
    return schemas.VerificacaoResposta(
        usuario_id=pessoa.id, nome=pessoa.nome, verificado=pessoa.verificado, verificado_em=pessoa.verificado_em,
    )


# ---------------------------------------------------------------------------
# Chargeback: o cliente contestou a compra no banco do cartão
# ---------------------------------------------------------------------------
def resumo_do_chargeback(pagamento: models.Pagamento) -> schemas.ChargebackResumo:
    return schemas.ChargebackResumo(
        pagamento_id=pagamento.id, pedido_id=pagamento.pedido_id, valor=pagamento.valor,
        valor_prestador=pagamento.valor_prestador, status_pagamento=pagamento.status,
        chargeback_status=pagamento.chargeback_status, chargeback_em=pagamento.chargeback_em,
        servico=pagamento.pedido.servico.titulo,
    )


@router.get("/chargebacks", response_model=list[schemas.ChargebackResumo])
def fila_de_chargebacks(admin: models.Usuario = Depends(get_admin), db: Session = Depends(get_db)):
    """
    Os casos ainda abertos primeiro (os mais antigos no topo). Para cada um, a equipe
    manda as provas ao Asaas: código de início, confirmação, chat e fotos do pedido
    (o histórico do pedido fica no app; a defesa é enviada pelo painel do Asaas).
    """
    casos = db.scalars(
        select(models.Pagamento).where(models.Pagamento.chargeback_status.is_not(None))
        .order_by(models.Pagamento.chargeback_em)
    ).all()
    abertos = [c for c in casos if c.chargeback_status in ("aberto", "em_disputa")]
    fechados = [c for c in casos if c.chargeback_status not in ("aberto", "em_disputa")]
    return [resumo_do_chargeback(c) for c in abertos + fechados]


@router.post("/chargebacks/{pagamento_id}", response_model=schemas.ChargebackResumo)
def registrar_chargeback(
    pagamento_id: int,
    dados: schemas.ChargebackDecidir,
    admin: models.Usuario = Depends(get_admin),
    db: Session = Depends(get_db),
):
    """
    Registra o andamento que o Asaas informou. "perdido" é definitivo: se o dinheiro
    já tinha ido para o profissional, o valor é descontado dos próximos repasses dele.
    """
    pagamento = db.get(models.Pagamento, pagamento_id)
    if pagamento is None or pagamento.chargeback_status is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Chargeback não encontrado")
    if pagamento.chargeback_status == "perdido":
        raise HTTPException(status.HTTP_409_CONFLICT, "Este chargeback já foi encerrado como perdido")
    if admin.id in (pagamento.pedido.cliente_id, pagamento.pedido.prestador_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Você faz parte deste pedido: outra pessoa da equipe decide")
    aplicar_chargeback(db, pagamento, dados.situacao)
    # Revertido: o dinheiro volta a seguir o pedido (ex.: concluído -> repassa agora)
    sincronizar_pagamentos(db)
    db.refresh(pagamento)
    return resumo_do_chargeback(pagamento)
