"""
E-mail da conta: confirmar que ele é seu e trocar por outro.

POR QUE ISSO É SEGURANÇA (e não só "capricho")?
O e-mail é a CHAVE MESTRA da conta: é para ele que vai o código do "esqueci
minha senha". Antes, dava para trocar o e-mail só com o celular desbloqueado
(sem senha e sem código). Quem pegasse o celular de alguém por 1 minuto
trocava o e-mail para o dele, pedia "esqueci a senha" e ficava com a conta.

Agora, para trocar:
  1. POST /me/email/trocar     -> pede a SENHA ATUAL e o e-mail novo; um código
                                  de 6 números vai para o e-mail NOVO.
  2. POST /me/email/confirmar  -> com o código, o e-mail novo passa a valer, e o
                                  e-mail ANTIGO recebe um aviso ("não foi você?").

E no cadastro: o código vai para o e-mail informado; confirmando, a conta fica
com "email_confirmado". Prova que ninguém se cadastrou com o e-mail de outra pessoa.
"""
import hmac
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import config, limite, models, notificacoes, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.email import enviar_email
from app.security import agora_utc, verificar_senha

router = APIRouter(prefix="/me/email", tags=["E-mail da conta"])

ERRO_CODIGO = HTTPException(status.HTTP_400_BAD_REQUEST, "Código inválido ou expirado. Peça um novo.")


def _hash(usuario_id: int, email: str, codigo: str) -> str:
    # O e-mail entra na receita: o código mandado para um endereço não serve para outro
    texto = f"email:{usuario_id}:{email}:{codigo}"
    return hmac.new(config.SECRET_KEY.encode(), texto.encode(), "sha256").hexdigest()


def mandar_codigo(db: Session, usuario: models.Usuario, email: str, assunto: str, motivo: str) -> None:
    """Cancela os códigos anteriores, cria um novo e manda para `email`."""
    db.execute(
        update(models.CodigoEmail)
        .where(models.CodigoEmail.usuario_id == usuario.id, models.CodigoEmail.usado_em.is_(None))
        .values(usado_em=agora_utc())
    )
    codigo = f"{secrets.randbelow(1_000_000):06d}"
    db.add(models.CodigoEmail(
        usuario_id=usuario.id,
        email=email,
        codigo_hash=_hash(usuario.id, email, codigo),
        expira_em=agora_utc() + timedelta(minutes=config.MINUTOS_VALIDADE_CODIGO_EMAIL),
    ))
    db.commit()
    enviar_email(
        email,
        assunto,
        f"Olá, {notificacoes.primeiro_nome(usuario)}!\n\n"
        f"{motivo}\n\nSeu código é: {codigo}\n\n"
        f"Ele vale por {config.MINUTOS_VALIDADE_CODIGO_EMAIL} minutos. "
        "Se não foi você que pediu, ignore este e-mail.",
    )


def mandar_confirmacao_do_cadastro(db: Session, usuario: models.Usuario) -> None:
    mandar_codigo(
        db, usuario, usuario.email, "Confirme seu e-mail no Home In Work",
        "Para confirmar que este e-mail é seu, digite o código abaixo no app.",
    )


