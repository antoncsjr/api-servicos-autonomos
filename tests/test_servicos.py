"""Testes de serviços e fotos, incluindo as regras de permissão."""
import pytest

# Uma imagem PNG de 1x1 pixel, em bytes, só para os testes de upload
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360606060000000050001a5f645400000000049454e44ae426082"
)


@pytest.fixture
def dados_servico(categoria):
    return {
        "titulo": "Instalação de chuveiro",
        "preco": "120.00",
        "unidade_preco": "por_servico",
        "categoria_id": categoria["id"],
    }


@pytest.fixture
def servico_criado(client, prestador_logado, dados_servico):
    _, headers = prestador_logado
    return client.post("/servicos", json=dados_servico, headers=headers).json()


# ---------- Criar serviço ----------
def test_prestador_logado_cria_servico(client, prestador_logado, dados_servico):
    usuario, headers = prestador_logado

    resposta = client.post("/servicos", json=dados_servico, headers=headers)

    assert resposta.status_code == 201
    assert resposta.json()["prestador"]["id"] == usuario["id"]  # dono veio do token
    assert resposta.json()["preco"] == "120.00"


def test_criar_servico_sem_login_retorna_401(client, dados_servico):
    resposta = client.post("/servicos", json=dados_servico)

    assert resposta.status_code == 401


def test_quem_so_contratava_pode_oferecer_servico(client, criar_usuario, login, dados_servico):
    criar_usuario("cliente", email="ana@teste.com")
    headers = login("ana@teste.com")

    resposta = client.post("/servicos", json=dados_servico, headers=headers)

    assert resposta.status_code == 201
    assert client.get("/auth/me", headers=headers).json()["oferece_servicos"] is True


def test_categoria_inexistente_retorna_404(client, prestador_logado, dados_servico):
    _, headers = prestador_logado
    dados_servico["categoria_id"] = 999

    resposta = client.post("/servicos", json=dados_servico, headers=headers)

    assert resposta.status_code == 404


@pytest.mark.parametrize("preco", ["0", "-50"])
def test_preco_zero_ou_negativo_e_recusado(client, prestador_logado, dados_servico, preco):
    # parametrize: este mesmo teste roda uma vez para cada valor da lista
    _, headers = prestador_logado
    dados_servico["preco"] = preco

    resposta = client.post("/servicos", json=dados_servico, headers=headers)

    assert resposta.status_code == 422


# ---------- Listar ----------
def test_listar_servicos_e_publico(client, servico_criado):
    resposta = client.get("/servicos")  # sem token!

    assert resposta.status_code == 200
    assert len(resposta.json()) == 1


def test_filtro_por_cidade(client, servico_criado):
    assert len(client.get("/servicos", params={"cidade": "Recife"}).json()) == 1
    assert len(client.get("/servicos", params={"cidade": "Olinda"}).json()) == 0


def test_filtro_por_categoria(client, servico_criado):
    assert len(client.get("/servicos", params={"categoria_id": servico_criado["categoria"]["id"]}).json()) == 1
    assert len(client.get("/servicos", params={"categoria_id": 999}).json()) == 0


# ---------- Fotos ----------
def test_dono_envia_foto_do_servico(client, prestador_logado, servico_criado):
    _, headers = prestador_logado

    resposta = client.post(
        f"/servicos/{servico_criado['id']}/fotos",
        files={"arquivo": ("foto.png", PNG_1PX, "image/png")},
        data={"legenda": "Chuveiro instalado"},
        headers=headers,
    )

    assert resposta.status_code == 201
    assert resposta.json()["legenda"] == "Chuveiro instalado"
    # A foto aparece junto do serviço
    servico = client.get(f"/servicos/{servico_criado['id']}").json()
    assert len(servico["fotos"]) == 1


def test_prestador_nao_envia_foto_no_servico_de_outro(client, criar_usuario, login, servico_criado):
    criar_usuario("prestador", email="maria@teste.com")

    resposta = client.post(
        f"/servicos/{servico_criado['id']}/fotos",
        files={"arquivo": ("foto.png", PNG_1PX, "image/png")},
        headers=login("maria@teste.com"),
    )

    assert resposta.status_code == 403


def test_arquivo_que_nao_e_imagem_e_recusado(client, prestador_logado, servico_criado):
    _, headers = prestador_logado

    resposta = client.post(
        f"/servicos/{servico_criado['id']}/fotos",
        files={"arquivo": ("virus.exe", b"conteudo qualquer", "application/octet-stream")},
        headers=headers,
    )

    assert resposta.status_code == 415
