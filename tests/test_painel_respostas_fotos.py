"""
Painel do profissional, resposta pública às avaliações e fotos no chat.
"""
from decimal import Decimal

from app import models
from tests.conftest import PNG_1PX, SENHA_PADRAO, aceitar_e_pagar


# ---------- Painel ----------
def test_painel_com_ganhos_e_a_receber(client, pedido_concluido, prestador_logado, cliente_logado, servico):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    # Um segundo pedido, aceito e pago: o dinheiro fica "a receber"
    outro = client.post("/pedidos", headers=headers_cliente, json={
        "servico_id": servico["id"], "data_desejada": pedido_concluido["data_desejada"], "endereco": "Rua B, 2",
    }).json()
    aceitar_e_pagar(client, outro["id"], headers_prestador, headers_cliente)

    painel = client.get("/me/painel", headers=headers_prestador).json()
    assert len(painel["meses"]) == 6
    atual = painel["meses"][-1]
    # 120,00 com 5% de taxa: 114,00 para o prestador
    assert Decimal(atual["ganhos"]) == Decimal("114.00") and atual["servicos_concluidos"] == 1
    assert Decimal(painel["a_receber"]) == Decimal("114.00")
    assert painel["servicos_em_andamento"] == 1
    assert painel["pedidos_esperando_resposta"] == 0


def test_painel_conta_pedidos_pendentes(client, pedido, prestador_logado):
    _, headers = prestador_logado
    assert client.get("/me/painel", headers=headers).json()["pedidos_esperando_resposta"] == 1


def test_visitas_no_perfil(client, servico, prestador_logado):
    joao, headers = prestador_logado
    for _ in range(3):
        client.get(f"/prestadores/{joao['id']}")
    assert client.get("/me/painel", headers=headers).json()["visitas_perfil_30_dias"] == 3


def test_painel_de_quem_nao_tem_nada(client, cliente_logado):
    _, headers = cliente_logado
    painel = client.get("/me/painel", headers=headers).json()
    assert Decimal(painel["a_receber"]) == 0 and painel["visitas_perfil_30_dias"] == 0


def test_painel_exige_login(client):
    assert client.get("/me/painel").status_code == 401


# ---------- Resposta às avaliações ----------
def avaliar(client, pedido_id, headers):
    resposta = client.post(f"/pedidos/{pedido_id}/avaliacao", json={"nota": 3, "comentario": "Atrasou um pouco"},
                           headers=headers)
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def test_responder_avaliacao(client, pedido_concluido, prestador_logado, cliente_logado, db):
    joao, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    avaliacao = avaliar(client, pedido_concluido["id"], headers_cliente)
    assert client.get("/me/painel", headers=headers_prestador).json()["avaliacoes_sem_resposta"] == 1

    resposta = client.post(f"/avaliacoes/{avaliacao['id']}/resposta", json={"texto": "  Desculpe, o trânsito estava parado!  "},
                           headers=headers_prestador)
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["resposta"] == "Desculpe, o trânsito estava parado!"

    # Aparece no perfil público, junto da avaliação
    perfil = client.get(f"/prestadores/{joao['id']}").json()
    assert perfil["ultimas_avaliacoes"][0]["resposta"] == "Desculpe, o trânsito estava parado!"
    # O cliente é avisado
    assert db.query(models.Notificacao).filter_by(tipo="avaliacao_respondida").count() == 1


