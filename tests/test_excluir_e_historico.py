"""
Testes de "excluir anúncio" e do Histórico de pedidos ("tirar da lista").
"""
from datetime import timedelta

from sqlalchemy import select

from app import config, models
from app.security import agora_utc
from tests.conftest import PNG_1PX, mudar_status


def enviar_foto(client, servico_id, headers):
    resposta = client.post(
        f"/servicos/{servico_id}/fotos", headers=headers,
        files={"arquivo": ("foto.png", PNG_1PX, "image/png")},
    )
    assert resposta.status_code == 201, resposta.text


# ---------------- Excluir anúncio ----------------
def test_anuncio_sem_pedidos_e_apagado_de_verdade(client, db, servico, prestador_logado):
    _, headers = prestador_logado
    enviar_foto(client, servico["id"], headers)

    resposta = client.delete(f"/servicos/{servico['id']}", headers=headers)
    assert resposta.status_code == 204

    assert db.get(models.Servico, servico["id"]) is None
    assert db.scalars(select(models.FotoTrabalho)).all() == []
    assert client.get("/me/servicos", headers=headers).json() == []
    # Sem nenhum anúncio, a pessoa volta a ver o convite "Oferecer meus serviços"
    assert client.get("/auth/me", headers=headers).json()["oferece_servicos"] is False


def test_anuncio_com_pedido_em_aberto_nao_pode_ser_excluido(client, pedido, prestador_logado):
    _, headers = prestador_logado
    resposta = client.delete(f"/servicos/{pedido['servico']['id']}", headers=headers)
    assert resposta.status_code == 409
    assert "pausar" in resposta.json()["detail"]


def test_anuncio_com_pedidos_antigos_some_mas_o_pedido_continua(
    client, db, pedido, prestador_logado, cliente_logado,
):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    servico_id = pedido["servico"]["id"]
    enviar_foto(client, servico_id, headers_prestador)
    mudar_status(client, pedido["id"], "recusado", headers_prestador)

    assert client.delete(f"/servicos/{servico_id}", headers=headers_prestador).status_code == 204

    servico = db.get(models.Servico, servico_id)
    db.refresh(servico)
    assert servico.excluido_em is not None and servico.ativo is False
    assert servico.fotos == []
    # Some de "Meus anúncios", da busca e da página do serviço...
    assert client.get("/me/servicos", headers=headers_prestador).json() == []
    assert client.get("/servicos").json() == []
    assert client.get(f"/servicos/{servico_id}").status_code == 404
    # ...não dá para reativar nem excluir de novo...
    assert client.patch(f"/servicos/{servico_id}", json={"ativo": True}, headers=headers_prestador).status_code == 404
    assert client.delete(f"/servicos/{servico_id}", headers=headers_prestador).status_code == 404
    # ...mas o pedido antigo continua com o título, para os dois lados
    visto = client.get(f"/pedidos/{pedido['id']}", headers=headers_cliente).json()
    assert visto["servico"]["titulo"] == "Instalação de chuveiro"


def test_ninguem_exclui_o_anuncio_dos_outros(client, servico, cliente_logado):
    _, headers = cliente_logado
    assert client.delete(f"/servicos/{servico['id']}", headers=headers).status_code == 403


# ---------------- Histórico de pedidos ----------------
def ids(resposta):
    assert resposta.status_code == 200, resposta.text
    return [p["id"] for p in resposta.json()]


def test_pedido_terminado_vai_para_o_historico_so_de_quem_tirou(
    client, pedido, prestador_logado, cliente_logado,
):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    mudar_status(client, pedido["id"], "cancelado", headers_cliente)

    resposta = client.post(f"/pedidos/{pedido['id']}/arquivar", headers=headers_cliente)
    assert resposta.status_code == 200
    assert resposta.json()["arquivado_em"] is not None

    # Cliente: saiu da lista e está no Histórico
    assert ids(client.get("/pedidos", headers=headers_cliente)) == []
    assert ids(client.get("/pedidos?historico=true", headers=headers_cliente)) == [pedido["id"]]
    # Prestador: nada mudou para ele
    assert ids(client.get("/pedidos", headers=headers_prestador)) == [pedido["id"]]
    assert ids(client.get("/pedidos?historico=true", headers=headers_prestador)) == []
    assert client.get(f"/pedidos/{pedido['id']}", headers=headers_prestador).json()["arquivado_em"] is None


