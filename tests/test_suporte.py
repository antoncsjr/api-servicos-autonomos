"""
"Fale com a gente": mensagens para a equipe (com e sem login) e as respostas.
"""
from sqlalchemy import select

from app import models
from tests.test_equipe_disputas import admin  # noqa: F401 (fixture)
from tests.test_lgpd import excluir_conta

MENSAGEM = "Não consigo ver o pagamento do meu pedido de ontem"


def mandar(client, headers=None, **mudar):
    corpo = {"assunto": "pagamento", "mensagem": MENSAGEM}
    corpo.update(mudar)
    return client.post("/suporte", json=corpo, headers=headers or {})


def test_logado_manda_e_ve_a_resposta_no_app(client, cliente_logado, admin, db):  # noqa: F811
    ana, headers = cliente_logado
    resposta = mandar(client, headers)
    assert resposta.status_code == 201, resposta.text
    chamado_id = resposta.json()["id"]

    # A equipe vê na fila, com quem mandou
    [na_fila] = client.get("/admin/suporte", headers=admin).json()
    assert na_fila["usuario"]["nome"] and na_fila["mensagem"] == MENSAGEM

    resposta = client.post(f"/admin/suporte/{chamado_id}/responder", headers=admin,
                           json={"resposta": "Já conferimos: o pagamento caiu hoje."})
    assert resposta.status_code == 200, resposta.text

    [minha] = client.get("/me/suporte", headers=headers).json()
    assert minha["resposta"] == "Já conferimos: o pagamento caiu hoje." and minha["respondido_em"]
    aviso = db.scalars(select(models.Notificacao).where(models.Notificacao.usuario_id == ana["id"])).all()[-1]
    assert aviso.tipo == "resposta_suporte" and "pagamento" not in aviso.texto  # o texto fica no app

    # Responder de novo não vale
    assert client.post(f"/admin/suporte/{chamado_id}/responder", headers=admin,
                       json={"resposta": "Outra resposta"}).status_code == 409


def test_sem_login_precisa_de_email_e_recebe_por_email(client, admin, capsys):  # noqa: F811
    assert mandar(client, assunto="conta").status_code == 422
    resposta = mandar(client, assunto="conta", email_contato=" Ana@Teste.com ",
                      mensagem="Trocaram minha senha e não consigo entrar")
    assert resposta.status_code == 201, resposta.text

    [na_fila] = client.get("/admin/suporte", headers=admin).json()
    assert na_fila["usuario"] is None and na_fila["email_contato"] == "ana@teste.com"
    client.post(f"/admin/suporte/{na_fila['id']}/responder", headers=admin,
                json={"resposta": "Bloqueamos a conta; responda com seus dados."})
    saida = capsys.readouterr().out  # EMAIL_MODO=terminal: o e-mail aparece no terminal
    assert "ana@teste.com" in saida and "Bloqueamos a conta" in saida


def test_sem_login_tem_limite_por_ip(client):
    for _ in range(5):
        assert mandar(client, email_contato="x@teste.com").status_code == 201
    assert mandar(client, email_contato="x@teste.com").status_code == 429


def test_logado_tem_limite_por_dia(client, cliente_logado):
    for _ in range(5):
        assert mandar(client, cliente_logado[1]).status_code == 201
    assert mandar(client, cliente_logado[1]).status_code == 429


def test_mensagem_curta_e_pedido_de_outro(client, pedido, cliente_logado, criar_usuario, login):
    assert mandar(client, cliente_logado[1], mensagem="oi").status_code == 422
    assert mandar(client, cliente_logado[1], pedido_id=pedido["id"]).status_code == 201
    criar_usuario("cliente", email="outra@teste.com")
    assert mandar(client, login("outra@teste.com"), pedido_id=pedido["id"]).status_code == 404


def test_so_a_equipe_ve_a_fila(client, cliente_logado):
    assert client.get("/admin/suporte", headers=cliente_logado[1]).status_code == 403
    assert client.get("/admin/suporte").status_code == 401


def test_exporta_e_apaga_com_a_conta(client, cliente_logado, db):
    _, headers = cliente_logado
    mandar(client, headers)
    exportado = client.get("/me/exportar", headers=headers).json()
    assert exportado["mensagens_para_a_equipe"][0]["mensagem"] == MENSAGEM
    assert excluir_conta(client, headers).status_code == 204
    assert db.scalars(select(models.Chamado)).all() == []
