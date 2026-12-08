"""
Busca por nome ou serviço, e por região do Brasil:
- "joao" acha "João" (sem ligar para acento nem maiúscula);
- regiao=nordeste traz quem mora OU atende num estado do Nordeste;
- região que não existe dá 422.
"""
from app import models


def criar_servico(client, headers, categoria, titulo="Instalação de chuveiro"):
    return client.post("/servicos", headers=headers, json={
        "titulo": titulo, "preco": "120.00", "unidade_preco": "por_servico", "categoria_id": categoria["id"],
    }).json()


def test_busca_pelo_nome_sem_acento(client, db, servico, prestador_logado):
    joao, _ = prestador_logado
    db.get(models.Usuario, joao["id"]).nome = "João Gonçalves"
    db.commit()
    assert [s["id"] for s in client.get("/servicos?q=joao").json()] == [servico["id"]]
    assert [s["id"] for s in client.get("/servicos?q=GONCALVES").json()] == [servico["id"]]
    assert client.get("/servicos?q=maria").json() == []


def test_busca_pelo_servico_sem_acento(client, servico):
    assert [s["id"] for s in client.get("/servicos?q=instalacao").json()] == [servico["id"]]
    assert [s["id"] for s in client.get("/servicos?q=eletrica").json()] == [servico["id"]]  # a categoria


def test_porcentagem_nao_vira_curinga(client, servico):
    assert client.get("/servicos?q=%25").json() == []


def test_filtro_por_regiao(client, db, servico, prestador_logado, criar_usuario, login, categoria):
    joao, _ = prestador_logado  # o João do teste mora em PE (Nordeste)
    criar_usuario("Maria", email="maria@teste.com", cidade="Curitiba", uf="PR")
    h_maria = login("maria@teste.com")
    servico_maria = criar_servico(client, h_maria, categoria, "Pintura de parede")

    nordeste = [s["id"] for s in client.get("/servicos?regiao=nordeste").json()]
    sul = [s["id"] for s in client.get("/servicos?regiao=sul").json()]
    assert nordeste == [servico["id"]]
    assert sul == [servico_maria["id"]]
    assert client.get("/servicos?regiao=norte").json() == []


def test_regiao_conta_quem_atende_la(client, servico, prestador_logado):
    _, headers = prestador_logado
    resposta = client.put("/me/area-atendimento", headers=headers, json={
        "cidades": [{"cidade": "Belém", "uf": "PA"}],
    })
    assert resposta.status_code == 200, resposta.text
    assert [s["id"] for s in client.get("/servicos?regiao=norte").json()] == [servico["id"]]


def test_regiao_invalida(client):
    assert client.get("/servicos?regiao=atlantida").status_code == 422
