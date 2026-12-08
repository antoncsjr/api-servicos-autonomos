"""
Backup (python -m app.backup): copia o banco SQLite e as fotos para um .zip,
guarda só os mais novos e se recusa a "copiar" um banco que não é SQLite.
Tudo numa pasta temporária: nunca toca no servicos.db de verdade.
"""
import sqlite3
import zipfile
from datetime import datetime, timedelta

import pytest

from app import backup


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
    return {"url": f"sqlite:///{banco}", "destino": tmp_path / "backups", "pastas": (uploads, privado),
            "tmp": tmp_path}


def test_backup_tem_o_banco_e_as_fotos(cenario):
    arquivo = backup.fazer_backup(cenario["url"], cenario["destino"], cenario["pastas"])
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
        backup.fazer_backup(cenario["url"], cenario["destino"], cenario["pastas"], manter=3,
                            agora=inicio + timedelta(days=dia))
        for dia in range(5)
    ]
    restantes = sorted(cenario["destino"].glob("homeinwork-*.zip"))
    assert restantes == criados[-3:]


def test_postgres_nao_e_copiado_por_aqui(cenario):
    with pytest.raises(backup.BancoNaoSuportado):
        backup.fazer_backup("postgresql://servidor/banco", cenario["destino"], cenario["pastas"])


def test_banco_que_nao_existe(cenario):
    with pytest.raises(FileNotFoundError):
        backup.fazer_backup(f"sqlite:///{cenario['tmp'] / 'nao-existe.db'}", cenario["destino"])
