"""
Conexão com o banco de dados.

Por enquanto usamos SQLite: é um banco que fica num único arquivo (servicos.db)
e não precisa instalar nada. Para usar outro banco (ex.: PostgreSQL), basta
definir a variável de ambiente DATABASE_URL, sem mudar o código.
"""
import os
import sqlite3
import unicodedata

from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.distancia import distancia_km

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./servicos.db")

# check_same_thread=False é uma exigência só do SQLite quando usado com FastAPI
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

# O "engine" é quem de fato conversa com o banco.
engine = create_engine(DATABASE_URL, connect_args=connect_args)


def sem_acento(texto: str | None) -> str | None:
    """"João" -> "joao", "CORAÇÃO" -> "coracao". Para comparar sem ligar para acento nem maiúscula."""
    if texto is None:
        return None
    return unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().lower()


# O SQLite não sabe ignorar acentos (nem deixar "Ã" minúsculo). Ensinamos a ele uma
# função sem_acento(), feita em Python, toda vez que uma conexão abre. Assim a busca
# acha "João" digitando "joao". (No PostgreSQL, o equivalente é a extensão unaccent.)
@event.listens_for(Engine, "connect")
def _ensinar_sem_acento(conexao, _registro):
    if isinstance(conexao, sqlite3.Connection):
        conexao.create_function("sem_acento", 1, sem_acento, deterministic=True)
        # E a distância em km entre dois pontos, para a busca "perto de mim"
        # (no PostgreSQL, o equivalente é a extensão earthdistance ou o PostGIS)
        conexao.create_function("distancia_km", 4, distancia_km, deterministic=True)


# Cada requisição abre uma "sessão" (uma conversa com o banco) e fecha no final.
SessionLocal = sessionmaker(bind=engine, autoflush=False)

# Padrão de nomes para índices e restrições (unique, foreign key, check...).
# Sem isso, o banco inventa nomes aleatórios e, no futuro, uma migration não
# consegue apagar ou alterar uma restrição porque não sabe o nome dela.
CONVENCAO_DE_NOMES = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Classe mãe de todas as tabelas (models)."""
    metadata = MetaData(naming_convention=CONVENCAO_DE_NOMES)


def get_db():
    """
    Dependência do FastAPI: entrega uma sessão para o endpoint
    e garante que ela será fechada depois, mesmo se der erro.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
