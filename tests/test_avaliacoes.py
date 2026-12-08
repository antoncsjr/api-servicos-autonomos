"""Testes das avaliações e da média do prestador."""
import pytest

from tests.conftest import AMANHA, abrir_agenda, levar_ate_em_andamento, mudar_status


def avaliar(client, pedido_id, headers, nota=5, comentario="Excelente!", pontos_fortes=None):
    return client.post(
        f"/pedidos/{pedido_id}/avaliacao",
        json={"nota": nota, "comentario": comentario, "pontos_fortes": pontos_fortes or []},
        headers=headers,
    )


def concluir_novo_pedido(client, servico_id, headers_cliente, headers_prestador):
    """Cria um pedido e leva até concluído. Útil para ter várias avaliações."""
    pedido = client.post("/pedidos", headers=headers_cliente, json={
        "servico_id": servico_id, "data_desejada": AMANHA, "endereco": "Rua das Flores, 123",
    }).json()
    levar_ate_em_andamento(client, pedido["id"], headers_prestador, headers_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", headers_prestador)
    mudar_status(client, pedido["id"], "concluido", headers_cliente)
    return pedido


# ---------- Avaliar ----------
def test_cliente_avalia_pedido_concluido(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado

    resposta = avaliar(client, pedido_concluido["id"], headers, nota=5, comentario="Muito caprichoso")

    assert resposta.status_code == 201
    corpo = resposta.json()
    assert corpo["nota"] == 5
    assert corpo["comentario"] == "Muito caprichoso"
    assert corpo["autor"] == {"nome": "Usuário Teste"}  # só o nome, sem dados pessoais


def test_nao_avalia_pedido_que_nao_foi_concluido(client, pedido, cliente_logado):
    _, headers = cliente_logado

    resposta = avaliar(client, pedido["id"], headers)

    assert resposta.status_code == 409


def test_nao_avalia_o_mesmo_pedido_duas_vezes(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado
    avaliar(client, pedido_concluido["id"], headers)

    resposta = avaliar(client, pedido_concluido["id"], headers)

    assert resposta.status_code == 409


def test_prestador_nao_avalia_o_proprio_pedido(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado

    resposta = avaliar(client, pedido_concluido["id"], headers)

    assert resposta.status_code == 403


def test_quem_nao_participa_nao_avalia(client, pedido_concluido, criar_usuario, login):
    criar_usuario("cliente", email="carlos@teste.com")

    resposta = avaliar(client, pedido_concluido["id"], login("carlos@teste.com"))

    assert resposta.status_code == 404


def test_avaliar_sem_login_retorna_401(client, pedido_concluido):
    resposta = client.post(f"/pedidos/{pedido_concluido['id']}/avaliacao", json={"nota": 5})

    assert resposta.status_code == 401


@pytest.mark.parametrize("nota", [0, 6, -1])
def test_nota_fora_de_1_a_5_e_recusada(client, pedido_concluido, cliente_logado, nota):
    _, headers = cliente_logado

    resposta = avaliar(client, pedido_concluido["id"], headers, nota=nota)

    assert resposta.status_code == 422


def test_comentario_e_opcional(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado

    resposta = client.post(f"/pedidos/{pedido_concluido['id']}/avaliacao", json={"nota": 4}, headers=headers)

    assert resposta.status_code == 201
    assert resposta.json()["comentario"] is None


# ---------- Pontos fortes ----------
def test_avaliacao_com_pontos_fortes(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado

    resposta = avaliar(client, pedido_concluido["id"], headers, pontos_fortes=["pontualidade", "capricho"])

    assert resposta.status_code == 201
    assert resposta.json()["pontos_fortes"] == ["pontualidade", "capricho"]


def test_pedido_mostra_se_ja_foi_avaliado(client, pedido_concluido, cliente_logado, prestador_logado):
    """O app usa este campo para decidir entre o botão "Avaliar" e a avaliação pronta."""
    _, headers_cliente = cliente_logado
    url = f"/pedidos/{pedido_concluido['id']}"

    assert client.get(url, headers=headers_cliente).json()["avaliacao"] is None

    avaliar(client, pedido_concluido["id"], headers_cliente, nota=4, pontos_fortes=["capricho"])

    avaliacao = client.get(url, headers=headers_cliente).json()["avaliacao"]
    assert avaliacao["nota"] == 4
    assert avaliacao["pontos_fortes"] == ["capricho"]
    # O prestador também vê a avaliação, na lista de pedidos recebidos
    lista_prestador = client.get("/pedidos", headers=prestador_logado[1]).json()
    assert lista_prestador[0]["avaliacao"]["nota"] == 4


def test_pontos_fortes_sao_opcionais(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado

    resposta = client.post(f"/pedidos/{pedido_concluido['id']}/avaliacao", json={"nota": 5}, headers=headers)

    assert resposta.json()["pontos_fortes"] == []


def test_no_maximo_3_pontos_fortes(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado

    resposta = avaliar(
        client, pedido_concluido["id"], headers,
        pontos_fortes=["pontualidade", "capricho", "educacao", "limpeza"],
    )

    assert resposta.status_code == 422


def test_ponto_forte_que_nao_existe_e_recusado(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado

    resposta = avaliar(client, pedido_concluido["id"], headers, pontos_fortes=["voa_baixo"])

    assert resposta.status_code == 422


def test_ponto_forte_repetido_conta_uma_vez(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado

    resposta = avaliar(client, pedido_concluido["id"], headers, pontos_fortes=["capricho", "capricho"])

    assert resposta.status_code == 201
    assert resposta.json()["pontos_fortes"] == ["capricho"]


def test_pontos_fortes_mais_citados_do_prestador(client, servico, cliente_logado, prestador_logado):
    prestador, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    elogios = [
        ["pontualidade", "capricho"],
        ["pontualidade"],
        ["pontualidade", "educacao"],
    ]
    for pontos in elogios:
        pedido = concluir_novo_pedido(client, servico["id"], headers_cliente, headers_prestador)
        avaliar(client, pedido["id"], headers_cliente, pontos_fortes=pontos)

    corpo = client.get(f"/prestadores/{prestador['id']}/avaliacoes").json()

    assert corpo["pontos_fortes"] == [
        {"ponto_forte": "pontualidade", "quantidade": 3},  # mais citado primeiro
        {"ponto_forte": "capricho", "quantidade": 1},      # empate: ordem alfabética
        {"ponto_forte": "educacao", "quantidade": 1},
    ]


# ---------- Média do prestador ----------
def test_prestador_sem_avaliacoes(client, prestador_logado, servico):
    prestador, _ = prestador_logado

    resposta = client.get(f"/prestadores/{prestador['id']}/avaliacoes")

    assert resposta.status_code == 200
    assert resposta.json() == {
        "prestador_id": prestador["id"], "media": None, "total": 0, "pontos_fortes": [], "avaliacoes": [],
    }


def test_media_das_avaliacoes(client, servico, cliente_logado, prestador_logado):
    prestador, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    for nota in [5, 4, 4]:  # média = 4,333... -> arredondada para 4.3
        pedido = concluir_novo_pedido(client, servico["id"], headers_cliente, headers_prestador)
        avaliar(client, pedido["id"], headers_cliente, nota=nota)

    corpo = client.get(f"/prestadores/{prestador['id']}/avaliacoes").json()

    assert corpo["media"] == 4.3
    assert corpo["total"] == 3
    assert len(corpo["avaliacoes"]) == 3


def test_media_aparece_no_servico_e_no_perfil(client, servico, pedido_concluido, cliente_logado, prestador_logado):
    prestador, _ = prestador_logado
    avaliar(client, pedido_concluido["id"], cliente_logado[1], nota=5)

    no_servico = client.get(f"/servicos/{servico['id']}").json()["prestador"]
    no_perfil = client.get(f"/prestadores/{prestador['id']}").json()

    assert no_servico["media_avaliacoes"] == 5.0
    assert no_servico["total_avaliacoes"] == 1
    assert no_perfil["media_avaliacoes"] == 5.0


def test_avaliacoes_de_cliente_ou_inexistente_retorna_404(client, cliente_logado):
    cliente, _ = cliente_logado

    assert client.get(f"/prestadores/{cliente['id']}/avaliacoes").status_code == 404
    assert client.get("/prestadores/999/avaliacoes").status_code == 404


# ---------- Ordenação ----------
def test_ordenar_pelos_melhor_avaliados(client, categoria, criar_usuario, login, cliente_logado):
    """Três prestadores: um nota 3, um nota 5 e um sem avaliação."""
    _, headers_cliente = cliente_logado
    notas = {"regular@teste.com": 3, "otimo@teste.com": 5, "novato@teste.com": None}

    for email, nota in notas.items():
        criar_usuario("prestador", email=email)
        headers = login(email)
        abrir_agenda(client, headers)
        servico = client.post("/servicos", headers=headers, json={
            "titulo": f"Serviço de {email}", "preco": "100.00",
            "unidade_preco": "por_hora", "categoria_id": categoria["id"],
        }).json()
        if nota is not None:
            pedido = concluir_novo_pedido(client, servico["id"], headers_cliente, headers)
            avaliar(client, pedido["id"], headers_cliente, nota=nota)

    resposta = client.get("/servicos", params={"ordenar": "melhor_avaliados"})

    titulos = [s["titulo"] for s in resposta.json()]
    assert titulos == [
        "Serviço de otimo@teste.com",    # 5 estrelas
        "Serviço de regular@teste.com",  # 3 estrelas
        "Serviço de novato@teste.com",   # sem avaliação vai para o fim
    ]


def test_ordenacao_invalida_e_recusada(client):
    assert client.get("/servicos", params={"ordenar": "mais_baratos"}).status_code == 422
