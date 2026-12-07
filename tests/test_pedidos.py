"""Testes de integração dos pedidos: o fluxo completo pela API."""
from datetime import datetime, timedelta

import pytest

AMANHA = (datetime.now() + timedelta(days=1)).replace(microsecond=0).isoformat()
ONTEM = (datetime.now() - timedelta(days=1)).replace(microsecond=0).isoformat()


@pytest.fixture
def servico(client, prestador_logado, categoria):
    _, headers = prestador_logado
    resposta = client.post("/servicos", headers=headers, json={
        "titulo": "Instalação de chuveiro",
        "preco": "120.00",
        "unidade_preco": "por_servico",
        "categoria_id": categoria["id"],
    })
    return resposta.json()


@pytest.fixture
def cliente_logado(criar_usuario, login):
    usuario = criar_usuario("cliente", email="ana@teste.com")
    return usuario, login("ana@teste.com")


@pytest.fixture
def pedido(client, servico, cliente_logado):
    _, headers = cliente_logado
    resposta = client.post("/pedidos", headers=headers, json={
        "servico_id": servico["id"],
        "data_desejada": AMANHA,
        "endereco": "Rua das Flores, 123",
    })
    return resposta.json()


def mudar_status(client, pedido_id, novo_status, headers):
    return client.patch(f"/pedidos/{pedido_id}/status", json={"status": novo_status}, headers=headers)


# ---------- Criar ----------
def test_cliente_cria_pedido_pendente(client, servico, cliente_logado, prestador_logado):
    cliente, headers = cliente_logado
    prestador, _ = prestador_logado

    resposta = client.post("/pedidos", headers=headers, json={
        "servico_id": servico["id"],
        "data_desejada": AMANHA,
        "endereco": "Rua das Flores, 123",
        "observacoes": "Portão azul",
    })

    assert resposta.status_code == 201
    corpo = resposta.json()
    assert corpo["status"] == "pendente"
    assert corpo["cliente"]["id"] == cliente["id"]
    assert corpo["prestador"]["id"] == prestador["id"]  # veio do serviço
    assert corpo["preco_no_pedido"] == "120.00"          # preço congelado


def test_prestador_nao_pode_fazer_pedido(client, servico, prestador_logado):
    _, headers = prestador_logado

    resposta = client.post("/pedidos", headers=headers, json={
        "servico_id": servico["id"], "data_desejada": AMANHA, "endereco": "Rua das Flores, 123",
    })

    assert resposta.status_code == 403


def test_pedido_sem_login_retorna_401(client, servico):
    resposta = client.post("/pedidos", json={
        "servico_id": servico["id"], "data_desejada": AMANHA, "endereco": "Rua das Flores, 123",
    })

    assert resposta.status_code == 401


def test_pedido_de_servico_inexistente_retorna_404(client, cliente_logado):
    _, headers = cliente_logado

    resposta = client.post("/pedidos", headers=headers, json={
        "servico_id": 999, "data_desejada": AMANHA, "endereco": "Rua das Flores, 123",
    })

    assert resposta.status_code == 404


def test_data_no_passado_e_recusada(client, servico, cliente_logado):
    _, headers = cliente_logado

    resposta = client.post("/pedidos", headers=headers, json={
        "servico_id": servico["id"], "data_desejada": ONTEM, "endereco": "Rua das Flores, 123",
    })

    assert resposta.status_code == 422


# ---------- Fluxo de status ----------
def test_fluxo_completo_ate_concluido(client, pedido, prestador_logado):
    _, headers = prestador_logado

    for proximo in ["aceito", "em_andamento", "concluido"]:
        resposta = mudar_status(client, pedido["id"], proximo, headers)
        assert resposta.status_code == 200, resposta.text
        assert resposta.json()["status"] == proximo


def test_prestador_recusa_pedido(client, pedido, prestador_logado):
    _, headers = prestador_logado

    resposta = mudar_status(client, pedido["id"], "recusado", headers)

    assert resposta.json()["status"] == "recusado"


def test_cliente_cancela_pedido_pendente(client, pedido, cliente_logado):
    _, headers = cliente_logado

    resposta = mudar_status(client, pedido["id"], "cancelado", headers)

    assert resposta.json()["status"] == "cancelado"


def test_cliente_nao_pode_aceitar_o_proprio_pedido(client, pedido, cliente_logado):
    _, headers = cliente_logado

    resposta = mudar_status(client, pedido["id"], "aceito", headers)

    assert resposta.status_code == 403


def test_nao_pode_pular_etapas(client, pedido, prestador_logado):
    _, headers = prestador_logado

    resposta = mudar_status(client, pedido["id"], "concluido", headers)

    assert resposta.status_code == 409


def test_pedido_concluido_nao_muda_mais(client, pedido, prestador_logado):
    _, headers = prestador_logado
    for proximo in ["aceito", "em_andamento", "concluido"]:
        mudar_status(client, pedido["id"], proximo, headers)

    resposta = mudar_status(client, pedido["id"], "cancelado", headers)

    assert resposta.status_code == 409


def test_status_inexistente_e_recusado(client, pedido, prestador_logado):
    _, headers = prestador_logado

    resposta = mudar_status(client, pedido["id"], "voando", headers)

    assert resposta.status_code == 422


# ---------- Privacidade ----------
def test_quem_nao_participa_nao_ve_o_pedido(client, pedido, criar_usuario, login):
    criar_usuario("prestador", email="maria@teste.com")
    headers_maria = login("maria@teste.com")

    assert client.get(f"/pedidos/{pedido['id']}", headers=headers_maria).status_code == 404
    assert mudar_status(client, pedido["id"], "aceito", headers_maria).status_code == 404


def test_cada_um_lista_so_os_seus_pedidos(client, pedido, cliente_logado, prestador_logado, criar_usuario, login):
    criar_usuario("cliente", email="carlos@teste.com")

    assert len(client.get("/pedidos", headers=cliente_logado[1]).json()) == 1    # quem pediu
    assert len(client.get("/pedidos", headers=prestador_logado[1]).json()) == 1  # quem recebeu
    assert len(client.get("/pedidos", headers=login("carlos@teste.com")).json()) == 0


def test_filtro_por_status(client, pedido, prestador_logado):
    _, headers = prestador_logado

    assert len(client.get("/pedidos", params={"status_pedido": "pendente"}, headers=headers).json()) == 1
    assert len(client.get("/pedidos", params={"status_pedido": "aceito"}, headers=headers).json()) == 0
