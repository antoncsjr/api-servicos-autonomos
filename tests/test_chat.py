"""Testes do chat do pedido."""
from tests.conftest import SENHA_PADRAO, mudar_status


def enviar(client, pedido_id, texto, headers):
    return client.post(f"/pedidos/{pedido_id}/mensagens", json={"texto": texto}, headers=headers)


def ler(client, pedido_id, headers, **params):
    return client.get(f"/pedidos/{pedido_id}/mensagens", params=params, headers=headers)


def nao_lidas(client, headers):
    return client.get("/me/mensagens-nao-lidas", headers=headers).json()


def test_cliente_e_prestador_conversam(client, pedido, cliente_logado, prestador_logado):
    ana, headers_ana = cliente_logado
    joao, headers_joao = prestador_logado

    resposta = enviar(client, pedido["id"], "Oi! Dá para ser de manhã?", headers_ana)
    assert resposta.status_code == 201
    assert resposta.json()["autor_id"] == ana["id"]
    assert resposta.json()["lida_em"] is None
    enviar(client, pedido["id"], "Dá sim, às 9h.", headers_joao)

    conversa = ler(client, pedido["id"], headers_joao).json()

    assert [m["texto"] for m in conversa] == ["Oi! Dá para ser de manhã?", "Dá sim, às 9h."]
    assert [m["autor_id"] for m in conversa] == [ana["id"], joao["id"]]


def test_mensagem_tem_espacos_tirados_e_nao_pode_ser_vazia(client, pedido, cliente_logado):
    _, headers = cliente_logado
    assert enviar(client, pedido["id"], "   oi   ", headers).json()["texto"] == "oi"
    assert enviar(client, pedido["id"], "    ", headers).status_code == 422
    assert enviar(client, pedido["id"], "x" * 2001, headers).status_code == 422


def test_quem_nao_participa_nao_ve_nem_escreve(client, pedido, cliente_logado, criar_usuario, login):
    _, headers_ana = cliente_logado
    enviar(client, pedido["id"], "Endereço: Rua das Flores, 123", headers_ana)
    criar_usuario("cliente", email="intrusa@teste.com")
    headers_intrusa = login("intrusa@teste.com")

    # 404 (e não 403): a intrusa nem descobre que o pedido existe
    assert ler(client, pedido["id"], headers_intrusa).status_code == 404
    assert enviar(client, pedido["id"], "oi", headers_intrusa).status_code == 404
    assert client.post(f"/pedidos/{pedido['id']}/mensagens/lidas", headers=headers_intrusa).status_code == 404


def test_chat_exige_login(client, pedido):
    assert client.get(f"/pedidos/{pedido['id']}/mensagens").status_code == 401


def test_depois_de_traz_so_as_novas(client, pedido, cliente_logado):
    _, headers = cliente_logado
    primeira = enviar(client, pedido["id"], "1", headers).json()
    enviar(client, pedido["id"], "2", headers)
    enviar(client, pedido["id"], "3", headers)

    novas = ler(client, pedido["id"], headers, depois_de=primeira["id"]).json()

    assert [m["texto"] for m in novas] == ["2", "3"]


def test_nao_lidas_e_marcar_como_lidas(client, pedido, cliente_logado, prestador_logado):
    _, headers_ana = cliente_logado
    _, headers_joao = prestador_logado
    enviar(client, pedido["id"], "Oi", headers_ana)
    enviar(client, pedido["id"], "Tudo bem?", headers_ana)

    # Para o João: 2 não lidas. Para a Ana: 0 (as dela não contam para ela)
    assert nao_lidas(client, headers_joao) == {
        "total": 2, "por_pedido": [{"pedido_id": pedido["id"], "quantidade": 2}],
    }
    assert nao_lidas(client, headers_ana)["total"] == 0

    # Ler (GET) NÃO marca como lida: só a rota própria marca
    ler(client, pedido["id"], headers_joao)
    assert nao_lidas(client, headers_joao)["total"] == 2

    assert client.post(f"/pedidos/{pedido['id']}/mensagens/lidas", headers=headers_joao).status_code == 204

    assert nao_lidas(client, headers_joao)["total"] == 0
    # A Ana vê que o João leu (os "dois risquinhos")
    assert all(m["lida_em"] for m in ler(client, pedido["id"], headers_ana).json())


def test_marcar_como_lidas_nao_marca_as_minhas(client, pedido, cliente_logado, prestador_logado):
    _, headers_ana = cliente_logado
    _, headers_joao = prestador_logado
    enviar(client, pedido["id"], "Oi", headers_ana)

    # A própria Ana abrir a conversa não faz o João "ter lido"
    client.post(f"/pedidos/{pedido['id']}/mensagens/lidas", headers=headers_ana)

    assert nao_lidas(client, headers_joao)["total"] == 1


def test_conversa_fecha_quando_pedido_e_cancelado(client, pedido, cliente_logado, prestador_logado):
    _, headers_ana = cliente_logado
    enviar(client, pedido["id"], "Vou precisar cancelar", headers_ana)
    mudar_status(client, pedido["id"], "cancelado", headers_ana)

    resposta = enviar(client, pedido["id"], "Mais alguma coisa", headers_ana)

    assert resposta.status_code == 409
    # O histórico continua visível
    assert len(ler(client, pedido["id"], headers_ana).json()) == 1


def test_conversa_continua_depois_de_concluido(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado
    assert enviar(client, pedido_concluido["id"], "Obrigada, ficou ótimo!", headers).status_code == 201


def test_mensagens_entram_na_exportacao_lgpd(client, pedido, cliente_logado):
    _, headers = cliente_logado
    enviar(client, pedido["id"], "Oi", headers)

    exportacao = client.get("/me/exportar", headers=headers).json()

    assert [m["texto"] for m in exportacao["mensagens_enviadas"]] == ["Oi"]


def test_excluir_conta_apaga_o_texto_das_mensagens(client, pedido_concluido, cliente_logado, prestador_logado):
    _, headers_ana = cliente_logado
    _, headers_joao = prestador_logado
    enviar(client, pedido_concluido["id"], "Meu telefone é 81 98888-8888", headers_ana)
    enviar(client, pedido_concluido["id"], "Anotado!", headers_joao)

    resposta = client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers_ana)
    assert resposta.status_code == 204

    conversa = ler(client, pedido_concluido["id"], headers_joao).json()
    assert [m["texto"] for m in conversa] == ["[mensagem apagada]", "Anotado!"]
