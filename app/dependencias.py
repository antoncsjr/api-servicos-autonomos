"""
Dependências de autenticação: "quem está fazendo esta requisição?"

No FastAPI, uma dependência é uma função que roda ANTES do endpoint.
Basta colocar no endpoint:   usuario: Usuario = Depends(get_usuario_atual)
e o FastAPI lê o token, valida e entrega o usuário pronto. Se o token estiver
faltando ou for inválido, a requisição é barrada com 401 e o endpoint nem roda.

Não existe mais "só cliente" ou "só prestador": a conta é uma só. Quem pode
mexer em um pedido é decidido pelo PAPEL naquele pedido (app/regras_pedido.py),
e em um serviço, por ser o DONO dele.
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
    lido = ler_token_acesso(token)
    if lido is None:
        raise erro_credenciais
    usuario_id, versao_sessao = lido
    usuario = db.get(models.Usuario, usuario_id)
    # A conta pode ter sido excluída depois que o token foi criado
    if usuario is None or usuario.anonimizado_em is not None:
        raise erro_credenciais
    # A senha mudou depois que este token foi criado: ele não vale mais (security.py)
    if versao_sessao != usuario.sessao_versao:
        raise erro_credenciais
    # Anota quem é, para o registro de acesso (app/registro_acesso.py)
    request.state.usuario_id = usuario.id
    return usuario


# Mesmo esquema, mas SEM barrar quem não mandou token (rotas abertas a todos)
oauth2_opcional = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


def get_usuario_opcional(
    request: Request,
    token: str | None = Depends(oauth2_opcional),
    db: Session = Depends(get_db),
) -> models.Usuario | None:
    """
    Para rotas que funcionam com OU sem login (ex.: "Fale com a gente", que
    precisa atender quem não consegue entrar). Sem token = None. Token
    inválido = 401 igual (melhor avisar do que tratar como anônimo).
    """
    if not token:
        return None
    return get_usuario_atual(request, token, db)


def get_admin(usuario: models.Usuario = Depends(get_usuario_atual)) -> models.Usuario:
    """
    Rotas da EQUIPE (/admin/...). Primeiro exige login (401 sem token) e depois
    a marca de administrador (403 para qualquer outra pessoa).
    """
    if not usuario.eh_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Apenas a equipe do Home In Work pode acessar")
    return usuario


def exigir_cadastro_completo(usuario: models.Usuario, para_que: str) -> None:
    """
    Contas antigas podem estar sem cidade, estado ou telefone. Para contratar
    ou anunciar, eles são obrigatórios. 409 = "faça isto antes".
    """
    if not usuario.cadastro_completo:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Complete seu cadastro (cidade, estado e telefone) antes de {para_que}.",
        )
