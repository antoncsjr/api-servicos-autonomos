"""
Proteções contra invasão: fotos limpas (sem GPS), tamanho máximo, IP real
atrás do proxy, cabeçalhos de segurança e /docs fechado em produção.
"""
import io

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from PIL import Image

from app import arquivos
from app.protecao import CabecalhosDeSeguranca, IpRealAtrasDoProxy, LimiteDeCorpo


def _jpeg_com_gps() -> bytes:
    """Uma foto JPG com metadados EXIF de GPS, como sai de um celular."""
    imagem = Image.new("RGB", (40, 30), "blue")
    exif = Image.Exif()
    exif[0x010F] = "Celular Teste"  # fabricante
    gps = exif.get_ifd(0x8825)
    gps[1] = "S"
    gps[2] = (8.0, 3.0, 0.0)  # latitude de Recife
    saida = io.BytesIO()
    imagem.save(saida, "JPEG", exif=exif)
    return saida.getvalue()


@pytest.fixture
def servico(client, prestador_logado, categoria):
    _, headers = prestador_logado
    dados = {"titulo": "Pintura", "preco": "100.00", "unidade_preco": "por_servico", "categoria_id": categoria["id"]}
    return client.post("/servicos", json=dados, headers=headers).json(), headers


def _enviar(client, servico, conteudo, tipo="image/jpeg", nome="foto.jpg"):
    dados, headers = servico
    return client.post(f"/servicos/{dados['id']}/fotos", files={"arquivo": (nome, conteudo, tipo)}, headers=headers)


# ---------- Fotos ----------
def test_foto_publica_perde_o_gps(client, servico, tmp_path):
    original = _jpeg_com_gps()
    assert b"Celular Teste" in original  # a original tem os metadados

    resposta = _enviar(client, servico, original)

    assert resposta.status_code == 201
    gravada = (arquivos.PASTA_UPLOADS / resposta.json()["caminho"].split("/")[-1]).read_bytes()
    assert b"Celular Teste" not in gravada
    with Image.open(io.BytesIO(gravada)) as imagem:
        assert imagem.getexif().get_ifd(0x8825) == {}  # nada de GPS
        assert imagem.size == (40, 30)  # a imagem continua a mesma


def test_arquivo_que_finge_ser_imagem_e_recusado(client, servico):
    # Rótulo de imagem, conteúdo de outra coisa (ex.: um script)
    resposta = _enviar(client, servico, b"<script>alert(1)</script>", tipo="image/png", nome="x.png")
    assert resposta.status_code == 415


def test_gif_com_rotulo_de_jpeg_e_recusado(client, servico):
    saida = io.BytesIO()
    Image.new("RGB", (2, 2)).save(saida, "GIF")
    assert _enviar(client, servico, saida.getvalue()).status_code == 415


def test_extensao_vem_do_conteudo_e_nao_do_rotulo(client, servico):
    saida = io.BytesIO()
    Image.new("RGB", (5, 5)).save(saida, "PNG")
    resposta = _enviar(client, servico, saida.getvalue(), tipo="image/jpeg")
    assert resposta.status_code == 201
    assert resposta.json()["caminho"].endswith(".png")


def test_foto_maior_que_5mb_e_recusada(client, servico):
    grande = b"\xff\xd8" + b"0" * (arquivos.TAMANHO_MAXIMO + 10)
    assert _enviar(client, servico, grande).status_code == 413


def test_imagem_bomba_e_recusada(client, servico, monkeypatch):
    # Um limite baixo só no teste: abrir uma bomba de verdade seria lento
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    saida = io.BytesIO()
    Image.new("RGB", (100, 100)).save(saida, "PNG")  # 10.000 px, bem acima do limite
    assert _enviar(client, servico, saida.getvalue(), tipo="image/png").status_code == 413


def test_foto_enorme_e_reduzida(client, servico, monkeypatch):
    monkeypatch.setattr(arquivos, "LADO_MAXIMO", 50)
    saida = io.BytesIO()
    Image.new("RGB", (200, 100)).save(saida, "JPEG")
    resposta = _enviar(client, servico, saida.getvalue())
    gravada = arquivos.PASTA_UPLOADS / resposta.json()["caminho"].split("/")[-1]
    with Image.open(gravada) as imagem:
        assert imagem.size == (50, 25)


# ---------- Tamanho da requisição ----------
def _app_eco():
    app = FastAPI()

    @app.post("/eco")
    async def eco(request: Request):
        return {"tamanho": len(await request.body())}

    @app.get("/quem")
    def quem(request: Request):
        return {"ip": request.client.host, "porta": request.client.port}

    return app


def test_corpo_gigante_e_recusado_antes_de_ler():
    cliente = TestClient(LimiteDeCorpo(_app_eco(), limite=100))
    assert cliente.post("/eco", content=b"x" * 50).json() == {"tamanho": 50}
    assert cliente.post("/eco", content=b"x" * 101).status_code == 413