@router.post("/reenviar-confirmacao", status_code=status.HTTP_202_ACCEPTED)
def reenviar_confirmacao(usuario: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    """Não chegou o código do cadastro? Manda outro (com limite por hora)."""
    if usuario.email_confirmado_em is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Seu e-mail já está confirmado")
    limite.consumir("codigo-email-envio", str(usuario.id), limite.CODIGO_EMAIL_ENVIO_POR_USUARIO)
    mandar_confirmacao_do_cadastro(db, usuario)
    return {"mensagem": "Enviamos um código novo para o seu e-mail."}


@router.post("/trocar", status_code=status.HTTP_202_ACCEPTED)
def pedir_troca_de_email(
    dados: schemas.TrocaEmail,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Passo 1: confere a senha e manda o código para o e-mail NOVO (o atual ainda vale)."""
    limite.verificar("troca-email-senha", str(usuario.id), limite.TROCA_EMAIL_SENHA_POR_USUARIO)
    if not verificar_senha(dados.senha_atual, usuario.senha_hash):
        # Conta os erros: senão, quem pegou o celular podia ficar chutando a senha aqui
        limite.registrar("troca-email-senha", str(usuario.id), limite.TROCA_EMAIL_SENHA_POR_USUARIO)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Senha atual incorreta")
    if dados.email_novo == usuario.email:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Este já é o seu e-mail")
    if db.scalar(select(models.Usuario.id).where(models.Usuario.email == dados.email_novo)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Este e-mail já está cadastrado")
    limite.consumir("codigo-email-envio", str(usuario.id), limite.CODIGO_EMAIL_ENVIO_POR_USUARIO)
    mandar_codigo(
        db, usuario, dados.email_novo, "Confirme seu novo e-mail no Home In Work",
        "Você pediu para usar este e-mail na sua conta. Para confirmar, digite o código abaixo no app.",
    )
    return {"mensagem": "Enviamos um código para o novo e-mail. Ele só passa a valer depois do código."}


@router.post("/confirmar", response_model=schemas.UsuarioResposta)
def confirmar_email(
    dados: schemas.ConfirmarEmail,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Passo 2 (ou confirmação do cadastro): confere o código."""
    chave = str(usuario.id)
    limite.verificar("codigo-email", chave, limite.CODIGO_EMAIL_POR_USUARIO)
    pedido = db.scalar(
        select(models.CodigoEmail)
        .where(
            models.CodigoEmail.usuario_id == usuario.id,
            models.CodigoEmail.usado_em.is_(None),
            models.CodigoEmail.expira_em > agora_utc(),
        )
        .order_by(models.CodigoEmail.id.desc())
        .limit(1)
    )
    if pedido is None:
        limite.registrar("codigo-email", chave, limite.CODIGO_EMAIL_POR_USUARIO)
        raise ERRO_CODIGO
    if not hmac.compare_digest(pedido.codigo_hash, _hash(usuario.id, pedido.email, dados.codigo)):
        limite.registrar("codigo-email", chave, limite.CODIGO_EMAIL_POR_USUARIO)
        pedido.tentativas += 1
        if pedido.tentativas >= config.TENTATIVAS_CODIGO_SENHA:
            pedido.usado_em = agora_utc()  # chutes demais: este código morre
        db.commit()
        raise ERRO_CODIGO

    pedido.usado_em = agora_utc()
    email_antigo = usuario.email
    eh_troca = pedido.email != email_antigo
    if eh_troca:
        # Alguém pode ter se cadastrado com esse e-mail enquanto o código viajava
        if db.scalar(select(models.Usuario.id).where(models.Usuario.email == pedido.email)):
            db.commit()
            raise HTTPException(status.HTTP_409_CONFLICT, "Este e-mail já está cadastrado")
        usuario.email = pedido.email
    usuario.email_confirmado_em = agora_utc()
    db.commit()
    limite.zerar("codigo-email", chave)

    if eh_troca:
        # O AVISO vai para o e-mail ANTIGO: se foi um invasor, o dono fica sabendo.
        # Não escrevemos o e-mail novo aqui (dado pessoal, e ajudaria um golpista).
        enviar_email(
            email_antigo,
            "O e-mail da sua conta foi alterado",
            f"Olá, {notificacoes.primeiro_nome(usuario)}!\n\n"
            "O e-mail de acesso da sua conta no Home In Work acabou de ser trocado.\n"
            "Se foi você, está tudo certo. Se NÃO foi, fale com a gente agora mesmo "
            f"respondendo para {config.CONTATO_ENCARREGADO}.",
        )
        notificacoes.avisar(
            db, usuario, "email_alterado", "Seu e-mail de acesso mudou",
            "Se não foi você, fale com a gente pelo app agora mesmo.",
        )
        db.commit()
    db.refresh(usuario)
    return usuario
