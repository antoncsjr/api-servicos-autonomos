"""
Conexão com o banco de dados.

Por enquanto usamos SQLite: é um banco que fica num único arquivo (servicos.db)
e não precisa instalar nada. Mais pra frente trocamos para PostgreSQL mudando
só a DATABASE_URL abaixo, porque o SQLAlchemy esconde essa diferença da gente.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = "sqlite:///./servicos.db"

# O "engine" é quem de fato conversa com o banco.
# check_same_thread=False é uma exigência do SQLite quando usado com FastAPI.
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

# Cada requisição abre uma "sessão" (uma conversa com o banco) e fecha no final.
SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    """Classe mãe de todas as tabelas (models)."""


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