def test_pedido_em_andamento_nao_sai_da_lista(client, pedido, cliente_logado):
    _, headers = cliente_logado
    resposta = client.post(f"/pedidos/{pedido['id']}/arquivar", headers=headers)
    assert resposta.status_code == 409
    assert ids(client.get("/pedidos", headers=headers)) == [pedido["id"]]


def test_devolver_para_a_lista(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado
    client.post(f"/pedidos/{pedido_concluido['id']}/arquivar", headers=headers)
    resposta = client.post(f"/pedidos/{pedido_concluido['id']}/desarquivar", headers=headers)
    assert resposta.status_code == 200
    assert resposta.json()["arquivado_em"] is None
    assert ids(client.get("/pedidos", headers=headers)) == [pedido_concluido["id"]]
    assert ids(client.get("/pedidos?historico=true", headers=headers)) == []


def test_historico_some_depois_do_prazo_mas_o_pedido_fica_guardado(
    client, db, pedido, prestador_logado, cliente_logado,
):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    mudar_status(client, pedido["id"], "recusado", headers_prestador)
    client.post(f"/pedidos/{pedido['id']}/arquivar", headers=headers_cliente)

    # Faz de conta que foi tirado da lista há mais tempo que o prazo
    registro = db.get(models.Pedido, pedido["id"])
    registro.arquivado_cliente_em = agora_utc() - timedelta(days=config.DIAS_NO_HISTORICO, hours=1)
    db.commit()

    assert ids(client.get("/pedidos?historico=true", headers=headers_cliente)) == []
    assert ids(client.get("/pedidos", headers=headers_cliente)) == []
    # Continua guardado no servidor (prova para os dois lados)
    db.expire_all()
    assert db.get(models.Pedido, pedido["id"]) is not None


def test_quem_nao_participa_nao_arquiva(client, pedido_concluido, criar_usuario, login):
    criar_usuario("outro", email="outro@teste.com")
    headers = login("outro@teste.com")
    assert client.post(f"/pedidos/{pedido_concluido['id']}/arquivar", headers=headers).status_code == 404


# ---------- Excluir do Histórico (sem esperar os 14 dias) ----------
def test_excluir_do_historico_some_na_hora_so_para_quem_excluiu(
    client, db, pedido, prestador_logado, cliente_logado,
):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    mudar_status(client, pedido["id"], "cancelado", headers_cliente)
    client.post(f"/pedidos/{pedido['id']}/arquivar", headers=headers_cliente)
    client.post(f"/pedidos/{pedido['id']}/arquivar", headers=headers_prestador)

    assert client.delete(f"/pedidos/{pedido['id']}/historico", headers=headers_cliente).status_code == 204

    # Cliente: sumiu do Histórico (e não volta para a lista)
    assert ids(client.get("/pedidos?historico=true", headers=headers_cliente)) == []
    assert ids(client.get("/pedidos", headers=headers_cliente)) == []
    # Prestador: continua no Histórico dele
    assert ids(client.get("/pedidos?historico=true", headers=headers_prestador)) == [pedido["id"]]
    # O registro continua guardado no servidor (é prova para os dois lados)
    assert db.get(models.Pedido, pedido["id"]) is not None


def test_so_exclui_o_que_esta_no_historico(client, pedido, cliente_logado):
    _, headers_cliente = cliente_logado
    mudar_status(client, pedido["id"], "cancelado", headers_cliente)
    # Ainda na lista normal: primeiro precisa ir para o Histórico
    resposta = client.delete(f"/pedidos/{pedido['id']}/historico", headers=headers_cliente)
    assert resposta.status_code == 409
    assert ids(client.get("/pedidos", headers=headers_cliente)) == [pedido["id"]]


def test_excluido_nao_volta_para_a_lista(client, pedido, cliente_logado):
    _, headers_cliente = cliente_logado
    mudar_status(client, pedido["id"], "cancelado", headers_cliente)
    client.post(f"/pedidos/{pedido['id']}/arquivar", headers=headers_cliente)
    client.delete(f"/pedidos/{pedido['id']}/historico", headers=headers_cliente)

    assert client.post(f"/pedidos/{pedido['id']}/desarquivar", headers=headers_cliente).status_code == 409
    assert ids(client.get("/pedidos", headers=headers_cliente)) == []


def test_quem_nao_participa_nao_exclui(client, pedido_concluido, criar_usuario, login):
    criar_usuario("cliente", email="bia@teste.com")
    resposta = client.delete(f"/pedidos/{pedido_concluido['id']}/historico", headers=login("bia@teste.com"))
    assert resposta.status_code == 404

