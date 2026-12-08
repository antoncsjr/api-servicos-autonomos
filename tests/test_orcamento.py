"""
Orçamento: com o pedido pendente, o profissional propõe um valor e o cliente
aceita (o pedido vira "aceito" com esse preço) ou recusa.
"""
from decimal import Decimal

from app import models
from tests.conftest import AMANHA, abrir_agenda, mudar_status, pagar

ORCAMENTO = {"valor": "850.00", "descricao": "Pintura de 2 quartos com tinta acrílica, material incluso, 3 dias"}


def enviar(client, pedido_id, headers, dados=ORCAMENTO):
    return client.post(f"/pedidos/{pedido_id}/orcamento", json=dados, headers=headers)


def responder(client, pedido_id, headers, aceitar):
    return client.post(f"/pedidos/{pedido_id}/orcamento/responder", json={"aceitar": aceitar}, headers=headers)


def test_enviar_e_aceitar(client, pedido, prestador_logado, cliente_logado, db):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado

    resposta = enviar(client, pedido["id"], headers_prestador)
    assert resposta.status_code == 200, resposta.text
    dados = resposta.json()
    assert dados["status"] == "pendente"
    assert Decimal(dados["orcamento_valor"]) == Decimal("850.00")
    assert dados["orcamento_aceito"] is None
    # O aviso não leva o valor (passa pela Apple/Google)
    aviso = db.query(models.Notificacao).filter_by(tipo="orcamento_recebido").one()
    assert "850" not in aviso.texto

    resposta = responder(client, pedido["id"], headers_cliente, True)
    assert resposta.status_code == 200, resposta.text
    dados = resposta.json()
    assert dados["status"] == "aceito"
    assert dados["orcamento_aceito"] is True
    # O preço do pedido passa a ser o do orçamento, com a taxa (5%) recalculada
    assert Decimal(dados["preco_no_pedido"]) == Decimal("850.00")
    assert Decimal(dados["valor_taxa"]) == Decimal("42.50")
    assert Decimal(dados["valor_prestador"]) == Decimal("807.50")


def test_pagamento_usa_o_valor_do_orcamento(client, pedido, prestador_logado, cliente_logado, db):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    enviar(client, pedido["id"], headers_prestador)
    responder(client, pedido["id"], headers_cliente, True)
    pagar(client, pedido["id"], headers_cliente)
    pagamento = db.query(models.Pagamento).filter_by(pedido_id=pedido["id"]).one()
    assert pagamento.valor == Decimal("850.00")


def test_recusar_e_mandar_outro(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    enviar(client, pedido["id"], headers_prestador)
    dados = responder(client, pedido["id"], headers_cliente, False).json()
    assert dados["status"] == "pendente" and dados["orcamento_aceito"] is False

    # Responder de novo o mesmo orçamento: não
    assert responder(client, pedido["id"], headers_cliente, True).status_code == 409

    # Novo valor: volta a esperar resposta
    novo = enviar(client, pedido["id"], headers_prestador, {**ORCAMENTO, "valor": "700.00"}).json()
    assert novo["orcamento_aceito"] is None
    assert responder(client, pedido["id"], headers_cliente, True).json()["preco_no_pedido"] == "700.00"


def test_so_o_prestador_envia_e_so_o_cliente_responde(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    assert enviar(client, pedido["id"], headers_cliente).status_code == 403
    enviar(client, pedido["id"], headers_prestador)
    assert responder(client, pedido["id"], headers_prestador, True).status_code == 403


def test_quem_nao_participa_recebe_404(client, pedido, criar_usuario, login):
    criar_usuario("cliente", email="intrusa@teste.com")
    headers = login("intrusa@teste.com")
    assert enviar(client, pedido["id"], headers).status_code == 404


def test_responder_sem_orcamento(client, pedido, cliente_logado):
    _, headers = cliente_logado
    assert responder(client, pedido["id"], headers, True).status_code == 409


def test_so_com_pedido_pendente(client, pedido, prestador_logado):
    _, headers = prestador_logado
    mudar_status(client, pedido["id"], "aceito", headers)
    assert enviar(client, pedido["id"], headers).status_code == 409


def test_com_orcamento_esperando_o_prestador_nao_aceita_direto(client, pedido, prestador_logado):
    _, headers = prestador_logado
    enviar(client, pedido["id"], headers)
    resposta = mudar_status(client, pedido["id"], "aceito", headers)
    assert resposta.status_code == 409
    assert "orçamento" in resposta.json()["detail"]
    # Recusar o pedido continua possível
    assert mudar_status(client, pedido["id"], "recusado", headers).status_code == 200


def test_servico_sob_orcamento_so_aceita_por_orcamento(client, prestador_logado, cliente_logado, categoria):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    abrir_agenda(client, headers_prestador)
    servico = client.post("/servicos", headers=headers_prestador, json={
        "titulo": "Pintura de apartamento", "preco": "300.00", "unidade_preco": "sob_orcamento",
        "categoria_id": categoria["id"],
    }).json()
    pedido = client.post("/pedidos", headers=headers_cliente, json={
        "servico_id": servico["id"], "data_desejada": AMANHA, "endereco": "Rua das Flores, 123",
        "observacoes": "Apartamento de 2 quartos, paredes com mofo",
    }).json()
    assert mudar_status(client, pedido["id"], "aceito", headers_prestador).status_code == 409
    enviar(client, pedido["id"], headers_prestador)
    assert responder(client, pedido["id"], headers_cliente, True).json()["status"] == "aceito"


def test_validacoes(client, pedido, prestador_logado):
    _, headers = prestador_logado
    assert enviar(client, pedido["id"], headers, {**ORCAMENTO, "valor": "0"}).status_code == 422
    assert enviar(client, pedido["id"], headers, {**ORCAMENTO, "valor": "1000000.00"}).status_code == 422
    assert enviar(client, pedido["id"], headers, {**ORCAMENTO, "descricao": "  curta   "}).status_code == 422
    assert enviar(client, pedido["id"], headers, {**ORCAMENTO, "valor": "10.555"}).status_code == 422


def test_bloqueio_impede_orcamento(client, pedido, prestador_logado, cliente_logado):
    joao, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    enviar(client, pedido["id"], headers_prestador)
    client.put(f"/me/bloqueios/{joao['id']}", headers=headers_cliente)
    assert responder(client, pedido["id"], headers_cliente, True).status_code == 403
    assert enviar(client, pedido["id"], headers_prestador).status_code == 403


def test_avisos_para_o_prestador(client, pedido, prestador_logado, cliente_logado, db):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    enviar(client, pedido["id"], headers_prestador)
    responder(client, pedido["id"], headers_cliente, False)
    enviar(client, pedido["id"], headers_prestador)
    responder(client, pedido["id"], headers_cliente, True)
    tipos = [n.tipo for n in db.query(models.Notificacao).order_by(models.Notificacao.id)]
    assert tipos.count("orcamento_recebido") == 2
    assert "orcamento_recusado" in tipos and "orcamento_aceito" in tipos
