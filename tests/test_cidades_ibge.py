"""
Cidades padronizadas (lista do IBGE):
- a cidade precisa existir NAQUELE estado;
- é guardada com o nome oficial, não importa como foi digitada;
- a busca acha "sao paulo" sem acento;
- GET /cidades lista as cidades de um estado (público, para o cadastro).
"""
import pytest

from app import cidades
from tests.conftest import ACEITES_LGPD


def cadastro(**mudancas):
    dados = {
        "nome": "Bia Lima", "email": "bia@teste.com", "senha": "Chave-Teste-2026",
        "telefone": "11999990000", "cidade": "São Paulo", "uf": "SP", **ACEITES_LGPD,
    }
    return {**dados, **mudancas}


# ---------- O módulo ----------
@pytest.mark.parametrize("digitado", ["São Paulo", "sao paulo", "  SAO   PAULO ", "São-Paulo"])
def test_acha_o_nome_oficial(digitado):
    assert cidades.nome_oficial(digitado, "SP") == "São Paulo"
    assert cidades.nome_oficial(digitado, "sp") == "São Paulo"  # sigla minúscula também


def test_cidade_com_apostrofo():
    assert cidades.nome_oficial("alta floresta d oeste", "RO") == "Alta Floresta D'Oeste"


def test_cidade_de_outro_estado_nao_vale():
    assert cidades.nome_oficial("Recife", "SP") is None
    assert cidades.nome_oficial("Cidade Que Não Existe", "SP") is None


def test_lista_tem_todos_os_estados_e_municipios():
    assert len(cidades._carregar()) == 27
    assert sum(len(lista) for lista in cidades._carregar().values()) > 5500


# ---------- Cadastro ----------
def test_cadastro_guarda_o_nome_oficial(client):
    resposta = client.post("/usuarios", json=cadastro(cidade="sao paulo"))
    assert resposta.status_code == 201
    assert resposta.json()["cidade"] == "São Paulo"


def test_cadastro_recusa_cidade_fora_do_estado(client):
    resposta = client.post("/usuarios", json=cadastro(cidade="Recife", uf="SP"))
    assert resposta.status_code == 422
    assert "Escolha uma cidade da lista" in resposta.json()["detail"][0]["msg"]


def test_cadastro_recusa_cidade_inventada(client):
    assert client.post("/usuarios", json=cadastro(cidade="Gotham")).status_code == 422


# ---------- Corrigir dados (PATCH /me) ----------
def test_trocar_cidade_e_estado_juntos(client, cliente_logado):
    resposta = client.patch("/me", json={"cidade": "campinas", "uf": "SP"}, headers=cliente_logado[1])
    assert resposta.status_code == 200
    assert (resposta.json()["cidade"], resposta.json()["uf"]) == ("Campinas", "SP")


def test_trocar_so_a_cidade_usa_o_estado_salvo(client, cliente_logado):
    # A conta de teste é de Recife - PE: Olinda também é de PE, então vale
    resposta = client.patch("/me", json={"cidade": "olinda"}, headers=cliente_logado[1])
    assert resposta.status_code == 200
    assert resposta.json()["cidade"] == "Olinda"


def test_trocar_so_o_estado_confere_a_cidade_salva(client, cliente_logado):
    # Recife não existe em SP: trocar só o estado deixaria "Recife - SP"
    resposta = client.patch("/me", json={"uf": "SP"}, headers=cliente_logado[1])
    assert resposta.status_code == 422
    assert "Escolha uma cidade da lista" in resposta.json()["detail"]


def test_patch_recusa_cidade_fora_do_estado(client, cliente_logado):
    assert client.patch("/me", json={"cidade": "Campinas", "uf": "PE"}, headers=cliente_logado[1]).status_code == 422


# ---------- GET /cidades ----------
def test_lista_as_cidades_do_estado(client):
    resposta = client.get("/cidades", params={"uf": "PE"})
    assert resposta.status_code == 200
    nomes = [c["nome"] for c in resposta.json()]
    assert "Recife" in nomes and "Olinda" in nomes
    assert "São Paulo" not in nomes
    assert all(c["uf"] == "PE" for c in resposta.json())


def test_lista_em_ordem_alfabetica_sem_ligar_para_acento(client):
    nomes = [c["nome"] for c in client.get("/cidades", params={"uf": "SP"}).json()]
    assert nomes.index("Águas de Lindóia") < nomes.index("Americana")  # "Á" conta como "A"


def test_busca_sem_acento(client):
    resposta = client.get("/cidades", params={"uf": "SP", "q": "sao jose dos campos"}).json()
    assert [c["nome"] for c in resposta] == ["São José dos Campos"]
    assert resposta[0]["id"] == 3549904  # código do IBGE


def test_estado_invalido(client):
    assert client.get("/cidades", params={"uf": "XX"}).status_code == 422
    assert client.get("/cidades").status_code == 422  # o estado é obrigatório


# ---------- Busca e timeline ----------
def test_busca_acha_cidade_digitada_sem_acento(client, servico):
    # o serviço da fixture é do João, de Recife - PE
    assert len(client.get("/servicos", params={"cidade": "RECIFE", "uf": "PE"}).json()) == 1
    assert client.get("/servicos", params={"cidade": "Recife", "uf": "SP"}).json() == []


def test_busca_acha_sao_paulo_sem_acento(client, criar_usuario, login, categoria):
    criar_usuario("prestador", email="sp@teste.com", cidade="São Paulo", uf="SP")
    headers = login("sp@teste.com")
    servico = client.post("/servicos", json={
        "categoria_id": categoria["id"], "titulo": "Instalação de chuveiro",
        "preco": "80.00", "unidade_preco": "por_servico",
    }, headers=headers).json()
    assert client.get("/servicos", params={"cidade": "sao paulo", "uf": "SP"}).json()[0]["id"] == servico["id"]
