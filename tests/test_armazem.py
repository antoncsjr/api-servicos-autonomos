"""
Fotos guardadas na nuvem (ARMAZEM_FOTOS=s3), testadas com o moto: um S3 "de
mentira" que roda dentro do teste. Nada sai do computador e nenhuma conta de
nuvem é usada.

O que precisa continuar valendo na nuvem:
- a foto pública abre em /uploads/<nome>, para qualquer um;
- a foto privada só abre para quem participa do pedido;
- nada fica nas pastas do disco;
- apagar a foto apaga na nuvem;
- o backup leva as fotos da nuvem.
"""
import zipfile

import pytest

from app import armazem, arquivos, backup, config
from tests.conftest import PNG_1PX
from tests.test_painel_respostas_fotos import mandar_foto

moto = pytest.importorskip("moto")  # fica de fora se o moto não estiver instalado
import boto3  # noqa: E402

BALDE = "homeinwork-fotos-teste"


@pytest.fixture
def nuvem(monkeypatch):
    """Liga o modo s3 com um balde de mentira. Devolve o armazém (para conferir o que tem lá)."""
    with moto.mock_aws():
        cliente = boto3.client("s3", region_name="us-east-1",
                               aws_access_key_id="teste", aws_secret_access_key="teste")
        cliente.create_bucket(Bucket=BALDE)
        no_s3 = armazem.ArmazemS3(BALDE, cliente=cliente)
        monkeypatch.setattr(config, "ARMAZEM_FOTOS", "s3")
        monkeypatch.setattr(config, "S3_BALDE", BALDE)
        monkeypatch.setattr(armazem, "_armazem_s3", no_s3)
        yield no_s3


def nada_no_disco():
    pastas = (arquivos.PASTA_UPLOADS, arquivos.PASTA_PRIVADA)
    return not any(p.is_file() for pasta in pastas if pasta.is_dir() for p in pasta.rglob("*"))


# ---------- O armazém sozinho ----------
def test_gravar_ler_listar_e_apagar(nuvem):
    nuvem.gravar("privado", "a.jpg", b"foto")
    assert nuvem.ler("privado", "a.jpg") == b"foto"
    assert nuvem.listar("privado") == ["a.jpg"]
    assert nuvem.listar("publico") == []  # público e privado não se misturam
    nuvem.apagar("privado", "a.jpg")
    assert nuvem.ler("privado", "a.jpg") is None
    nuvem.apagar("privado", "a.jpg")  # apagar de novo não dá erro


# ---------- Pela API ----------
def test_foto_de_perfil_vai_para_a_nuvem(client, nuvem, cliente_logado):
    _, headers = cliente_logado
    resposta = client.put("/me/foto-perfil", files={"arquivo": ("rosto.png", PNG_1PX, "image/png")},
                          headers=headers)
    assert resposta.status_code == 200, resposta.text
    caminho = resposta.json()["foto_perfil"]
    nome = caminho.rsplit("/", 1)[-1]
    assert nuvem.listar("publico") == [nome]
    assert nada_no_disco()

    # Qualquer um abre (sem login), com cache longo: o nome nunca é reaproveitado
    foto = client.get(caminho)
    assert foto.status_code == 200 and foto.content == PNG_1PX
    assert foto.headers["content-type"] == "image/png"
    assert "immutable" in foto.headers["cache-control"]

    assert client.delete("/me/foto-perfil", headers=headers).status_code == 204
    assert nuvem.listar("publico") == []
    assert client.get(caminho).status_code == 404


def test_foto_do_chat_e_privada_na_nuvem(client, nuvem, pedido, cliente_logado, prestador_logado,
                                        criar_usuario, login):
    criar_usuario("cliente", email="intrusa@teste.com")
    intrusa = login("intrusa@teste.com")
    mensagem = mandar_foto(client, pedido["id"], cliente_logado[1]).json()
    assert len(nuvem.listar("privado")) == 1 and nuvem.listar("publico") == []
    assert nada_no_disco()
    for headers in (cliente_logado[1], prestador_logado[1]):
        assert client.get(mensagem["foto_url"], headers=headers).content == PNG_1PX
    assert client.get(mensagem["foto_url"], headers=intrusa).status_code == 404
    assert client.get(mensagem["foto_url"]).status_code == 401
    # E o nome da foto privada não abre pelo endereço público
    nome = nuvem.listar("privado")[0]
    assert client.get(f"/uploads/{nome}").status_code == 404


@pytest.mark.parametrize("nome", ["..%2F..%2F.env", "nao-existe.jpg", "a" * 32 + ".exe", "%2e%2e"])
def test_nome_estranho_em_uploads_da_404(client, nome):
    assert client.get(f"/uploads/{nome}").status_code == 404


def test_backup_baixa_as_fotos_da_nuvem(nuvem, tmp_path):
    banco = tmp_path / "servicos.db"
    import sqlite3
    sqlite3.connect(banco).close()
    nuvem.gravar("publico", "p.jpg", b"publica")
    nuvem.gravar("privado", "q.jpg", b"privada")
    arquivo = backup.fazer_backup(f"sqlite:///{banco}", tmp_path / "backups")
    with zipfile.ZipFile(arquivo) as zipado:
        assert zipado.read("uploads/p.jpg") == b"publica"
        assert zipado.read("privado/q.jpg") == b"privada"


# ---------- Trava de produção ----------
def test_producao_com_s3_incompleto_nao_liga(monkeypatch):
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    monkeypatch.setattr(config, "ARMAZEM_FOTOS", "s3")
    monkeypatch.setattr(config, "S3_BALDE", "fotos")
    monkeypatch.setattr(config, "S3_CHAVE_ID", "")
    monkeypatch.setattr(config, "S3_CHAVE_SECRETA", "")
    problemas = " ".join(config.problemas_de_producao())
    assert "S3_CHAVE_ID" in problemas and "S3_CHAVE_SECRETA" in problemas and "S3_BALDE" not in problemas


def test_armazem_desconhecido_nao_liga(monkeypatch):
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    monkeypatch.setattr(config, "ARMAZEM_FOTOS", "dropbox")
    assert any("ARMAZEM_FOTOS" in p for p in config.problemas_de_producao())
