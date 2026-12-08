"""
"Esqueci minha senha": código de 6 números por e-mail (por enquanto, no terminal).
"""
import re
from datetime import timedelta

import pytest

from app import models
from app.routers import auth
from app.security import agora_utc
from tests.conftest import SENHA_PADRAO

NOVA = "senhaNova987"


@pytest.fixture
def emails(monkeypatch):
    """Troca o envio por uma lista: o teste lê o código que "chegou" no e-mail."""
    enviados = []
    monkeypatch.setattr(auth, "enviar_email", lambda para, assunto, texto: enviados.append((para, texto)))
    return enviados


def codigo_do_email(emails):
    return re.search(r"\b(\d{6})\b", emails[-1][1]).group(1)


def pedir_codigo(client, email="ana@teste.com"):
    return client.post("/auth/esqueci-senha", json={"email": email})


def redefinir(client, codigo, email="ana@teste.com", nova=NOVA):
    return client.post("/auth/redefinir-senha", json={"email": email, "codigo": codigo, "nova_senha": nova})


def errado(codigo):
    return f"{(int(codigo) + 1) % 1_000_000:06d}"


def test_fluxo_completo(client, cliente_logado, emails):
    resposta = pedir_codigo(client)
    assert resposta.status_code == 202
    assert len(emails) == 1 and emails[0][0] == "ana@teste.com"

    resposta = redefinir(client, codigo_do_email(emails))
    assert resposta.status_code == 200
    assert resposta.json()["access_token"]  # já entra logado

    # A senha nova vale e a antiga não
    assert client.post("/auth/login", data={"username": "ana@teste.com", "password": NOVA}).status_code == 200
    assert client.post("/auth/login", data={"username": "ana@teste.com", "password": SENHA_PADRAO}).status_code == 401


def test_resposta_igual_para_email_sem_conta(client, cliente_logado, emails):
    com_conta = pedir_codigo(client, "ana@teste.com")
    sem_conta = pedir_codigo(client, "ninguem@teste.com")
    assert com_conta.status_code == sem_conta.status_code == 202
    assert com_conta.json() == sem_conta.json()
    assert len(emails) == 1  # só quem tem conta recebe


def test_email_com_maiusculas_funciona(client, cliente_logado, emails):
    pedir_codigo(client, "  ANA@Teste.com ")
    assert redefinir(client, codigo_do_email(emails), email="Ana@teste.com").status_code == 200


def test_codigo_so_vale_uma_vez(client, cliente_logado, emails):
    pedir_codigo(client)
    codigo = codigo_do_email(emails)
    assert redefinir(client, codigo).status_code == 200
    assert redefinir(client, codigo, nova="outraSenha55").status_code == 400


def test_codigo_vencido_nao_vale(client, cliente_logado, emails, db):
    pedir_codigo(client)
    for registro in db.query(models.RecuperacaoSenha):
        registro.expira_em = agora_utc() - timedelta(minutes=1)
    db.commit()
    assert redefinir(client, codigo_do_email(emails)).status_code == 400


def test_pedir_de_novo_invalida_o_codigo_anterior(client, cliente_logado, emails):
    pedir_codigo(client)
    primeiro = codigo_do_email(emails)
    pedir_codigo(client)
    segundo = codigo_do_email(emails)
    if primeiro != segundo:  # (1 chance em 1 milhão de sortear o mesmo)
        assert redefinir(client, primeiro).status_code == 400
    assert redefinir(client, segundo).status_code == 200


def test_cinco_chutes_errados_matam_o_codigo(client, cliente_logado, emails):
    pedir_codigo(client)
    codigo = codigo_do_email(emails)
    for _ in range(5):
        assert redefinir(client, errado(codigo)).status_code in (400, 429)
    # Mesmo o código CERTO não funciona mais: é preciso pedir outro
    assert redefinir(client, codigo).status_code in (400, 429)


def test_chutes_demais_dao_429(client, cliente_logado, emails):
    pedir_codigo(client)
    codigo = codigo_do_email(emails)
    for _ in range(5):
        redefinir(client, errado(codigo))
    assert redefinir(client, codigo).status_code == 429


def test_redefinir_derruba_as_outras_sessoes(client, cliente_logado, emails, db):
    login_antigo = client.post("/auth/login", data={"username": "ana@teste.com", "password": SENHA_PADRAO}).json()
    pedir_codigo(client)
    redefinir(client, codigo_do_email(emails))
    resposta = client.post("/auth/refresh", json={"refresh_token": login_antigo["refresh_token"]})
    assert resposta.status_code == 401


def test_redefinir_avisa_sem_dados_pessoais(client, cliente_logado, emails, db):
    pedir_codigo(client)
    redefinir(client, codigo_do_email(emails))
    aviso = db.query(models.Notificacao).filter_by(tipo="senha_redefinida").one()
    assert "@" not in aviso.texto and NOVA not in aviso.texto


def test_codigo_no_banco_fica_so_o_hash(client, cliente_logado, emails, db):
    pedir_codigo(client)
    codigo = codigo_do_email(emails)
    registro = db.query(models.RecuperacaoSenha).one()
    assert codigo not in registro.codigo_hash


def test_codigo_precisa_ter_6_numeros(client, cliente_logado, emails):
    assert redefinir(client, "12ab56").status_code == 422
    assert redefinir(client, "12345").status_code == 422


def test_senha_nova_curta_recusada(client, cliente_logado, emails):
    pedir_codigo(client)
    assert redefinir(client, codigo_do_email(emails), nova="curta").status_code == 422


def test_muitos_pedidos_de_codigo(client, cliente_logado, emails):
    for _ in range(3):
        assert pedir_codigo(client).status_code == 202
    assert pedir_codigo(client).status_code == 429


def test_conta_excluida_nao_recebe_codigo(client, cliente_logado, emails):
    _, headers = cliente_logado
    resposta = client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO, "confirmacao": "EXCLUIR"}, headers=headers)
    assert resposta.status_code == 204, resposta.text
    pedir_codigo(client)
    assert emails == []
