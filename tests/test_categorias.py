"""Testes das categorias: o prestador cria a sua, sem gerar duplicadas."""


def criar(client, nome, headers):
    return client.post("/categorias", json={"nome": nome}, headers=headers)


def test_prestador_cria_categoria(client, prestador_logado):
    _, headers = prestador_logado
    resposta = criar(client, "Pintura", headers)
    assert resposta.status_code == 201
    assert resposta.json()["nome"] == "Pintura"
    assert [c["nome"] for c in client.get("/categorias").json()] == ["Pintura"]


def test_nome_e_arrumado_antes_de_salvar(client, prestador_logado):
    _, headers = prestador_logado
    resposta = criar(client, "   montagem   de  móveis ", headers)
    assert resposta.json()["nome"] == "Montagem de móveis"


def test_nome_parecido_devolve_a_categoria_que_ja_existe(client, prestador_logado, categoria):
    # A fixture "categoria" já criou "Elétrica"
    _, headers = prestador_logado
    for parecido in ["elétrica", "ELETRICA", "  Eletrica  ", "Elétrica"]:
        resposta = criar(client, parecido, headers)
        assert resposta.status_code == 200, parecido  # 200 = nada novo foi criado
        assert resposta.json() == categoria
    assert len(client.get("/categorias").json()) == 1


def test_qualquer_conta_cria_categoria(client, cliente_logado):
    # Conta única: quem ainda não oferece nada cria a categoria ao cadastrar o 1º serviço
    _, headers = cliente_logado
    assert criar(client, "Pintura", headers).status_code == 201


def test_sem_login_nao_cria_categoria(client):
    assert client.post("/categorias", json={"nome": "Pintura"}).status_code == 401


def test_nome_so_com_espacos_e_recusado(client, prestador_logado):
    _, headers = prestador_logado
    assert criar(client, "     ", headers).status_code == 422


def test_categoria_criada_ja_serve_para_cadastrar_servico(client, prestador_logado):
    _, headers = prestador_logado
    categoria = criar(client, "Jardinagem", headers).json()
    resposta = client.post("/servicos", headers=headers, json={
        "titulo": "Poda de árvores",
        "preco": "200.00",
        "unidade_preco": "por_servico",
        "categoria_id": categoria["id"],
    })
    assert resposta.status_code == 201
    assert resposta.json()["categoria"]["nome"] == "Jardinagem"
