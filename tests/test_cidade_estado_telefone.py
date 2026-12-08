"""
Cidade, estado e telefone obrigatórios:
- quem oferece serviços é encontrado pela cidade/estado;
- quem contrata mostra ao prestador de onde vem o pedido.
"""
import pytest

from app import models
from tests.conftest import ACEITES_LGPD, AMANHA, LOCAL_E_CONTATO


def cadastro(**campos):
    return {"nome": "Ana", "email": "ana@teste.com", "senha": "Chave-Teste-2026",
            **LOCAL_E_CONTATO, **ACEITES_LGPD, **campos}


# ---------- Cadastro ----------
@pytest.mark.parametrize("campo", ["cidade", "uf", "telefone"])
def test_cadastro_sem_campo_obrigatorio_e_recusado(client, campo):
    dados = cadastro()
    del dados[campo]
    assert client.post("/usuarios", json=dados).status_code == 422


def test_estado_precisa_ser_uma_sigla_valida(client):
    assert client.post("/usuarios", json=cadastro(uf="XX")).status_code == 422
    assert client.post("/usuarios", json=cadastro(uf="pe")).status_code == 422


@pytest.mark.parametrize("telefone, guardado", [
    ("(81) 99999-9999", "81999999999"),   # celular com máscara
    ("81 3333-4444", "8133334444"),       # fixo
    ("+55 81 99999-9999", "81999999999"),  # com o código do Brasil
])
def test_telefone_e_guardado_so_com_numeros(client, telefone, guardado):
    resposta = client.post("/usuarios", json=cadastro(telefone=telefone))
    assert resposta.status_code == 201
    assert resposta.json()["telefone"] == guardado


@pytest.mark.parametrize("telefone", ["9999-9999", "123", "(01) 99999-9999", "abc"])
def test_telefone_invalido_e_recusado(client, telefone):
    assert client.post("/usuarios", json=cadastro(telefone=telefone)).status_code == 422


def test_cadastro_completo_volta_na_resposta(client):
    corpo = client.post("/usuarios", json=cadastro(cidade="  São   Paulo ", uf="SP")).json()
    assert corpo["cidade"] == "São Paulo"
    assert corpo["uf"] == "SP"
    assert corpo["cadastro_completo"] is True


# ---------- Corrigir dados ----------
def test_da_para_trocar_mas_nao_apagar(client, cliente_logado):
    _, headers = cliente_logado

    trocou = client.patch("/me", json={"cidade": "Olinda", "uf": "PE"}, headers=headers)
    assert trocou.status_code == 200
    assert trocou.json()["cidade"] == "Olinda"

    for campo in ["cidade", "uf", "telefone"]:
        assert client.patch("/me", json={campo: None}, headers=headers).status_code == 422


# ---------- Conta antiga, sem esses dados ----------
def tornar_conta_antiga(db, usuario_id):
    """Simula uma conta criada antes da regra: sem estado nem telefone."""
    usuario = db.get(models.Usuario, usuario_id)
    usuario.uf = None
    usuario.telefone = None
    db.commit()


def test_conta_incompleta_nao_faz_pedido(client, db, servico, cliente_logado):
    cliente, headers = cliente_logado
    tornar_conta_antiga(db, cliente["id"])

    resposta = client.post("/pedidos", headers=headers, json={
        "servico_id": servico["id"], "data_desejada": AMANHA, "endereco": "Rua A, 10",
    })

    assert resposta.status_code == 409
    assert "Complete seu cadastro" in resposta.json()["detail"]
    assert client.get("/auth/me", headers=headers).json()["cadastro_completo"] is False


def test_conta_incompleta_nao_anuncia(client, db, prestador_logado, categoria):
    prestador, headers = prestador_logado
    tornar_conta_antiga(db, prestador["id"])

    resposta = client.post("/servicos", headers=headers, json={
        "titulo": "Instalação", "preco": "100.00", "unidade_preco": "por_servico", "categoria_id": categoria["id"],
    })

    assert resposta.status_code == 409


def test_completar_cadastro_libera_o_pedido(client, db, servico, cliente_logado):
    cliente, headers = cliente_logado
    tornar_conta_antiga(db, cliente["id"])

    completou = client.patch("/me", json={"uf": "PE", "telefone": "(81) 98888-7777"}, headers=headers)
    assert completou.json()["cadastro_completo"] is True

    resposta = client.post("/pedidos", headers=headers, json={
        "servico_id": servico["id"], "data_desejada": AMANHA, "endereco": "Rua A, 10",
    })
    assert resposta.status_code == 201


# ---------- Prestador vê de onde vem o pedido ----------
def test_prestador_ve_cidade_e_estado_do_cliente(client, servico, criar_usuario, login, prestador_logado):
    criar_usuario("cliente", email="carla@teste.com", cidade="São Paulo", uf="SP")
    pedido = client.post("/pedidos", headers=login("carla@teste.com"), json={
        "servico_id": servico["id"], "data_desejada": AMANHA, "endereco": "Rua B, 20",
    }).json()

    _, headers_prestador = prestador_logado
    cliente = client.get(f"/pedidos/{pedido['id']}", headers=headers_prestador).json()["cliente"]

    assert (cliente["cidade"], cliente["uf"]) == ("São Paulo", "SP")


# ---------- Busca e timeline por estado ----------
def test_busca_filtra_por_estado(client, servico, criar_usuario, login, categoria):
    # Existe "Bom Jesus" em vários estados: a cidade sozinha não basta
    criar_usuario("prestador", email="maria@teste.com", cidade="Bom Jesus", uf="PI")
    client.post("/servicos", headers=login("maria@teste.com"), json={
        "titulo": "Faxina", "preco": "150.00", "unidade_preco": "por_servico", "categoria_id": categoria["id"],
    })

    so_pe = client.get("/servicos", params={"uf": "PE"}).json()
    so_pi = client.get("/servicos", params={"uf": "pi"}).json()

    assert [s["prestador"]["uf"] for s in so_pe] == ["PE"]
    assert [s["titulo"] for s in so_pi] == ["Faxina"]
