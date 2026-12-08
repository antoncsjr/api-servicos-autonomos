"""
Resposta do prestador à contestação (o outro lado):
- só o prestador, só com o pedido em disputa, e uma vez só;
- texto bem explicado (mínimo 30 caracteres), fotos opcionais (até 5);
- as fotos de cada lado ficam marcadas ("cliente" / "prestador") e são privadas;
- o cliente é avisado.
"""
import pytest

from app import arquivos, models
from tests.conftest import PNG_1PX, contestar, levar_ate_em_andamento, mudar_status

RESPOSTA = "Troquei a resistência e testei na frente da cliente; o vazamento é de outro cano"


@pytest.fixture
def em_disputa(client, pedido, prestador_logado, cliente_logado):
    _, h_prestador = prestador_logado
    _, h_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], h_prestador, h_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", h_prestador)
    contestar(client, pedido["id"], h_cliente, fotos=2)
    return pedido


def responder(client, pedido_id, headers, resposta=RESPOSTA, fotos=0):
    enviados = [("fotos", (f"pronto{i}.png", PNG_1PX, "image/png")) for i in range(fotos)]
    return client.post(
        f"/pedidos/{pedido_id}/responder-contestacao", data={"resposta": resposta},
        files=enviados or None, headers=headers,
    )


def test_prestador_responde_com_fotos(client, em_disputa, prestador_logado, cliente_logado):
    resposta = responder(client, em_disputa["id"], prestador_logado[1], fotos=2)
    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["resposta_contestacao"] == RESPOSTA
    assert corpo["respondido_em"]
    assert corpo["status"] == "em_disputa"  # responder não resolve sozinho: continua em disputa
    lados = [f["lado"] for f in corpo["fotos_contestacao"]]
    assert lados == ["cliente", "cliente", "prestador", "prestador"]
    # O cliente vê a resposta e as fotos
    do_cliente = client.get(f"/pedidos/{em_disputa['id']}", headers=cliente_logado[1]).json()
    assert do_cliente["resposta_contestacao"] == RESPOSTA
    assert len(do_cliente["fotos_contestacao"]) == 4


def test_fotos_sao_opcionais_na_resposta(client, em_disputa, prestador_logado):
    resposta = responder(client, em_disputa["id"], prestador_logado[1], fotos=0)
    assert resposta.status_code == 200
    assert [f["lado"] for f in resposta.json()["fotos_contestacao"]] == ["cliente", "cliente"]


def test_resposta_curta_e_recusada(client, em_disputa, prestador_logado):
    resposta = responder(client, em_disputa["id"], prestador_logado[1], resposta="Fiz tudo certo")
    assert resposta.status_code == 422
    assert "Explique melhor a sua versão" in resposta.json()["detail"]


def test_mais_de_5_fotos_e_recusado(client, em_disputa, prestador_logado):
    assert responder(client, em_disputa["id"], prestador_logado[1], fotos=6).status_code == 422


def test_responde_uma_vez_so(client, em_disputa, prestador_logado):
    assert responder(client, em_disputa["id"], prestador_logado[1]).status_code == 200
    segunda = responder(client, em_disputa["id"], prestador_logado[1], resposta=RESPOSTA + " (mudei de ideia)")
    assert segunda.status_code == 409


def test_cliente_nao_responde_pelo_prestador(client, em_disputa, cliente_logado):
    assert responder(client, em_disputa["id"], cliente_logado[1]).status_code == 403


def test_so_responde_em_disputa(client, pedido, prestador_logado):
    assert responder(client, pedido["id"], prestador_logado[1]).status_code == 409


def test_outra_pessoa_nao_ve_nem_responde(client, em_disputa, criar_usuario, login):
    criar_usuario("curioso", email="curioso@teste.com")
    assert responder(client, em_disputa["id"], login("curioso@teste.com")).status_code == 404


def test_cliente_e_avisado(client, em_disputa, prestador_logado, cliente_logado):
    responder(client, em_disputa["id"], prestador_logado[1])
    tipos = [a["tipo"] for a in client.get("/me/notificacoes", headers=cliente_logado[1]).json()]
    assert tipos[0] == "contestacao_respondida"


def test_foto_da_resposta_e_privada(client, em_disputa, prestador_logado, cliente_logado, criar_usuario, login):
    corpo = responder(client, em_disputa["id"], prestador_logado[1], fotos=1).json()
    url = [f["url"] for f in corpo["fotos_contestacao"] if f["lado"] == "prestador"][0]
    assert client.get(url, headers=cliente_logado[1]).status_code == 200
    assert client.get(url).status_code == 401
    criar_usuario("curioso", email="curioso@teste.com")
    assert client.get(url, headers=login("curioso@teste.com")).status_code == 404


def test_excluir_conta_do_prestador_apaga_so_as_fotos_dele(client, db, em_disputa, prestador_logado, cliente_logado):
    _, h_prestador = prestador_logado
    responder(client, em_disputa["id"], h_prestador, fotos=1)
    mudar_status(client, em_disputa["id"], "concluido", cliente_logado[1])  # acordo: o cliente confirmou
    # Com dinheiro na carteira a conta não pode ser excluída: o prestador saca tudo antes
    client.put("/me/carteira/pix", json={"tipo": "cpf", "chave": "529.982.247-25", "senha": "Chave-Teste-2026"},
               headers=h_prestador)
    saldo = client.get("/me/carteira", headers=h_prestador).json()["saldo_disponivel"]
    if float(saldo) > 0:
        assert client.post("/me/saques", json={"valor": saldo}, headers=h_prestador).status_code == 201
    assert client.post("/me/excluir-conta", json={"senha": "Chave-Teste-2026"}, headers=h_prestador).status_code == 204
    lados = [f.lado for f in db.query(models.FotoContestacao).all()]
    assert lados == ["cliente", "cliente"]  # as provas da cliente continuam (são dela)
    assert len(list(arquivos.PASTA_PRIVADA.iterdir())) == 2
