"""
O profissional avalia o cliente (só a nota). Outros profissionais veem a média
do cliente no pedido; o cliente não vê a nota de cada pedido (só na exportação).
"""
from app import models
from tests.conftest import AMANHA
from tests.test_lgpd import excluir_conta


def avaliar_cliente(client, pedido_id, headers, nota=4):
    return client.post(f"/pedidos/{pedido_id}/avaliacao-cliente", json={"nota": nota}, headers=headers)


def ver(client, pedido_id, headers):
    return client.get(f"/pedidos/{pedido_id}", headers=headers).json()


def test_profissional_avalia_e_ve_a_reputacao(client, pedido_concluido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    antes = ver(client, pedido_concluido["id"], headers_prestador)
    assert antes["reputacao_cliente"] == {"media": None, "total": 0}  # cliente novo

    resposta = avaliar_cliente(client, pedido_concluido["id"], headers_prestador, 4)
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["nota_cliente"] == 4
    assert resposta.json()["reputacao_cliente"] == {"media": 4.0, "total": 1}

    # Uma vez só
    assert avaliar_cliente(client, pedido_concluido["id"], headers_prestador, 5).status_code == 409


def test_cliente_nao_ve_a_nota_nem_avalia_a_si_mesmo(client, pedido_concluido, prestador_logado, cliente_logado):
    avaliar_cliente(client, pedido_concluido["id"], prestador_logado[1], 2)
    visto = ver(client, pedido_concluido["id"], cliente_logado[1])
    assert visto["nota_cliente"] is None and visto["reputacao_cliente"] is None
    assert avaliar_cliente(client, pedido_concluido["id"], cliente_logado[1]).status_code == 403


def test_so_depois_de_concluido(client, pedido, prestador_logado):
    assert avaliar_cliente(client, pedido["id"], prestador_logado[1]).status_code == 409


def test_nota_entre_1_e_5(client, pedido_concluido, prestador_logado):
    assert avaliar_cliente(client, pedido_concluido["id"], prestador_logado[1], 0).status_code == 422
    assert avaliar_cliente(client, pedido_concluido["id"], prestador_logado[1], 6).status_code == 422


def test_novo_pedido_mostra_a_reputacao_ao_profissional(client, pedido_concluido, servico, prestador_logado, cliente_logado):
    avaliar_cliente(client, pedido_concluido["id"], prestador_logado[1], 5)
    novo = client.post("/pedidos", headers=cliente_logado[1], json={
        "servico_id": servico["id"], "data_desejada": AMANHA.replace("T10:", "T14:"), "endereco": "Rua das Flores, 123",
    })
    assert novo.status_code == 201, novo.text
    assert ver(client, novo.json()["id"], prestador_logado[1])["reputacao_cliente"] == {"media": 5.0, "total": 1}


def test_exporta_e_apaga_com_a_conta(client, pedido_concluido, prestador_logado, cliente_logado, db):
    avaliar_cliente(client, pedido_concluido["id"], prestador_logado[1], 3)
    exportado = client.get("/me/exportar", headers=cliente_logado[1]).json()
    assert exportado["notas_recebidas_como_cliente"][0]["nota"] == 3
    assert excluir_conta(client, cliente_logado[1]).status_code == 204
    db.expire_all()
    assert db.get(models.Pedido, pedido_concluido["id"]).nota_cliente is None
