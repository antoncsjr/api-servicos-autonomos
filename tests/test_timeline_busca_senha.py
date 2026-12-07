"""
Testes da timeline do Início, da busca por palavra-chave e da troca de senha.
"""
from tests.conftest import SENHA_PADRAO
from tests.test_perfil_prestador import enviar_foto_servico


def criar_servico(client, headers, categoria, titulo, descricao=None):
    resposta = client.post("/servicos", headers=headers, json={
        "titulo": titulo, "descricao": descricao, "preco": "100.00",
        "unidade_preco": "por_servico", "categoria_id": categoria["id"],
    })
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


# ---------- Timeline ----------
def test_timeline_mostra_so_servicos_com_foto(client, prestador_logado, servico, categoria):
    _, headers = prestador_logado
    criar_servico(client, headers, categoria, "Serviço sem foto")
    enviar_foto_servico(client, servico["id"], headers)

    itens = client.get("/timeline").json()

    assert [item["servico"]["id"] for item in itens] == [servico["id"]]
    assert len(itens[0]["servico"]["fotos"]) == 1
    assert itens[0]["servico"]["prestador"]["cidade"] == "Recife"
    assert itens[0]["ultima_foto_em"]


def test_servico_com_varias_fotos_aparece_uma_vez_so(client, prestador_logado, servico):
    _, headers = prestador_logado
    for _ in range(3):
        enviar_foto_servico(client, servico["id"], headers)

    itens = client.get("/timeline").json()

    assert len(itens) == 1
    assert len(itens[0]["servico"]["fotos"]) == 3


def test_timeline_filtra_pela_cidade(client, prestador_logado, servico, criar_usuario, login, categoria):
    _, headers_recife = prestador_logado  # o João é de Recife
    enviar_foto_servico(client, servico["id"], headers_recife)
    criar_usuario("prestador", email="maria@teste.com", cidade="Olinda")
    headers_olinda = login("maria@teste.com")
    do_olinda = criar_servico(client, headers_olinda, categoria, "Pintura")
    enviar_foto_servico(client, do_olinda["id"], headers_olinda)

    # ilike: "recife" minúsculo também acha "Recife"
    assert [i["servico"]["id"] for i in client.get("/timeline", params={"cidade": "recife"}).json()] == [servico["id"]]
    assert [i["servico"]["id"] for i in client.get("/timeline", params={"cidade": "Olinda"}).json()] == [do_olinda["id"]]
    assert len(client.get("/timeline").json()) == 2  # sem cidade: todas


def test_timeline_esconde_servico_pausado(client, prestador_logado, servico):
    _, headers = prestador_logado
    enviar_foto_servico(client, servico["id"], headers)
    client.patch(f"/servicos/{servico['id']}", json={"ativo": False}, headers=headers)

    assert client.get("/timeline").json() == []


def test_timeline_tem_paginas(client, prestador_logado, categoria):
    _, headers = prestador_logado
    for numero in range(3):
        novo = criar_servico(client, headers, categoria, f"Serviço {numero}")
        enviar_foto_servico(client, novo["id"], headers)

    pagina1 = client.get("/timeline", params={"limite": 2, "pagina": 1}).json()
    pagina2 = client.get("/timeline", params={"limite": 2, "pagina": 2}).json()

    assert len(pagina1) == 2
    assert len(pagina2) == 1
    ids = {i["servico"]["id"] for i in pagina1 + pagina2}
    assert len(ids) == 3  # nenhum repetido entre as páginas


# ---------- Busca por palavra-chave ----------
def test_busca_por_palavra_no_titulo_descricao_e_categoria(client, prestador_logado, categoria):
    _, headers = prestador_logado
    chuveiro = criar_servico(client, headers, categoria, "Instalação de chuveiro")
    tomada = criar_servico(client, headers, categoria, "Troca de tomadas", descricao="Padrão novo de 3 pinos")

    def buscar(q):
        return {s["id"] for s in client.get("/servicos", params={"q": q}).json()}

    assert buscar("CHUVEIRO") == {chuveiro["id"]}  # não liga para maiúsculas
    assert buscar("pinos") == {tomada["id"]}  # acha na descrição
    assert buscar("Elétrica") == {chuveiro["id"], tomada["id"]}  # acha pela categoria
    assert buscar("troca tomadas") == {tomada["id"]}  # todas as palavras precisam aparecer
    assert buscar("troca chuveiro") == set()
    assert buscar("jardim") == set()


def test_busca_por_nome_do_prestador(client, prestador_logado, servico):
    # O nome do usuário criado nos testes é "Usuário Teste"
    assert len(client.get("/servicos", params={"q": "teste"}).json()) == 1


def test_busca_com_porcentagem_nao_vira_curinga(client, prestador_logado, servico):
    # "%" sozinho, sem escapar, acharia TUDO
    assert client.get("/servicos", params={"q": "%"}).json() == []


def test_busca_junta_palavra_e_cidade(client, prestador_logado, servico):
    assert len(client.get("/servicos", params={"q": "chuveiro", "cidade": "Recife"}).json()) == 1
    assert client.get("/servicos", params={"q": "chuveiro", "cidade": "Olinda"}).json() == []


# ---------- Troca de senha ----------
def trocar(client, headers, atual, nova):
    return client.post("/auth/trocar-senha", json={"senha_atual": atual, "nova_senha": nova}, headers=headers)


def test_trocar_senha(client, cliente_logado):
    usuario, headers = cliente_logado

    resposta = trocar(client, headers, SENHA_PADRAO, "senhaNova123")

    assert resposta.status_code == 200
    assert resposta.json()["refresh_token"]  # este aparelho continua logado
    # A senha velha não entra mais; a nova entra
    def login(senha):
        return client.post("/auth/login", data={"username": usuario["email"], "password": senha})

    assert login(SENHA_PADRAO).status_code == 401
    assert login("senhaNova123").status_code == 200


def test_trocar_senha_derruba_as_outras_sessoes(client, cliente_logado):
    usuario, headers = cliente_logado
    # Um "outro aparelho" logado na mesma conta
    outro = client.post("/auth/login", data={"username": usuario["email"], "password": SENHA_PADRAO}).json()

    novos = trocar(client, headers, SENHA_PADRAO, "senhaNova123").json()

    # O outro aparelho não consegue mais renovar o acesso...
    assert client.post("/auth/refresh", json={"refresh_token": outro["refresh_token"]}).status_code == 401
    # ...mas este sim, com os tokens novos que recebeu
    assert client.post("/auth/refresh", json={"refresh_token": novos["refresh_token"]}).status_code == 200


def test_trocar_senha_exige_a_senha_atual_certa(client, cliente_logado):
    _, headers = cliente_logado

    resposta = trocar(client, headers, "senhaErrada", "senhaNova123")

    assert resposta.status_code == 400  # 400, e não 401: a sessão continua válida
    assert resposta.json()["detail"] == "Senha atual incorreta"


def test_nova_senha_curta_e_recusada(client, cliente_logado):
    _, headers = cliente_logado
    assert trocar(client, headers, SENHA_PADRAO, "123").status_code == 422


def test_trocar_senha_exige_login(client):
    resposta = client.post("/auth/trocar-senha", json={"senha_atual": "x", "nova_senha": "senhaNova123"})
    assert resposta.status_code == 401
