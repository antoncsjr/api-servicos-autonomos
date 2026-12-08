"""
"Onde atendo": cidades extras e bairros. O profissional aparece na busca e na
timeline das cidades onde atende, não só da cidade onde mora.
"""
from app import models
from tests.conftest import SENHA_PADRAO


def definir(client, headers, cidades, bairros=None):
    return client.put("/me/area-atendimento", headers=headers, json={"cidades": cidades, "bairros_atendidos": bairros})


def test_definir_e_ler(client, prestador_logado):
    _, headers = prestador_logado  # mora em Recife - PE
    resposta = definir(client, headers, [{"cidade": "olinda", "uf": "pe"}, {"cidade": "Paulista", "uf": "PE"}], "  Zona  Norte ")
    assert resposta.status_code == 200, resposta.text
    dados = resposta.json()
    # Nome oficial, UF maiúscula, em ordem alfabética e bairros sem espaços sobrando
    assert dados["cidades"] == [{"cidade": "Olinda", "uf": "PE"}, {"cidade": "Paulista", "uf": "PE"}]
    assert dados["bairros_atendidos"] == "Zona Norte"
    assert client.get("/me/area-atendimento", headers=headers).json() == dados


def test_put_substitui_a_lista(client, prestador_logado):
    _, headers = prestador_logado
    definir(client, headers, [{"cidade": "Olinda", "uf": "PE"}])
    dados = definir(client, headers, [{"cidade": "Paulista", "uf": "PE"}]).json()
    assert dados["cidades"] == [{"cidade": "Paulista", "uf": "PE"}]


def test_mandar_a_mesma_lista_de_novo(client, prestador_logado):
    _, headers = prestador_logado
    lista = [{"cidade": "Olinda", "uf": "PE"}, {"cidade": "Paulista", "uf": "PE"}]
    definir(client, headers, lista)
    resposta = definir(client, headers, lista + [{"cidade": "Igarassu", "uf": "PE"}])
    assert resposta.status_code == 200, resposta.text
    assert len(resposta.json()["cidades"]) == 3


def test_repetidas_e_a_propria_cidade_sao_ignoradas(client, prestador_logado):
    _, headers = prestador_logado
    dados = definir(client, headers, [
        {"cidade": "Recife", "uf": "PE"}, {"cidade": "Olinda", "uf": "PE"}, {"cidade": "OLINDA", "uf": "PE"},
    ]).json()
    assert dados["cidades"] == [{"cidade": "Olinda", "uf": "PE"}]


def test_cidade_inexistente_recusada(client, prestador_logado):
    _, headers = prestador_logado
    assert definir(client, headers, [{"cidade": "Gotham", "uf": "PE"}]).status_code == 422


def test_limite_de_cidades(client, prestador_logado):
    _, headers = prestador_logado
    muitas = [{"cidade": "Olinda", "uf": "PE"}] * 31
    assert definir(client, headers, muitas).status_code == 422


def test_aparece_na_busca_da_cidade_onde_atende(client, servico, prestador_logado):
    _, headers = prestador_logado
    assert client.get("/servicos?cidade=Olinda&uf=PE").json() == []
    definir(client, headers, [{"cidade": "Olinda", "uf": "PE"}])
    assert [s["id"] for s in client.get("/servicos?cidade=olinda&uf=PE").json()] == [servico["id"]]
    # Continua aparecendo na cidade onde mora, e não aparece em outra qualquer
    assert len(client.get("/servicos?cidade=Recife&uf=PE").json()) == 1
    assert client.get("/servicos?cidade=Caruaru&uf=PE").json() == []


def test_busca_so_por_estado_inclui_quem_atende_nele(client, servico, prestador_logado):
    _, headers = prestador_logado
    assert client.get("/servicos?uf=PB").json() == []
    definir(client, headers, [{"cidade": "João Pessoa", "uf": "PB"}])
    assert len(client.get("/servicos?uf=PB").json()) == 1


def test_sem_repetir_na_busca(client, servico, prestador_logado):
    # Mora em Recife E marcou cidades de PE: o serviço aparece uma vez só
    _, headers = prestador_logado
    definir(client, headers, [{"cidade": "Olinda", "uf": "PE"}, {"cidade": "Paulista", "uf": "PE"}])
    assert len(client.get("/servicos?uf=PE").json()) == 1


def test_perfil_publico_mostra_onde_atende(client, servico, prestador_logado):
    joao, headers = prestador_logado
    definir(client, headers, [{"cidade": "Olinda", "uf": "PE"}], "Centro e Boa Viagem")
    perfil = client.get(f"/prestadores/{joao['id']}").json()
    assert perfil["atende_em"] == [{"cidade": "Olinda", "uf": "PE"}]
    assert perfil["bairros_atendidos"] == "Centro e Boa Viagem"


def test_exportacao_e_exclusao(client, prestador_logado, db):
    joao, headers = prestador_logado
    definir(client, headers, [{"cidade": "Olinda", "uf": "PE"}], "Centro")
    exportado = client.get("/me/exportar", headers=headers).json()
    assert exportado["area_atendimento"]["cidades"] == [{"cidade": "Olinda", "uf": "PE"}]

    assert client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers).status_code == 204
    assert db.query(models.AreaAtendimento).count() == 0
    assert db.get(models.Usuario, joao["id"]).bairros_atendidos is None


def test_exige_login(client):
    assert client.get("/me/area-atendimento").status_code == 401
