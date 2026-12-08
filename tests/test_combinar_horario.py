"""
Combinar o horário: o cliente SUGERE o começo, o profissional pode propor
outro dia/hora com a duração certa, e o cliente aceita ou recusa.
E, se o trabalho passar do previsto, o profissional estende o tempo.
"""
from datetime import datetime, timedelta

from app import models
from tests.conftest import levar_ate_em_andamento, mudar_status

DEPOIS_DE_AMANHA_8H = (datetime.now() + timedelta(days=2)).replace(hour=8, minute=0, second=0, microsecond=0)


def propor(client, pedido_id, headers, quando=DEPOIS_DE_AMANHA_8H, duracao=480):
    return client.post(
        f"/pedidos/{pedido_id}/horario", headers=headers,
        json={"data": quando.isoformat(), "duracao_minutos": duracao},
    )


def responder(client, pedido_id, headers, aceitar):
    return client.post(f"/pedidos/{pedido_id}/horario/responder", json={"aceitar": aceitar}, headers=headers)


def estender(client, pedido_id, headers, minutos):
    return client.post(f"/pedidos/{pedido_id}/estender", json={"minutos": minutos}, headers=headers)


def pedir(client, servico_id, headers, quando):
    return client.post("/pedidos", headers=headers, json={
        "servico_id": servico_id, "data_desejada": quando.isoformat(), "endereco": "Rua das Flores, 123",
    })


def test_propor_e_aceitar(client, pedido, prestador_logado, cliente_logado, db):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado

    resposta = propor(client, pedido["id"], headers_prestador)
    assert resposta.status_code == 200, resposta.text
    dados = resposta.json()
    assert dados["horario_proposto"] == DEPOIS_DE_AMANHA_8H.isoformat()
    assert dados["duracao_proposta"] == 480 and dados["horario_aceito"] is None
    assert dados["data_desejada"] == pedido["data_desejada"]  # nada muda antes do cliente aceitar
    aviso = db.query(models.Notificacao).filter_by(tipo="horario_proposto").one()
    assert aviso.usuario_id == pedido["cliente"]["id"]

    # Com proposta esperando resposta, o profissional não "aceita" o pedido direto
    assert mudar_status(client, pedido["id"], "aceito", headers_prestador).status_code == 409

    resposta = responder(client, pedido["id"], headers_cliente, True)
    assert resposta.status_code == 200, resposta.text
    dados = resposta.json()
    assert dados["data_desejada"] == DEPOIS_DE_AMANHA_8H.isoformat()
    assert dados["duracao_minutos"] == 480 and dados["horario_aceito"] is True
    assert db.query(models.Notificacao).filter_by(tipo="horario_aceito").count() == 1
    # Depois de combinado, o profissional aceita normalmente
    assert mudar_status(client, pedido["id"], "aceito", headers_prestador).status_code == 200


def test_recusar_mantem_o_horario(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    propor(client, pedido["id"], headers_prestador)
    dados = responder(client, pedido["id"], headers_cliente, False).json()
    assert dados["horario_aceito"] is False
    assert dados["data_desejada"] == pedido["data_desejada"] and dados["duracao_minutos"] == 60
    # Não dá para responder de novo; o profissional pode propor outro
    assert responder(client, pedido["id"], headers_cliente, True).status_code == 409
    assert propor(client, pedido["id"], headers_prestador, duracao=120).json()["horario_aceito"] is None


def test_quem_pode_o_que(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    assert propor(client, pedido["id"], headers_cliente).status_code == 403  # só o profissional propõe
    assert responder(client, pedido["id"], headers_cliente, True).status_code == 409  # nada para responder
    propor(client, pedido["id"], headers_prestador)
    assert responder(client, pedido["id"], headers_prestador, True).status_code == 403  # só o cliente responde


def test_proposta_invalida(client, pedido, prestador_logado):
    _, headers = prestador_logado
    ontem = datetime.now() - timedelta(days=1)
    assert propor(client, pedido["id"], headers, quando=ontem).status_code == 422
    assert propor(client, pedido["id"], headers, duracao=45).status_code == 422
    assert propor(client, pedido["id"], headers, quando=DEPOIS_DE_AMANHA_8H.replace(minute=7)).status_code == 422
    # Termina depois da meia-noite
    assert propor(client, pedido["id"], headers, quando=DEPOIS_DE_AMANHA_8H.replace(hour=20)).status_code == 409
    longe = DEPOIS_DE_AMANHA_8H + timedelta(days=120)
    assert propor(client, pedido["id"], headers, quando=longe).status_code == 409


def test_proposta_nao_pode_bater_em_outro_pedido(
    client, servico, pedido, prestador_logado, cliente_logado, criar_usuario, login,
):
    _, headers_prestador = prestador_logado
    criar_usuario("cliente", email="bia@teste.com")
    headers_bia = login("bia@teste.com")
    assert pedir(client, servico["id"], headers_bia, DEPOIS_DE_AMANHA_8H.replace(hour=14)).status_code == 201
    # Das 8h às 16h bateria no pedido da Bia às 14h
    assert propor(client, pedido["id"], headers_prestador).status_code == 409
    assert propor(client, pedido["id"], headers_prestador, duracao=360).status_code == 200  # 8h às 14h: encosta


def test_horario_ocupado_entre_proposta_e_resposta(
    client, servico, pedido, prestador_logado, cliente_logado, criar_usuario, login,
):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    propor(client, pedido["id"], headers_prestador, duracao=120)
    criar_usuario("cliente", email="bia@teste.com")
    pedir(client, servico["id"], login("bia@teste.com"), DEPOIS_DE_AMANHA_8H.replace(hour=9))
    assert responder(client, pedido["id"], headers_cliente, True).status_code == 409


def test_estender_o_tempo(client, pedido, prestador_logado, cliente_logado, db):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    assert estender(client, pedido["id"], headers_prestador, 60).status_code == 409  # ainda pendente
    levar_ate_em_andamento(client, pedido["id"], headers_prestador, headers_cliente)

    assert estender(client, pedido["id"], headers_cliente, 60).status_code == 403
    assert estender(client, pedido["id"], headers_prestador, 45).status_code == 422
    resposta = estender(client, pedido["id"], headers_prestador, 120)
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["duracao_minutos"] == 180
    assert db.query(models.Notificacao).filter_by(tipo="tempo_estendido").one().usuario_id == pedido["cliente"]["id"]
    # No máximo 12 horas
    assert estender(client, pedido["id"], headers_prestador, 480).status_code == 200
    assert estender(client, pedido["id"], headers_prestador, 90).status_code == 409  # 660 + 90 > 720


def test_estender_nao_pode_bater_em_outro_pedido(
    client, servico, prestador_logado, cliente_logado, criar_usuario, login,
):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    pedido = pedir(client, servico["id"], headers_cliente, DEPOIS_DE_AMANHA_8H).json()
    mudar_status(client, pedido["id"], "aceito", headers_prestador)
    criar_usuario("cliente", email="bia@teste.com")
    pedir(client, servico["id"], login("bia@teste.com"), DEPOIS_DE_AMANHA_8H.replace(hour=10))
    assert estender(client, pedido["id"], headers_prestador, 60).status_code == 200  # até +2h: encosta
    assert estender(client, pedido["id"], headers_prestador, 30).status_code == 409
