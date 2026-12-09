"""
O jeito de ligar a API no servidor (python -m app.servidor) e a rota /saude.
Nada aqui liga um servidor de verdade: o uvicorn e o Alembic são trocados por
funções que só anotam o que receberam.
"""
import pytest
from sqlalchemy import select

from app import config, servidor
from app.main import app
from app.models import RegistroAcesso


# ---------- /saude ----------
def test_saude_responde_ok_sem_dados(client):
    resposta = client.get("/saude")
    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ok"}
    assert resposta.headers["cache-control"] == "no-store"
    # Os cabeçalhos de segurança valem aqui também
    assert resposta.headers["x-content-type-options"] == "nosniff"


def test_saude_nao_entra_no_registro_de_acessos(client, db):
    for _ in range(3):
        client.get("/saude")
    assert db.scalars(select(RegistroAcesso)).all() == []
    client.get("/")  # uma rota normal continua sendo registrada
    assert len(db.scalars(select(RegistroAcesso)).all()) == 1


def test_saude_avisa_quando_o_banco_cai(client, monkeypatch):
    from app.database import get_db

    def banco_fora_do_ar():
        raise ConnectionError("sem conexão")
        yield  # noqa: unreachable (faz desta função um gerador, como o get_db)

    monkeypatch.setitem(app.dependency_overrides, get_db, banco_fora_do_ar)
    resposta = client.get("/saude")
    assert resposta.status_code == 503
    assert resposta.json() == {"status": "banco fora do ar"}  # sem detalhes do erro


# ---------- python -m app.servidor ----------
@pytest.fixture
def ligou(monkeypatch):
    """Troca o uvicorn e a migration por anotações."""
    import uvicorn

    anotado = {"migrou": False, "uvicorn": None}
    monkeypatch.setattr(servidor, "migrar", lambda: anotado.update(migrou=True))
    monkeypatch.setattr(uvicorn, "run", lambda alvo, **opcoes: anotado.update(uvicorn=(alvo, opcoes)))
    return anotado


def test_migra_e_liga(ligou, monkeypatch):
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setenv("WEB_CONCURRENCY", "3")
    assert servidor.main([]) == 0
    assert ligou["migrou"]
    alvo, opcoes = ligou["uvicorn"]
    assert alvo == "app.main:app"
    assert opcoes["port"] == 10000 and opcoes["workers"] == 3 and opcoes["host"] == "0.0.0.0"
    assert opcoes["proxy_headers"] is False  # quem descobre o IP real é a API


def test_padroes_sem_variaveis(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("WEB_CONCURRENCY", raising=False)
    opcoes = servidor.opcoes_do_uvicorn()
    assert opcoes["port"] == 8000 and opcoes["workers"] == 2


def test_sem_migrar(ligou):
    assert servidor.main(["--sem-migrar"]) == 0
    assert not ligou["migrou"] and ligou["uvicorn"]


def test_producao_mal_configurada_nem_mexe_no_banco(ligou, monkeypatch, capsys):
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    monkeypatch.setattr(config, "SECRET_KEY", config.SECRET_KEY_EXEMPLO)
    assert servidor.main([]) == 1
    assert not ligou["migrou"] and ligou["uvicorn"] is None
    assert "SECRET_KEY" in capsys.readouterr().err


def test_migrar_de_verdade_num_banco_novo(tmp_path, monkeypatch):
    """O migrar() acha o alembic.ini e as migrations a partir de qualquer pasta."""
    import sqlite3

    from app import database

    banco = tmp_path / "novo.db"
    monkeypatch.setattr(database, "DATABASE_URL", f"sqlite:///{banco.as_posix()}")
    monkeypatch.chdir(tmp_path)
    servidor.migrar()
    tabelas = {linha[0] for linha in sqlite3.connect(banco).execute("select name from sqlite_master")}
    assert {"usuarios", "pedidos", "alembic_version"} <= tabelas