def test_so_uma_resposta_e_so_do_avaliado(client, pedido_concluido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    avaliacao = avaliar(client, pedido_concluido["id"], headers_cliente)
    url = f"/avaliacoes/{avaliacao['id']}/resposta"
    assert client.post(url, json={"texto": "Obrigado!"}, headers=headers_cliente).status_code == 404
    assert client.post(url, json={"texto": "Obrigado!"}, headers=headers_prestador).status_code == 200
    assert client.post(url, json={"texto": "De novo"}, headers=headers_prestador).status_code == 409
    assert client.post("/avaliacoes/999/resposta", json={"texto": "Oi"}, headers=headers_prestador).status_code == 404


def test_resposta_vazia(client, pedido_concluido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    avaliacao = avaliar(client, pedido_concluido["id"], headers_cliente)
    resposta = client.post(f"/avaliacoes/{avaliacao['id']}/resposta", json={"texto": "   "}, headers=headers_prestador)
    assert resposta.status_code == 422


# ---------- Fotos no chat ----------
def mandar_foto(client, pedido_id, headers, texto="Olha o vazamento"):
    return client.post(
        f"/pedidos/{pedido_id}/mensagens/foto", data={"texto": texto},
        files={"foto": ("vazamento.png", PNG_1PX, "image/png")}, headers=headers,
    )


def test_mandar_e_ver_foto(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    resposta = mandar_foto(client, pedido["id"], headers_cliente)
    assert resposta.status_code == 201, resposta.text
    mensagem = resposta.json()
    assert mensagem["texto"] == "Olha o vazamento"
    assert mensagem["foto_url"] == f"/pedidos/{pedido['id']}/mensagens/{mensagem['id']}/foto"
    assert "foto" not in mensagem  # o nome do arquivo não sai da API

    # Os dois do pedido veem; a foto vem com cache privado
    for headers in (headers_cliente, headers_prestador):
        foto = client.get(mensagem["foto_url"], headers=headers)
        assert foto.status_code == 200 and foto.content == PNG_1PX
        assert "private" in foto.headers["cache-control"]


def test_foto_sem_legenda(client, pedido, cliente_logado):
    _, headers = cliente_logado
    assert mandar_foto(client, pedido["id"], headers, texto="").json()["texto"] == ""


def test_foto_e_privada(client, pedido, cliente_logado, criar_usuario, login):
    _, headers = cliente_logado
    mensagem = mandar_foto(client, pedido["id"], headers).json()
    assert client.get(mensagem["foto_url"]).status_code == 401
    criar_usuario("cliente", email="intrusa@teste.com")
    assert client.get(mensagem["foto_url"], headers=login("intrusa@teste.com")).status_code == 404
    assert client.get("/uploads/" + mensagem["foto_url"].rsplit("/", 1)[-1]).status_code == 404


def test_arquivo_que_nao_e_imagem(client, pedido, cliente_logado):
    _, headers = cliente_logado
    resposta = client.post(
        f"/pedidos/{pedido['id']}/mensagens/foto", files={"foto": ("x.pdf", b"%PDF-1.4", "application/pdf")},
        headers=headers,
    )
    assert resposta.status_code == 415


def test_foto_em_conversa_fechada(client, pedido, cliente_logado):
    _, headers = cliente_logado
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "cancelado"}, headers=headers)
    assert mandar_foto(client, pedido["id"], headers).status_code == 409


def test_excluir_conta_apaga_as_fotos_do_chat(client, pedido, cliente_logado, prestador_logado, tmp_path):
    _, headers_cliente = cliente_logado
    _, headers_prestador = prestador_logado
    mensagem = mandar_foto(client, pedido["id"], headers_cliente).json()
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "cancelado"}, headers=headers_cliente)
    assert client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers_cliente).status_code == 204
    # A outra pessoa não consegue mais abrir a foto (o arquivo foi apagado)
    assert client.get(mensagem["foto_url"], headers=headers_prestador).status_code == 404
    assert list((tmp_path / "privado").glob("*")) == []


def test_perfil_aberto_pelo_proprio_nao_conta_visita(client, servico, prestador_logado):
    """Com ?contar=false (o app manda quando é o próprio), a visita não entra no painel."""
    prestador, headers = prestador_logado
    client.get(f"/prestadores/{prestador['id']}?contar=false")
    painel = client.get("/me/painel", headers=headers).json()
    assert painel["visitas_perfil_30_dias"] == 0
