"""Testes do refresh token: renovar acesso, rotação, roubo e logout."""
import pytest

from app import config


@pytest.fixture
def tokens(client, criar_usuario):
    """Faz login e devolve o par de tokens."""
    criar_usuario(email="joao@teste.com")
    resposta = client.post("/auth/login", data={"username": "joao@teste.com", "password": "Chave-Teste-2026"})
    return resposta.json()


def renovar(client, refresh_token):
    return client.post("/auth/refresh", json={"refresh_token": refresh_token})


def test_refresh_devolve_um_par_novo_que_funciona(client, tokens):
    resposta = renovar(client, tokens["refresh_token"])

    assert resposta.status_code == 200
    novo = resposta.json()
    assert novo["refresh_token"] != tokens["refresh_token"]
    # o access token novo funciona
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {novo['access_token']}"})
    assert me.status_code == 200


def test_refresh_token_so_pode_ser_usado_uma_vez(client, tokens):
    renovar(client, tokens["refresh_token"])

    resposta = renovar(client, tokens["refresh_token"])  # de novo, o mesmo

    assert resposta.status_code == 401


def test_reuso_de_token_cancela_todas_as_sessoes(client, tokens):
    """
    Simula um roubo: o ladrão copiou o refresh token. O dono usa primeiro e recebe
    um par novo. Quando o ladrão tenta usar a cópia antiga, a API percebe e
    derruba TODAS as sessões, inclusive a nova do dono (ele precisa logar de novo).
    """
    novo_do_dono = renovar(client, tokens["refresh_token"]).json()

    tentativa_do_ladrao = renovar(client, tokens["refresh_token"])
    dono_tenta_renovar = renovar(client, novo_do_dono["refresh_token"])

    assert tentativa_do_ladrao.status_code == 401
    assert dono_tenta_renovar.status_code == 401


def test_cada_aparelho_tem_sua_sessao(client, tokens):
    """Logar de novo (ex.: no tablet) não derruba a sessão do celular."""
    tablet = client.post("/auth/login", data={"username": "joao@teste.com", "password": "Chave-Teste-2026"}).json()

    assert renovar(client, tokens["refresh_token"]).status_code == 200
    assert renovar(client, tablet["refresh_token"]).status_code == 200


def test_refresh_token_inventado_retorna_401(client):
    assert renovar(client, "token-que-nunca-existiu").status_code == 401


def test_refresh_token_expirado_retorna_401(client, criar_usuario, monkeypatch):
    # monkeypatch: muda uma configuração SÓ durante este teste.
    # Validade de -1 dia = o token já nasce vencido.
    monkeypatch.setattr(config, "DIAS_EXPIRACAO_REFRESH", -1)
    criar_usuario(email="joao@teste.com")
    tokens = client.post("/auth/login", data={"username": "joao@teste.com", "password": "Chave-Teste-2026"}).json()

    assert renovar(client, tokens["refresh_token"]).status_code == 401


def test_access_token_expirado_retorna_401(client, criar_usuario, monkeypatch):
    monkeypatch.setattr(config, "MINUTOS_EXPIRACAO_TOKEN", -1)
    criar_usuario(email="joao@teste.com")
    tokens = client.post("/auth/login", data={"username": "joao@teste.com", "password": "Chave-Teste-2026"}).json()

    resposta = client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})

    assert resposta.status_code == 401


def test_logout_cancela_o_refresh_token(client, tokens):
    resposta = client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})

    assert resposta.status_code == 204
    assert renovar(client, tokens["refresh_token"]).status_code == 401


def test_logout_duas_vezes_nao_e_erro(client, tokens):
    client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})

    resposta = client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]})

    assert resposta.status_code == 204
