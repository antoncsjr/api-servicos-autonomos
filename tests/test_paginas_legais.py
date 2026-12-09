"""
Páginas públicas que as lojas exigem: Termos, Política de Privacidade e o
pedido de exclusão de conta SEM o app (Google Play).

Na exclusão pela web, o que importa testar:
- o link vai para o e-mail da conta, e a resposta da página é a MESMA exista a
  conta ou não (ninguém descobre quem tem conta);
- abrir o link NÃO exclui (programas de e-mail abrem links sozinhos): só o botão;
- o link vale uma vez, expira e um link novo cancela o anterior;
- pedido em aberto impede a exclusão, como no app.
"""
import re
from datetime import timedelta

import pytest

from app import models, textos_legais
from app.routers import paginas_legais
from app.security import agora_utc


@pytest.fixture
def emails(monkeypatch):
    enviados = []
    monkeypatch.setattr(paginas_legais, "enviar_email", lambda para, assunto, texto: enviados.append((para, texto)))
    return enviados


def token_do_email(texto):
    return re.search(r"/conta/excluir/confirmar\?t=([\w-]+)", texto).group(1)


def pedir_link(client, emails, email="ana@teste.com"):
    resposta = client.post("/conta/excluir", data={"email": email})
    assert resposta.status_code == 200, resposta.text
    return token_do_email(emails[-1][1])


# ---------- Termos e privacidade ----------
def test_termos_publicos_mostram_as_regras(client):
    resposta = client.get("/termos")
    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/html")
    assert "Termos de Uso" in resposta.text
    assert "18 anos" in resposta.text
    assert "script-src" not in resposta.headers["content-security-policy"]


def test_politica_de_privacidade_mostra_os_dados_coletados(client):
    html = client.get("/politica-de-privacidade").text
    assert "Política de Privacidade" in html
    assert "Endereco do pedido" in html
    assert "/conta/excluir" in html  # explica que dá para excluir sem o app


def test_app_recebe_os_mesmos_termos_da_pagina(client):
    # Uma fonte só: o app (GET /privacidade) e a página mostram as mesmas regras
    assert client.get("/privacidade").json()["termos"] == textos_legais.REGRAS_DE_USO


# ---------- Excluir conta sem o app ----------
def test_pagina_de_exclusao_tem_formulario_so_para_o_proprio_site(client):
    resposta = client.get("/conta/excluir")
    assert resposta.status_code == 200
    assert 'action="/conta/excluir"' in resposta.text
    politica = resposta.headers["content-security-policy"]
    assert "form-action 'self'" in politica and "script-src" not in politica
    assert resposta.headers["cache-control"] == "no-store"


def test_manda_o_link_para_o_email_da_conta(client, cliente_logado, emails):
    pedir_link(client, emails)
    assert emails[0][0] == "ana@teste.com"


def test_mesma_resposta_com_ou_sem_conta(client, cliente_logado, emails):
    com_conta = client.post("/conta/excluir", data={"email": "ana@teste.com"}).text
    sem_conta = client.post("/conta/excluir", data={"email": "ninguem@teste.com"}).text
    assert com_conta == sem_conta
    assert len(emails) == 1  # só quem tem conta recebe


def test_email_invalido(client, emails):
    resposta = client.post("/conta/excluir", data={"email": "nao-e-email"})
    assert resposta.status_code == 422
    assert emails == []


def test_abrir_o_link_nao_exclui(client, cliente_logado, emails, db):
    token = pedir_link(client, emails)
    resposta = client.get(f"/conta/excluir/confirmar?t={token}")
    assert resposta.status_code == 200
    assert "Excluir minha conta" in resposta.text
    usuario = db.get(models.Usuario, cliente_logado[0]["id"])
    db.refresh(usuario)
    assert usuario.anonimizado_em is None


def test_confirmar_exclui_e_derruba_o_login(client, cliente_logado, emails, db):
    _, headers = cliente_logado
    token = pedir_link(client, emails)
    resposta = client.post("/conta/excluir/confirmar", data={"t": token})
    assert resposta.status_code == 200
    assert "Conta excluída" in resposta.text
    usuario = db.get(models.Usuario, cliente_logado[0]["id"])
    db.refresh(usuario)
    assert usuario.anonimizado_em is not None and usuario.nome == "Usuário removido"
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_link_vale_uma_vez(client, cliente_logado, emails):
    token = pedir_link(client, emails)
    client.post("/conta/excluir/confirmar", data={"t": token})
    assert client.post("/conta/excluir/confirmar", data={"t": token}).status_code == 400


def test_link_novo_cancela_o_anterior(client, cliente_logado, emails):
    antigo = pedir_link(client, emails)
    pedir_link(client, emails)
    assert client.get(f"/conta/excluir/confirmar?t={antigo}").status_code == 400


def test_link_expirado(client, cliente_logado, emails, db):
    token = pedir_link(client, emails)
    for pedido in db.query(models.PedidoExclusaoConta):
        pedido.expira_em = agora_utc() - timedelta(minutes=1)
    db.commit()
    assert client.post("/conta/excluir/confirmar", data={"t": token}).status_code == 400


def test_link_inventado(client):
    assert client.get("/conta/excluir/confirmar?t=inventado").status_code == 400
    assert client.post("/conta/excluir/confirmar", data={"t": ""}).status_code == 400


def test_guarda_so_o_hash_do_link(client, cliente_logado, emails, db):
    token = pedir_link(client, emails)
    salvo = db.query(models.PedidoExclusaoConta).one()
    assert token not in salvo.token_hash


def test_pedido_em_aberto_impede_e_o_link_continua_valendo(client, pedido, emails, db):
    token = pedir_link(client, emails)
    resposta = client.post("/conta/excluir/confirmar", data={"t": token})
    assert resposta.status_code == 409
    assert "pedidos em aberto" in resposta.text
    assert client.get(f"/conta/excluir/confirmar?t={token}").status_code == 200


def test_limite_de_pedidos_por_email(client, cliente_logado, emails):
    for _ in range(3):
        client.post("/conta/excluir", data={"email": "ana@teste.com"})
    resposta = client.post("/conta/excluir", data={"email": "ana@teste.com"})
    assert resposta.status_code == 429
    assert len(emails) == 3
