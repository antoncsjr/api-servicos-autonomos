"""
Limite de tentativas guardado no BANCO (config.LIMITE_ARMAZEM = "banco", o padrão).

Por que no banco: num servidor a API roda em vários processos; cada um com a
própria memória daria a um robô 5 chutes POR PROCESSO. Aqui simulamos dois
processos (dois armazéns diferentes) usando o mesmo banco de teste.
"""
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app import config, limite, models
from app.security import agora_utc

REGRA = (3, 15 * 60)


@pytest.fixture
def no_banco(SessionTeste):
    limite.configurar("banco", SessionTeste)
    yield SessionTeste
    limite.configurar("memoria")


def test_conta_e_bloqueia(no_banco):
    for _ in range(3):
        limite.consumir("teste", "ana", REGRA)
    with pytest.raises(HTTPException) as erro:
        limite.consumir("teste", "ana", REGRA)
    assert erro.value.status_code == 429
    assert 0 < int(erro.value.headers["Retry-After"]) <= 15 * 60


def test_dois_processos_contam_juntos(no_banco):
    processo_1 = limite.ArmazemBanco(no_banco)
    processo_2 = limite.ArmazemBanco(no_banco)
    for armazem in (processo_1, processo_2, processo_1):
        limite._armazem = armazem
        limite.consumir("teste", "ana", REGRA)
    limite._armazem = processo_2
    with pytest.raises(HTTPException):
        limite.consumir("teste", "ana", REGRA)  # o 4º chute, no "outro processo", é barrado


def test_chaves_diferentes_nao_se_misturam(no_banco):
    for _ in range(3):
        limite.consumir("teste", "ana", REGRA)
    limite.consumir("teste", "bia", REGRA)  # outra pessoa: livre
    limite.consumir("outra-acao", "ana", REGRA)  # outra ação: livre


def test_zerar_libera(no_banco):
    for _ in range(3):
        limite.consumir("teste", "ana", REGRA)
    limite.zerar("teste", "ana")
    limite.consumir("teste", "ana", REGRA)


def test_tentativa_fora_da_janela_nao_conta(no_banco):
    with no_banco() as db:
        for _ in range(3):
            db.add(models.TentativaLimite(chave="teste:ana", momento=agora_utc() - timedelta(minutes=20)))
        db.commit()
    limite.consumir("teste", "ana", REGRA)  # as 3 antigas já "escorreram"


def test_relogio_apaga_as_velhas(no_banco):
    with no_banco() as db:
        db.add(models.TentativaLimite(chave="teste:ana", momento=agora_utc() - timedelta(days=2)))
        db.add(models.TentativaLimite(chave="teste:ana", momento=agora_utc()))
        db.commit()
        assert limite.apagar_antigas(db) == 1
        assert db.scalar(select(func.count(models.TentativaLimite.id))) == 1


def test_login_errado_pela_api_conta_no_banco(client, SessionTeste):
    limite.configurar("banco", SessionTeste)
    try:
        for _ in range(limite.LOGIN_POR_EMAIL[0]):
            client.post("/auth/login", data={"username": "ana@teste.com", "password": "errada123"})
        resposta = client.post("/auth/login", data={"username": "ana@teste.com", "password": "errada123"})
        assert resposta.status_code == 429
        with SessionTeste() as db:
            assert db.scalar(select(func.count(models.TentativaLimite.id))) >= limite.LOGIN_POR_EMAIL[0]
    finally:
        limite.configurar("memoria")


def test_producao_exige_banco(monkeypatch):
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    monkeypatch.setattr(config, "LIMITE_ARMAZEM", "memoria")
    assert any("LIMITE_ARMAZEM" in p for p in config.problemas_de_producao())
