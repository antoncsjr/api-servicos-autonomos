"""
E-mail da conta: confirmação no cadastro, troca com senha + código e o aviso
no e-mail antigo. Também a "versão da sessão": trocar a senha derruba na hora
os tokens de acesso antigos.
"""
import re

import pytest

from app import models
from app.routers import auth, email_conta
from tests.conftest import SENHA_PADRAO


@pytest.fixture
def emails(monkeypatch):
    """Troca o envio por uma lista: o teste lê o código que "chegou" no e-mail."""
    enviados = []
    monkeypatch.setattr(email_conta, "enviar_email", lambda para, assunto, texto: enviados.append((para, texto)))
    return enviados


def codigo_para(emails, email):
    texto = [t for para, t in emails if para == email][-1]
    return re.search(r"\b(\d{6})\b", texto).group(1)


def errado(codigo):
    return f"{(int(codigo) + 1) % 1_000_000:06d}"


# ---------- Confirmação do cadastro ----------
def test_cadastro_manda_codigo_e_comeca_sem_confirmar(client, emails, criar_usuario, login):
    usuario = criar_usuario("cliente", email="ana@teste.com")

    assert usuario["email_confirmado"] is False
    assert [para for para, _ in emails] == ["ana@teste.com"]


def test_confirmar_email_do_cadastro(client, emails, criar_usuario, login):
    criar_usuario("cliente", email="ana@teste.com")
    headers = login("ana@teste.com")

    resposta = client.post("/me/email/confirmar", json={"codigo": codigo_para(emails, "ana@teste.com")}, headers=headers)

    assert resposta.status_code == 200
    assert resposta.json()["email_confirmado"] is True


def test_codigo_errado_nao_confirma(client, emails, criar_usuario, login):
    criar_usuario("cliente", email="ana@teste.com")
    headers = login("ana@teste.com")
    codigo = codigo_para(emails, "ana@teste.com")

    resposta = client.post("/me/email/confirmar", json={"codigo": errado(codigo)}, headers=headers)

    assert resposta.status_code == 400
    assert client.get("/auth/me", headers=headers).json()["email_confirmado"] is False


def test_codigo_morre_depois_de_muitos_chutes(client, emails, criar_usuario, login):
    criar_usuario("cliente", email="ana@teste.com")
    headers = login("ana@teste.com")
    codigo = codigo_para(emails, "ana@teste.com")
    for _ in range(5):
        client.post("/me/email/confirmar", json={"codigo": errado(codigo)}, headers=headers)

    # Mesmo acertando agora, não vale mais (e o limite de tentativas segura)
    resposta = client.post("/me/email/confirmar", json={"codigo": codigo}, headers=headers)
    assert resposta.status_code in (400, 429)


def test_reenviar_invalida_o_codigo_anterior(client, emails, criar_usuario, login):
    criar_usuario("cliente", email="ana@teste.com")
    headers = login("ana@teste.com")
    primeiro = codigo_para(emails, "ana@teste.com")

    assert client.post("/me/email/reenviar-confirmacao", headers=headers).status_code == 202
    segundo = codigo_para(emails, "ana@teste.com")

    if primeiro != segundo:
        assert client.post("/me/email/confirmar", json={"codigo": primeiro}, headers=headers).status_code == 400
    assert client.post("/me/email/confirmar", json={"codigo": segundo}, headers=headers).status_code == 200


def test_reenviar_quando_ja_confirmado_da_409(client, emails, criar_usuario, login):
    criar_usuario("cliente", email="ana@teste.com")
    headers = login("ana@teste.com")
    client.post("/me/email/confirmar", json={"codigo": codigo_para(emails, "ana@teste.com")}, headers=headers)

    assert client.post("/me/email/reenviar-confirmacao", headers=headers).status_code == 409


# ---------- Troca de e-mail ----------
def pedir_troca(client, headers, email_novo="ana.nova@teste.com", senha=SENHA_PADRAO):
    return client.post("/me/email/trocar", json={"senha_atual": senha, "email_novo": email_novo}, headers=headers)


def test_trocar_email_exige_senha(client, emails, cliente_logado):
    _, headers = cliente_logado

    resposta = pedir_troca(client, headers, senha="senha-errada")

    assert resposta.status_code == 400
    assert "ana.nova@teste.com" not in [para for para, _ in emails]