def test_corpo_em_pedacos_sem_tamanho_tambem_e_limitado():
    cliente = TestClient(LimiteDeCorpo(_app_eco(), limite=100))

    def pedacos():
        for _ in range(5):
            yield b"x" * 40

    assert cliente.post("/eco", content=pedacos()).status_code == 413


def test_api_tem_limite_de_corpo(client):
    resposta = client.post("/usuarios", content=b"x", headers={"content-length": str(100 * 1024 * 1024)})
    assert resposta.status_code == 413


# ---------- IP real atrás do proxy ----------
def _cliente_proxy(proxies, ip_conexao="10.0.0.5"):
    return TestClient(IpRealAtrasDoProxy(_app_eco(), proxies=proxies), client=(ip_conexao, 4444))


def test_sem_proxy_configurado_ignora_cabecalho():
    # Senão qualquer um diria "sou o IP 1.2.3.4" e fugiria do limite de tentativas
    cliente = _cliente_proxy([])
    resposta = cliente.get("/quem", headers={"X-Forwarded-For": "1.2.3.4"}).json()
    assert resposta["ip"] == "10.0.0.5"


def test_proxy_confiavel_entrega_ip_e_porta_reais():
    cliente = _cliente_proxy(["10.0.0.0/8"])
    resposta = cliente.get("/quem", headers={"X-Forwarded-For": "200.1.2.3", "X-Client-Port": "51234"}).json()
    assert resposta == {"ip": "200.1.2.3", "porta": 51234}


def test_ip_inventado_a_esquerda_nao_engana():
    # O atacante manda "X-Forwarded-For: 1.1.1.1"; o nosso proxy acrescenta o IP real à direita
    cliente = _cliente_proxy(["10.0.0.0/8"])
    resposta = cliente.get("/quem", headers={"X-Forwarded-For": "1.1.1.1, 200.9.9.9"}).json()
    assert resposta["ip"] == "200.9.9.9"


def test_conexao_que_nao_vem_do_proxy_nao_e_confiada():
    cliente = _cliente_proxy(["10.0.0.0/8"], ip_conexao="177.5.5.5")
    resposta = cliente.get("/quem", headers={"X-Forwarded-For": "1.2.3.4"}).json()
    assert resposta["ip"] == "177.5.5.5"


def test_cabecalho_lixo_e_ignorado():
    cliente = _cliente_proxy(["10.0.0.0/8"])
    resposta = cliente.get("/quem", headers={"X-Forwarded-For": "isto-nao-e-ip", "X-Client-Port": "abc"}).json()
    assert resposta["ip"] == "10.0.0.5"


# ---------- Cabeçalhos de segurança ----------
def test_respostas_tem_cabecalhos_de_seguranca(client):
    resposta = client.get("/")
    assert resposta.headers["x-content-type-options"] == "nosniff"
    assert resposta.headers["x-frame-options"] == "DENY"
    assert resposta.headers["referrer-policy"] == "no-referrer"
    assert "strict-transport-security" not in resposta.headers  # só em produção (HTTPS)


def test_hsts_em_producao():
    cliente = TestClient(CabecalhosDeSeguranca(_app_eco(), hsts=True))
    assert "max-age" in cliente.get("/quem").headers["strict-transport-security"]


# ---------- Senhas ----------
@pytest.mark.parametrize("senha", ["12345678", "Senha123", "brasil123", "aaaaaaaaaa", "abababab"])
def test_senha_comum_e_recusada_no_cadastro(client, senha):
    from tests.conftest import ACEITES_LGPD, LOCAL_E_CONTATO
    dados = {"nome": "Ana", "email": "ana@teste.com", "senha": senha, **LOCAL_E_CONTATO, **ACEITES_LGPD}
    resposta = client.post("/usuarios", json=dados)
    assert resposta.status_code == 422
    assert "comum" in resposta.text


def test_senha_acima_de_72_bytes_e_recusada(client, cliente_logado):
    # 40 letras "ç" = 80 bytes: o bcrypt ignoraria o final
    from tests.conftest import SENHA_PADRAO
    _, headers = cliente_logado
    resposta = client.post("/auth/trocar-senha", json={"senha_atual": SENHA_PADRAO, "nova_senha": "ç" * 40}, headers=headers)
    assert resposta.status_code == 422


def test_bio_tem_limite(client, cliente_logado):
    _, headers = cliente_logado
    assert client.patch("/me", json={"bio": "x" * 1001}, headers=headers).status_code == 422


# ---------- Documentação ----------
def test_docs_fechado_em_producao(monkeypatch):
    import importlib

    from app import config, main
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    monkeypatch.setattr(config, "problemas_de_producao", lambda: [])
    try:
        recarregado = importlib.reload(main)
        cliente = TestClient(recarregado.app)
        assert cliente.get("/docs").status_code == 404
        assert cliente.get("/openapi.json").status_code == 404
    finally:
        monkeypatch.undo()
        importlib.reload(main)
