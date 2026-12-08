"""
Testes de integração dos pedidos: o fluxo completo pela API.
As fixtures servico, cliente_logado e pedido estão no conftest.py.
"""
from datetime import datetime, timedelta

from tests.conftest import AMANHA, abrir_agenda, mudar_status, pagar

ONTEM = (datetime.now() - timedelta(days=1)).replace(microsecond=0).isoformat()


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


def test_ninguem_contrata_o_proprio_servico(client, servico, prestador_logado):
    _, headers = prestador_logado

    resposta = client.post("/pedidos", headers=headers, json={
        "servico_id": servico["id"], "data_desejada": AMANHA, "endereco": "Rua das Flores, 123",
    })

    assert resposta.status_code == 400
    assert "próprio serviço" in resposta.json()["detail"]


def test_prestador_tambem_contrata_e_vira_cliente_daquele_pedido(
    client, servico, prestador_logado, criar_usuario, login, categoria,
):
    # Maria oferece faxina; João (eletricista) contrata a Maria
    criar_usuario("prestador", email="maria@teste.com")
    headers_maria = login("maria@teste.com")
    abrir_agenda(client, headers_maria)
    faxina = client.post("/servicos", headers=headers_maria, json={
        "titulo": "Faxina completa", "preco": "150.00", "unidade_preco": "por_servico",
        "categoria_id": categoria["id"],
    }).json()
    _, headers_joao = prestador_logado

    pedido = client.post("/pedidos", headers=headers_joao, json={
        "servico_id": faxina["id"], "data_desejada": AMANHA, "endereco": "Rua A, 10",
    })

    assert pedido.status_code == 201
    # Neste pedido João é o CLIENTE: ele não consegue aceitar o próprio pedido
    assert mudar_status(client, pedido.json()["id"], "aceito", headers_joao).status_code == 403
    assert mudar_status(client, pedido.json()["id"], "aceito", headers_maria).status_code == 200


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
def test_fluxo_completo_ate_concluido(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado

    assert mudar_status(client, pedido["id"], "aceito", headers_prestador).json()["status"] == "aceito"
    pagar(client, pedido["id"], headers_cliente)
    codigo = client.get(f"/pedidos/{pedido['id']}", headers=headers_cliente).json()["codigo_inicio"]
    iniciado = client.post(f"/pedidos/{pedido['id']}/iniciar", json={"codigo": codigo}, headers=headers_prestador)
    assert iniciado.json()["status"] == "em_andamento"
    assert iniciado.json()["iniciado_em"]
    terminado = mudar_status(client, pedido["id"], "aguardando_confirmacao", headers_prestador)
    assert terminado.json()["status"] == "aguardando_confirmacao"
    assert terminado.json()["prazo_confirmacao"]
    concluido = mudar_status(client, pedido["id"], "concluido", headers_cliente)
    assert concluido.json()["status"] == "concluido"
    assert concluido.json()["concluido_automaticamente"] is False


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


def test_pedido_concluido_nao_muda_mais(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado

    resposta = mudar_status(client, pedido_concluido["id"], "cancelado", headers)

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
