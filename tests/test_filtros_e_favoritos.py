"""
Busca com filtros de preço e nota, novas ordenações e favoritos.
"""
from app import models
from tests.conftest import SENHA_PADRAO


def servico(db, prestador_id, categoria_id, titulo, preco):
    novo = models.Servico(titulo=titulo, preco=preco, unidade_preco="por_servico",
                          categoria_id=categoria_id, prestador_id=prestador_id)
    db.add(novo)
    db.commit()
    return novo.id


def titulos(resposta):
    assert resposta.status_code == 200, resposta.text
    return [s["titulo"] for s in resposta.json()]


def test_filtro_de_preco(client, prestador_logado, categoria, db):
    usuario, _ = prestador_logado
    for titulo, preco in [("Barato", "30.00"), ("Médio", "100.00"), ("Caro", "500.00")]:
        servico(db, usuario["id"], categoria["id"], titulo, preco)
    assert set(titulos(client.get("/servicos?preco_min=50&preco_max=200"))) == {"Médio"}
    assert set(titulos(client.get("/servicos?preco_max=100"))) == {"Barato", "Médio"}


def test_ordenar_por_preco(client, prestador_logado, categoria, db):
    usuario, _ = prestador_logado
    for titulo, preco in [("B", "100.00"), ("A", "30.00"), ("C", "500.00")]:
        servico(db, usuario["id"], categoria["id"], titulo, preco)
    assert titulos(client.get("/servicos?ordenar=menor_preco")) == ["A", "B", "C"]
    assert titulos(client.get("/servicos?ordenar=maior_preco")) == ["C", "B", "A"]


def test_nota_minima_e_mais_avaliados(client, criar_usuario, categoria, db):
    bom = criar_usuario("prestador", email="bom@teste.com")
    ruim = criar_usuario("prestador", email="ruim@teste.com")
    novato = criar_usuario("prestador", email="novato@teste.com")
    cliente = criar_usuario("cliente", email="cli@teste.com")
    ids = {
        "bom": servico(db, bom["id"], categoria["id"], "Bom", "50.00"),
        "ruim": servico(db, ruim["id"], categoria["id"], "Ruim", "50.00"),
    }
    servico(db, novato["id"], categoria["id"], "Novato", "50.00")
    # Avaliações direto no banco: o caminho completo do pedido é testado em outro arquivo
    notas = {"bom": [5, 5, 4], "ruim": [2]}
    for quem, lista in notas.items():
        prestador_id = bom["id"] if quem == "bom" else ruim["id"]
        for nota in lista:
            pedido = models.Pedido(
                cliente_id=cliente["id"], prestador_id=prestador_id, servico_id=ids[quem],
                status="concluido", data_desejada=models.datetime(2027, 1, 1), endereco="Rua A, 1",
                preco_no_pedido="50.00",
            )
            db.add(pedido)
            db.flush()
            db.add(models.Avaliacao(pedido_id=pedido.id, nota=nota))
    db.commit()

    assert titulos(client.get("/servicos?nota_minima=4")) == ["Bom"]
    assert titulos(client.get("/servicos?ordenar=mais_avaliados"))[:2] == ["Bom", "Ruim"]


def test_filtros_invalidos(client):
    assert client.get("/servicos?nota_minima=6").status_code == 422
    assert client.get("/servicos?preco_min=-1").status_code == 422
    assert client.get("/servicos?ordenar=aleatorio").status_code == 422


# ---------- Favoritos ----------
def test_favoritar_listar_e_desfavoritar(client, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    _, headers = cliente_logado
    assert client.put(f"/me/favoritos/{joao['id']}", headers=headers).status_code == 204
    assert client.put(f"/me/favoritos/{joao['id']}", headers=headers).status_code == 204  # de novo: sem erro
    lista = client.get("/me/favoritos", headers=headers).json()
    assert [p["id"] for p in lista] == [joao["id"]]
    assert "email" not in lista[0] and "telefone" not in lista[0]

    assert client.delete(f"/me/favoritos/{joao['id']}", headers=headers).status_code == 204
    assert client.delete(f"/me/favoritos/{joao['id']}", headers=headers).status_code == 204
    assert client.get("/me/favoritos", headers=headers).json() == []


def test_favoritos_sao_de_cada_um(client, prestador_logado, cliente_logado, criar_usuario, login):
    joao, _ = prestador_logado
    _, headers_ana = cliente_logado
    client.put(f"/me/favoritos/{joao['id']}", headers=headers_ana)
    criar_usuario("cliente", email="bia@teste.com")
    assert client.get("/me/favoritos", headers=login("bia@teste.com")).json() == []


def test_nao_favorita_a_si_mesmo_nem_quem_nao_existe(client, cliente_logado):
    ana, headers = cliente_logado
    assert client.put(f"/me/favoritos/{ana['id']}", headers=headers).status_code == 400
    assert client.put("/me/favoritos/9999", headers=headers).status_code == 404


def test_favoritos_exigem_login(client):
    assert client.get("/me/favoritos").status_code == 401


def test_quem_exclui_a_conta_some_dos_favoritos(client, prestador_logado, cliente_logado):
    joao, headers_joao = prestador_logado
    _, headers_ana = cliente_logado
    client.put(f"/me/favoritos/{joao['id']}", headers=headers_ana)
    resposta = client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers_joao)
    assert resposta.status_code == 204, resposta.text
    assert client.get("/me/favoritos", headers=headers_ana).json() == []


def test_favoritos_vao_na_exportacao(client, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    _, headers = cliente_logado
    client.put(f"/me/favoritos/{joao['id']}", headers=headers)
    dados = client.get("/me/exportar", headers=headers).json()
    assert [p["id"] for p in dados["favoritos"]] == [joao["id"]]
