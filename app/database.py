"""
Conexão com o banco de dados.

Por enquanto usamos SQLite: é um banco que fica num único arquivo (servicos.db)
e não precisa instalar nada. Para usar outro banco (ex.: PostgreSQL), basta
definir a variável de ambiente DATABASE_URL, sem mudar o código.
"""
import os

from sqlalchemy import MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./servicos.db")

# check_same_thread=False é uma exigência só do SQLite quando usado com FastAPI
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

# O "engine" é quem de fato conversa com o banco.
engine = create_engine(DATABASE_URL, connect_args=connect_args)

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
