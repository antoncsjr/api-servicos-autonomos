"""
Fotos do pedido: o cliente mostra o que precisa ser feito (até 3).
Privadas: só o cliente e o profissional do pedido veem.
"""
from tests.conftest import PNG_1PX, levar_ate_em_andamento
from tests.test_lgpd import excluir_conta


def mandar_fotos(client, pedido_id, headers, quantas=1, tipo="image/png"):
    arquivos = [("fotos", (f"foto{i}.png", PNG_1PX, tipo)) for i in range(quantas)]
    return client.post(f"/pedidos/{pedido_id}/fotos", files=arquivos, headers=headers)


def test_cliente_manda_e_os_dois_veem(client, pedido, cliente_logado, prestador_logado):
    resposta = mandar_fotos(client, pedido["id"], cliente_logado[1], 2)
    assert resposta.status_code == 200, resposta.text
    fotos = resposta.json()["fotos"]
    assert len(fotos) == 2

    visto = client.get(f"/pedidos/{pedido['id']}", headers=prestador_logado[1]).json()
    assert [f["id"] for f in visto["fotos"]] == [f["id"] for f in fotos]
    foto = client.get(fotos[0]["url"], headers=prestador_logado[1])
    assert foto.status_code == 200 and foto.content == PNG_1PX
    assert "private" in foto.headers["cache-control"]


def test_quem_nao_e_do_pedido_nao_ve(client, pedido, cliente_logado, criar_usuario, login):
    url = mandar_fotos(client, pedido["id"], cliente_logado[1]).json()["fotos"][0]["url"]
    criar_usuario("cliente", email="outra@teste.com")
    assert client.get(url, headers=login("outra@teste.com")).status_code == 404
    assert client.get(url).status_code == 401


def test_no_maximo_3(client, pedido, cliente_logado):
    assert mandar_fotos(client, pedido["id"], cliente_logado[1], 2).status_code == 200
    assert mandar_fotos(client, pedido["id"], cliente_logado[1], 2).status_code == 422
    assert mandar_fotos(client, pedido["id"], cliente_logado[1], 1).status_code == 200


def test_so_o_cliente_e_antes_de_comecar(client, pedido, cliente_logado, prestador_logado):
    assert mandar_fotos(client, pedido["id"], prestador_logado[1]).status_code == 403
    levar_ate_em_andamento(client, pedido["id"], prestador_logado[1], cliente_logado[1])
    assert mandar_fotos(client, pedido["id"], cliente_logado[1]).status_code == 409


def test_recusa_o_que_nao_e_imagem(client, pedido, cliente_logado):
    arquivos = [("fotos", ("nota.txt", b"nao sou imagem", "text/plain"))]
    resposta = client.post(f"/pedidos/{pedido['id']}/fotos", files=arquivos, headers=cliente_logado[1])
    assert resposta.status_code == 415
    assert client.get(f"/pedidos/{pedido['id']}", headers=cliente_logado[1]).json()["fotos"] == []


def test_excluir_conta_apaga_as_fotos(client, pedido, cliente_logado, prestador_logado):
    url = mandar_fotos(client, pedido["id"], cliente_logado[1]).json()["fotos"][0]["url"]
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "cancelado"}, headers=cliente_logado[1])
    assert excluir_conta(client, cliente_logado[1]).status_code == 204
    assert client.get(f"/pedidos/{pedido['id']}", headers=prestador_logado[1]).json()["fotos"] == []
    assert client.get(url, headers=prestador_logado[1]).status_code == 404