def test_troca_so_vale_depois_do_codigo(client, emails, cliente_logado, login):
    _, headers = cliente_logado

    assert pedir_troca(client, headers).status_code == 202
    # Antes do código: o e-mail continua o antigo (o login antigo funciona)
    assert client.get("/auth/me", headers=headers).json()["email"] == "ana@teste.com"

    codigo = codigo_para(emails, "ana.nova@teste.com")
    resposta = client.post("/me/email/confirmar", json={"codigo": codigo}, headers=headers)

    assert resposta.status_code == 200
    assert resposta.json()["email"] == "ana.nova@teste.com"
    assert resposta.json()["email_confirmado"] is True
    login("ana.nova@teste.com")  # entra com o e-mail novo


def test_email_antigo_recebe_aviso_sem_o_email_novo(client, emails, cliente_logado, db):
    usuario, headers = cliente_logado
    pedir_troca(client, headers)
    client.post("/me/email/confirmar", json={"codigo": codigo_para(emails, "ana.nova@teste.com")}, headers=headers)

    aviso = [texto for para, texto in emails if para == "ana@teste.com"][-1]
    assert "alterado" in aviso or "trocado" in aviso
    assert "ana.nova" not in aviso  # não entrega o e-mail novo (do golpista, se for golpe)
    tipos = [n.tipo for n in db.query(models.Notificacao).filter_by(usuario_id=usuario["id"])]
    assert "email_alterado" in tipos


def test_nao_troca_para_email_de_outra_pessoa(client, emails, cliente_logado, criar_usuario):
    _, headers = cliente_logado
    criar_usuario("cliente", email="carlos@teste.com")

    assert pedir_troca(client, headers, email_novo="carlos@teste.com").status_code == 409


def test_email_ocupado_enquanto_o_codigo_viajava(client, emails, cliente_logado, criar_usuario):
    _, headers = cliente_logado
    pedir_troca(client, headers, email_novo="carlos@teste.com")
    codigo = codigo_para(emails, "carlos@teste.com")
    criar_usuario("cliente", email="carlos@teste.com")  # alguém se cadastrou antes

    resposta = client.post("/me/email/confirmar", json={"codigo": codigo}, headers=headers)

    assert resposta.status_code == 409
    assert client.get("/auth/me", headers=headers).json()["email"] == "ana@teste.com"


def test_codigo_do_email_novo_nao_vale_para_outra_conta(client, emails, cliente_logado, prestador_logado):
    _, headers_ana = cliente_logado
    _, headers_joao = prestador_logado
    pedir_troca(client, headers_ana)
    codigo = codigo_para(emails, "ana.nova@teste.com")

    assert client.post("/me/email/confirmar", json={"codigo": codigo}, headers=headers_joao).status_code == 400


def test_trocar_email_sem_login_401(client):
    assert client.post("/me/email/trocar", json={"senha_atual": "x", "email_novo": "a@b.com"}).status_code == 401


# ---------- Versão da sessão ----------
def test_trocar_senha_derruba_o_token_de_acesso_antigo(client, cliente_logado):
    _, headers_antigo = cliente_logado

    resposta = client.post(
        "/auth/trocar-senha", json={"senha_atual": SENHA_PADRAO, "nova_senha": "OutraSenha#2026"}, headers=headers_antigo,
    )
    assert resposta.status_code == 200

    # O token de antes (que um invasor poderia ter) não vale mais, nem por 1 minuto
    assert client.get("/auth/me", headers=headers_antigo).status_code == 401
    novo = {"Authorization": f"Bearer {resposta.json()['access_token']}"}
    assert client.get("/auth/me", headers=novo).status_code == 200


def test_redefinir_senha_derruba_o_token_de_acesso_antigo(client, cliente_logado, monkeypatch):
    _, headers_antigo = cliente_logado
    enviados = []
    monkeypatch.setattr(auth, "enviar_email", lambda para, assunto, texto: enviados.append(texto))
    client.post("/auth/esqueci-senha", json={"email": "ana@teste.com"})
    codigo = re.search(r"\b(\d{6})\b", enviados[-1]).group(1)

    resposta = client.post(
        "/auth/redefinir-senha", json={"email": "ana@teste.com", "codigo": codigo, "nova_senha": "OutraSenha#2026"},
    )
    assert resposta.status_code == 200
    assert client.get("/auth/me", headers=headers_antigo).status_code == 401
