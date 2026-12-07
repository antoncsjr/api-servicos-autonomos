"""
Login: troca e-mail + senha por um token JWT.

Usamos o OAuth2PasswordRequestForm, que é o formato padrão (OAuth2) de login.
Por causa desse padrão, o campo se chama "username", mas nele vai o E-MAIL.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.security import criar_token_acesso, verificar_senha

router = APIRouter(prefix="/auth", tags=["Autenticação"])


@router.post("/login", response_model=schemas.Token)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    usuario = db.scalar(select(models.Usuario).where(models.Usuario.email == form.username))

    # Mesma mensagem para "e-mail não existe" e "senha errada": assim um invasor
    # não consegue descobrir quais e-mails estão cadastrados.
    if not usuario or not verificar_senha(form.password, usuario.senha_hash):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "E-mail ou senha incorretos",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return schemas.Token(access_token=criar_token_acesso(usuario.id))


@router.get("/me", response_model=schemas.UsuarioResposta)
def meus_dados(usuario: models.Usuario = Depends(get_usuario_atual)):
    """Devolve os dados de quem está logado. Ótimo para testar se o token funciona."""
    return usuario
