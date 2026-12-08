"""
"Fale com a gente": a ponte entre as pessoas e a equipe do Home In Work.

- POST /suporte                        -> manda uma mensagem (com OU sem login)
- GET  /me/suporte                     -> as minhas mensagens e as respostas
- GET  /admin/suporte                  -> a fila da equipe (sem resposta primeiro)
- POST /admin/suporte/{id}/responder   -> a equipe responde

Por que aceitar SEM login? Os e-mails de segurança dizem "se não foi você, fale
com a gente". Quem teve a conta invadida (e a senha trocada) não consegue
entrar: sem esta porta aberta, ficaria sem ter a quem pedir ajuda. Nesse caso a
pessoa informa um e-mail e a resposta vai por e-mail. Para não virar porta de
spam, há limite de mensagens por IP.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import limite, models, notificacoes, schemas
from app.database import get_db
from app.dependencias import get_admin, get_usuario_atual, get_usuario_opcional
from app.email import enviar_email
from app.security import agora_utc

router = APIRouter(tags=["Fale com a gente"])


@router.post("/suporte", response_model=schemas.ChamadoResposta, status_code=status.HTTP_201_CREATED)
def falar_com_a_equipe(
    dados: schemas.ChamadoCriar,
    request: Request,
    eu: models.Usuario | None = Depends(get_usuario_opcional),
    db: Session = Depends(get_db),
):
    if eu is None:
        if not dados.email_contato:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe um e-mail para a equipe poder responder.",
            )
        limite.consumir("chamado_ip", limite.ip_de(request), limite.CHAMADO_POR_IP)
        # Sem login não dá para dizer "é sobre o meu pedido": não sabemos de quem é
        chamado = models.Chamado(
            email_contato=dados.email_contato, assunto=dados.assunto, mensagem=dados.mensagem,
        )
    else:
        limite.consumir("chamado", str(eu.id), limite.CHAMADO_POR_USUARIO)
        if dados.pedido_id is not None:
            pedido = db.get(models.Pedido, dados.pedido_id)
            if pedido is None or eu.id not in (pedido.cliente_id, pedido.prestador_id):
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido não encontrado")
        # Logado: a resposta chega no app. O e-mail digitado (se veio) não é guardado
        chamado = models.Chamado(
            usuario_id=eu.id, assunto=dados.assunto, mensagem=dados.mensagem, pedido_id=dados.pedido_id,
        )
    db.add(chamado)
    db.commit()
    db.refresh(chamado)
    return chamado


@router.get("/me/suporte", response_model=list[schemas.ChamadoResposta])
def minhas_mensagens(eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    return db.scalars(
        select(models.Chamado).where(models.Chamado.usuario_id == eu.id).order_by(models.Chamado.id.desc())
    ).all()


# ---------- Equipe ----------
@router.get("/admin/suporte", response_model=list[schemas.ChamadoParaEquipe])
def fila_de_mensagens(admin: models.Usuario = Depends(get_admin), db: Session = Depends(get_db)):
    """Sem resposta primeiro (as mais antigas antes); depois as já respondidas, recentes primeiro."""
    abertos = db.scalars(
        select(models.Chamado).where(models.Chamado.respondido_em.is_(None)).order_by(models.Chamado.id)
    ).all()
    respondidos = db.scalars(
        select(models.Chamado).where(models.Chamado.respondido_em.is_not(None))
        .order_by(models.Chamado.respondido_em.desc()).limit(50)
    ).all()
    return [*abertos, *respondidos]


@router.post("/admin/suporte/{chamado_id}/responder", response_model=schemas.ChamadoParaEquipe)
def responder(
    chamado_id: int,
    dados: schemas.ChamadoResponder,
    admin: models.Usuario = Depends(get_admin),
    db: Session = Depends(get_db),
):
    chamado = db.get(models.Chamado, chamado_id)
    if chamado is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mensagem não encontrada")
    if chamado.respondido_em is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta mensagem já foi respondida")
    chamado.resposta = dados.resposta.strip()
    chamado.respondido_em = agora_utc()
    chamado.respondido_por_id = admin.id
    db.commit()
    db.refresh(chamado)

    if chamado.usuario is not None:
        # O texto da resposta fica no app (o aviso aparece na tela bloqueada)
        notificacoes.avisar(
            db, chamado.usuario, "resposta_suporte", "A equipe respondeu",
            "Toque para ver a resposta da equipe do Home In Work.",
        )
    elif chamado.email_contato:
        enviar_email(
            chamado.email_contato, "Resposta da equipe do Home In Work",
            f"Olá!\n\nVocê escreveu:\n\"{chamado.mensagem}\"\n\nResposta da equipe:\n{chamado.resposta}\n",
        )
    return chamado
