"""
conftest.py: preparação compartilhada por TODOS os testes.

O pytest encontra este arquivo sozinho. Aqui ficam as "fixtures": funções que
preparam o terreno para um teste. Um teste pede uma fixture só colocando o nome
dela como parâmetro, ex.:  def test_algo(client): ...

REGRA DE OURO: cada teste começa do zero e não depende de outro.
Por isso cada teste ganha um banco NOVO, vazio, em memória, que some no final.
Seu banco de verdade (servicos.db) nunca é tocado pelos testes.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.routers import servicos

SENHA_PADRAO = "senha12345"


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Banco SQLite em memória (":memory:"). StaticPool faz todas as conexões
    # enxergarem o mesmo banco, senão cada conexão teria um banco vazio diferente.
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionTeste = sessionmaker(bind=engine, autoflush=False)

    def get_db_teste():
        db = SessionTeste()
        try:
            yield db
        finally:
            db.close()

    # "Override": a API passa a usar o banco de teste no lugar do verdadeiro
    app.dependency_overrides[get_db] = get_db_teste
    # Fotos enviadas nos testes vão para uma pasta temporária, não para uploads/
    monkeypatch.setattr(servicos, "PASTA_UPLOADS", tmp_path)

    # TestClient simula requisições HTTP sem precisar subir o servidor
    with TestClient(app) as c:
        yield c  # aqui o teste roda

    # Limpeza depois do teste
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def criar_usuario(client):
    """Fábrica de usuários: criar_usuario("prestador", email="x@y.com")"""
    def _criar(tipo="prestador", email="joao@teste.com", **extras):
        dados = {"nome": "Usuário Teste", "email": email, "senha": SENHA_PADRAO, "tipo": tipo, **extras}
        resposta = client.post("/usuarios", json=dados)
        assert resposta.status_code == 201, resposta.text
        return resposta.json()
    return _criar


@pytest.fixture
def login(client):
    """Faz login e devolve o cabeçalho pronto: headers=login("joao@teste.com")"""
    def _login(email, senha=SENHA_PADRAO):
        resposta = client.post("/auth/login", data={"username": email, "password": senha})
        assert resposta.status_code == 200, resposta.text
        return {"Authorization": f"Bearer {resposta.json()['access_token']}"}
    return _login


@pytest.fixture
def categoria(client):
    resposta = client.post("/categorias", json={"nome": "Elétrica"})
    return resposta.json()


@pytest.fixture
def prestador_logado(criar_usuario, login):
    """Atalho muito usado: um prestador já cadastrado e logado."""
    usuario = criar_usuario("prestador", email="joao@teste.com", cidade="Recife")
    return usuario, login("joao@teste.com")
