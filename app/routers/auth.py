"""
Autenticação: login, renovação do acesso (refresh) e logout.

Como o app de celular usa:
  1. Login (e-mail + senha) -> recebe access_token (30 min) + refresh_token (30 dias).
  2. Usa o access_token em todas as requisições.
  3. Quando o access_token vence, chama /auth/refresh com o refresh_token e recebe
     um PAR NOVO. O usuário nem percebe e continua logado.
  4. No "Sair" do app, chama /auth/logout para cancelar o refresh_token.

ROTAÇÃO: cada refresh_token só pode ser usado UMA vez. Ao usar, ele é cancelado
e um novo é entregue. Se um token já usado aparecer de novo, é sinal de que foi
ROUBADO (o dono legítimo e o ladrão estão usando a mesma cópia). Nesse caso
cancelamos TODAS as sessões do usuário, por segurança.

Usamos o OAuth2PasswordRequestForm no login, que é o formato padrão (OAuth2).
Por causa desse padrão, o campo se chama "username", mas nele vai o E-MAIL.
"""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import config, models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.security import (
    agora_utc, criar_token_acesso, gerar_refresh_token, hash_refresh_token, verificar_senha,
)

router = APIRouter(prefix="/auth", tags=["Autenticação"])

ERRO_REFRESH = HTTPException(
    status.HTTP_401_UNAUTHORIZED,
    "Sessão inválida ou expirada. Faça login novamente.",
    headers={"WWW-Authenticate": "Bearer"},
)


def emitir_tokens(usuario_id: int, db: Session) -> schemas.Token:
    """Cria um par novo (access + refresh) e guarda o hash do refresh no banco."""
    refresh_token = gerar_refresh_token()
    db.add(models.RefreshToken(
        usuario_id=usuario_id,
        token_hash=hash_refresh_token(refresh_token),
        expira_em=agora_utc() + timedelta(days=config.DIAS_EXPIRACAO_REFRESH),
    ))
    db.commit()
    return schemas.Token(
        access_token=criar_token_acesso(usuario_id),
        refresh_token=refresh_token,  # o texto puro só sai aqui, uma única vez
        expires_in=config.MINUTOS_EXPIRACAO_TOKEN * 60,
    )


def revogar_todas_as_sessoes(usuario_id: int, db: Session) -> None:
    db.execute(
        update(models.RefreshToken)
        .where(models.RefreshToken.usuario_id == usuario_id, models.RefreshToken.revogado_em.is_(None))
        .values(revogado_em=agora_utc())
    )
    db.commit()


@router.post("/login", response_model=schemas.Token)
def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    usuario = db.scalar(select(models.Usuario).where(models.Usuario.email == form.username))

    # Mesma mensagem para "e-mail não existe" e "senha errada": assim um invasor
    # não consegue descobrir quais e-mails estão cadastrados.
    if not usuario or not verificar_senha(form.password, usuario.senha_hash):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "E-mail ou senha incorretos",
            headers={"WWW-Authenticate": "Bearer"},
        )

    request.state.usuario_id = usuario.id  # para o registro de acesso
    return emitir_tokens(usuario.id, db)


@router.post("/refresh", response_model=schemas.Token)
def renovar_acesso(dados: schemas.RefreshTokenEntrada, db: Session = Depends(get_db)):
    """Troca um refresh_token válido por um par novo. O refresh_token usado deixa de valer."""
    registro = db.scalar(
        select(models.RefreshToken).where(
            models.RefreshToken.token_hash == hash_refresh_token(dados.refresh_token)
        )
    )
    if registro is None:
        raise ERRO_REFRESH

    if registro.revogado_em is not None:
        # Token JÁ USADO (ou de logout) sendo reaproveitado: possível roubo!
        revogar_todas_as_sessoes(registro.usuario_id, db)
        raise ERRO_REFRESH

    if registro.expira_em <= agora_utc():
        raise ERRO_REFRESH

    registro.revogado_em = agora_utc()  # rotação: este não vale mais
    return emitir_tokens(registro.usuario_id, db)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(dados: schemas.RefreshTokenEntrada, db: Session = Depends(get_db)):
    """
    Cancela o refresh_token deste aparelho. Responde 204 (sucesso, sem conteúdo)
    mesmo se o token não existir: sair duas vezes não é erro.
    """
    registro = db.scalar(
        select(models.RefreshToken).where(
            models.RefreshToken.token_hash == hash_refresh_token(dados.refresh_token)
        )
    )
    if registro and registro.revogado_em is None:
        registro.revogado_em = agora_utc()
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=schemas.UsuarioResposta)
def meus_dados(usuario: models.Usuario = Depends(get_usuario_atual)):
    """Devolve os dados de quem está logado. Ótimo para testar se o token funciona."""
    return usuario
