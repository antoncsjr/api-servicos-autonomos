"""
Dependências de autenticação: "quem está fazendo esta requisição?"

No FastAPI, uma dependência é uma função que roda ANTES do endpoint.
Basta colocar no endpoint:   usuario: Usuario = Depends(get_usuario_atual)
e o FastAPI lê o token, valida e entrega o usuário pronto. Se o token estiver
faltando ou for inválido, a requisição é barrada com 401 e o endpoint nem roda.
"""
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.security import ler_token_acesso

# Diz ao FastAPI que o token vem no cabeçalho "Authorization: Bearer <token>"
# e que ele é obtido na rota /auth/login (é isso que faz o botão "Authorize" do /docs funcionar).
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_usuario_atual(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> models.Usuario:
    erro_credenciais = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token inválido ou expirado. Faça login novamente.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    usuario_id = ler_token_acesso(token)
    if usuario_id is None:
        raise erro_credenciais
    usuario = db.get(models.Usuario, usuario_id)
    # A conta pode ter sido excluída depois que o token foi criado
    if usuario is None or usuario.anonimizado_em is not None:
        raise erro_credenciais
    # Anota quem é, para o registro de acesso (app/registro_acesso.py)
    request.state.usuario_id = usuario.id
    return usuario


def get_prestador_atual(
    usuario: models.Usuario = Depends(get_usuario_atual),
) -> models.Usuario:
    """Igual à de cima, mas só deixa passar quem é PRESTADOR."""
    if usuario.tipo != models.TipoUsuario.PRESTADOR:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Apenas prestadores podem fazer isso")
    return usuario


def get_cliente_atual(
    usuario: models.Usuario = Depends(get_usuario_atual),
) -> models.Usuario:
    """Só deixa passar quem é CLIENTE."""
    if usuario.tipo != models.TipoUsuario.CLIENTE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Apenas clientes podem fazer isso")
    return usuario
