"""
Backup (python -m app.backup): copia o banco SQLite e as fotos para um .zip,
guarda só os mais novos. No PostgreSQL, quem copia é o pg_dump.
Tudo numa pasta temporária: nunca toca no servicos.db de verdade.
"""
import os
import sqlite3
import subprocess
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app import backup
from tests.conftest import url_do_banco_de_teste


@pytest.fixture
def cenario(tmp_path):
    banco = tmp_path / "servicos.db"
    conexao = sqlite3.connect(banco)
    conexao.execute("create table t (x)")
    conexao.execute("insert into t values (42)")
    conexao.commit()
    conexao.close()
    uploads, privado = tmp_path / "uploads", tmp_path / "privado"
    uploads.mkdir()
    privado.mkdir()
    (uploads / "perfil.jpg").write_bytes(b"publica")
    (privado / "prova.jpg").write_bytes(b"privada")
    return {"url": f"sqlite:///{banco}", "destino": tmp_path / "backups", "armazem": backup.ArmazemPasta(uploads, privado),
            "tmp": tmp_path}


def test_backup_tem_o_banco_e_as_fotos(cenario):
    arquivo = backup.fazer_backup(cenario["url"], cenario["destino"], cenario["armazem"])
    with zipfile.ZipFile(arquivo) as zipado:
        nomes = set(zipado.namelist())
        assert {"servicos.db", "uploads/perfil.jpg", "privado/prova.jpg"} <= nomes
        zipado.extract("servicos.db", cenario["tmp"] / "restaurado")
    # O banco copiado abre e tem os dados (é um banco inteiro, não pela metade)
    restaurado = sqlite3.connect(cenario["tmp"] / "restaurado" / "servicos.db")
    assert restaurado.execute("select x from t").fetchone() == (42,)
    restaurado.close()
    assert not list(cenario["destino"].glob("*.parcial"))


def test_guarda_so_os_mais_novos(cenario):
    inicio = datetime(2027, 1, 1, 3, 0)
    criados = [
        backup.fazer_backup(cenario["url"], cenario["destino"], cenario["armazem"], manter=3,
                            agora=inicio + timedelta(days=dia))
        for dia in range(5)
    ]
    restantes = sorted(cenario["destino"].glob("homeinwork-*.zip"))
    assert restantes == criados[-3:]


def test_banco_desconhecido_nao_e_copiado(cenario):
    with pytest.raises(backup.BancoNaoSuportado):
        backup.fazer_backup("mysql://servidor/banco", cenario["destino"], cenario["armazem"])


def test_postgres_sem_pg_dump_explica_o_que_falta(cenario, monkeypatch):
    monkeypatch.delenv("PG_DUMP", raising=False)
    monkeypatch.setattr(backup.shutil, "which", lambda _programa: None)
    with pytest.raises(backup.BancoNaoSuportado, match="pg_dump"):
        backup.fazer_backup("postgresql://servidor/banco", cenario["destino"], cenario["armazem"])
    assert not list(cenario["destino"].glob("*.zip"))  # nada pela metade


def test_postgres_senha_nao_vai_no_comando(cenario, monkeypatch):
    """O pg_dump recebe a senha pela variável PGPASSWORD, nunca na linha de comando."""
    chamadas = []

    def pg_dump_falso(comando, env, **_):
        chamadas.append((comando, env))
        arquivo = next(parte.removeprefix("--file=") for parte in comando if parte.startswith("--file="))
        Path(arquivo).write_bytes(b"PGDMP-de-mentira")
        return subprocess.CompletedProcess(comando, 0, "", "")

    monkeypatch.setenv("PG_DUMP", "pg_dump")
    monkeypatch.setattr(backup.subprocess, "run", pg_dump_falso)
    arquivo = backup.fazer_backup("postgresql+psycopg://ana:segredo-xyz@servidor:5432/homeinwork",
                                  cenario["destino"], cenario["armazem"])
    comando, ambiente = chamadas[0]
    assert "segredo-xyz" not in " ".join(comando)
    assert ambiente["PGPASSWORD"] == "segredo-xyz"
    assert comando[-1] == "homeinwork" and "--host=servidor" in comando and "--username=ana" in comando
    with zipfile.ZipFile(arquivo) as zipado:
        assert "banco.dump" in zipado.namelist()


def test_postgres_quando_o_pg_dump_falha(cenario, monkeypatch):
    monkeypatch.setenv("PG_DUMP", "pg_dump")
    monkeypatch.setattr(backup.subprocess, "run",
                        lambda comando, **_: subprocess.CompletedProcess(comando, 1, "", "conexão recusada"))
    with pytest.raises(backup.FalhaNoBackup, match="conexão recusada"):
        backup.fazer_backup("postgresql://servidor/banco", cenario["destino"], cenario["armazem"])
    assert not list(cenario["destino"].glob("*.zip"))


@pytest.mark.skipif(not (url_do_banco_de_teste() and os.getenv("PG_DUMP")),
                    reason="só com TESTE_DATABASE_URL e PG_DUMP (um PostgreSQL de verdade)")
def test_postgres_de_verdade(cenario):
    arquivo = backup.fazer_backup(url_do_banco_de_teste(), cenario["destino"], cenario["armazem"])
    with zipfile.ZipFile(arquivo) as zipado:
        assert zipado.read("banco.dump").startswith(b"PGDMP")  # assinatura do formato do pg_dump


def test_banco_que_nao_existe(cenario):
    with pytest.raises(FileNotFoundError):
        backup.fazer_backup(f"sqlite:///{cenario['tmp'] / 'nao-existe.db'}", cenario["destino"])
