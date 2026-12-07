"""
Segurança: senhas e tokens.

SENHAS
Hash é uma "impressão digital" da senha que não dá pra desfazer.
No login, a gente calcula o hash da senha digitada e compara com o salvo.
Assim, mesmo que alguém roube o banco, não descobre as senhas.

ACCESS TOKEN (JWT)
Depois do login, o usuário recebe um token (um "crachá digital") assinado
com a SECRET_KEY. Dentro dele vai o id do usuário e a data de validade.
Ninguém consegue alterar o token sem a chave: se alterar, a assinatura não bate.
Cole um token em https://jwt.io para ver o que tem dentro (não é segredo, só é assinado!).

REFRESH TOKEN
É só um texto aleatório e longo (não é JWT). O servidor guarda o HASH dele no
banco, e é isso que permite CANCELAR um refresh token (logout), coisa que não
dá pra fazer com um JWT, que vale até expirar.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app import config


def agora_utc() -> datetime:
    """Data e hora atual em UTC, sem fuso (é assim que guardamos no banco)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------- Senhas ----------
def gerar_hash_senha(senha: str) -> str:
    return bcrypt.hashpw(senha.encode(), bcrypt.gensalt()).decode()


def verificar_senha(senha: str, senha_hash: str) -> bool:
    return bcrypt.checkpw(senha.encode(), senha_hash.encode())


# ---------- Access token (JWT) ----------
def criar_token_acesso(usuario_id: int) -> str:
    expira_em = datetime.now(timezone.utc) + timedelta(minutes=config.MINUTOS_EXPIRACAO_TOKEN)
    # "sub" (subject) = de quem é o token; "exp" = quando ele expira
    dados = {"sub": str(usuario_id), "exp": expira_em}
    return jwt.encode(dados, config.SECRET_KEY, algorithm=config.ALGORITMO_JWT)


def ler_token_acesso(token: str) -> int | None:
    """Devolve o id do usuário dono do token, ou None se o token for inválido/expirado."""
    try:
        dados = jwt.decode(token, config.SECRET_KEY, algorithms=[config.ALGORITMO_JWT])
        return int(dados["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None


# ---------- Refresh token ----------
def gerar_refresh_token() -> str:
    # secrets (e não random!): gera aleatoriedade segura, própria para senhas e tokens
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    """
    Por que SHA-256 aqui e bcrypt nas senhas?
    O bcrypt é lento DE PROPÓSITO, para dificultar adivinhar senhas fracas como "123456".
    O refresh token já é longo e totalmente aleatório (impossível de adivinhar),
    então um hash rápido é suficiente e deixa a busca no banco bem mais simples.
    """
    return hashlib.sha256(token.encode()).hexdigest()
