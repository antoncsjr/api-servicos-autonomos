"""
Contestação com provas:
- o motivo precisa ser bem explicado (mínimo 30 caracteres);
- pelo menos 1 foto (no máximo 5) é obrigatória;
- as fotos são PRIVADAS: só o cliente e o prestador do pedido veem, com login;
- nada fica gravado pela metade se algo estiver errado.
"""
import pytest

from app import arquivos, config, models
from tests.conftest import (
    MOTIVO_DETALHADO, PNG_1PX, contestar, levar_ate_em_andamento, mudar_status,
)


@pytest.fixture
def aguardando(client, pedido, prestador_logado, cliente_logado):
    """Pedido em que o prestador já disse "terminei": o cliente pode contestar."""
    _, h_prestador = prestador_logado
    _, h_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], h_prestador, h_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", h_prestador)
    return pedido


def fotos_no_disco():
    pasta = arquivos.PASTA_PRIVADA
    return list(pasta.iterdir()) if pasta.exists() else []


# ---------- Contestar ----------
def test_contesta_com_motivo_e_fotos(client, aguardando, cliente_logado, prestador_logado):
    resposta = contestar(client, aguardando["id"], cliente_logado[1], fotos=3)
    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["status"] == "em_disputa"
    assert corpo["motivo_contestacao"] == MOTIVO_DETALHADO
    assert len(corpo["fotos_contestacao"]) == 3
    assert corpo["fotos_contestacao"][0]["url"].startswith(f"/pedidos/{aguardando['id']}/contestacao/fotos/")
    assert len(fotos_no_disco()) == 3
    # O prestador também vê as fotos no pedido (para poder responder)
    do_prestador = client.get(f"/pedidos/{aguardando['id']}", headers=prestador_logado[1]).json()
    assert len(do_prestador["fotos_contestacao"]) == 3


@pytest.mark.parametrize("motivo", ["ruim", "Não ficou bom", "   " + "a" * 29 + "   "])
def test_motivo_curto_e_recusado(client, aguardando, cliente_logado, motivo):
    resposta = contestar(client, aguardando["id"], cliente_logado[1], motivo=motivo)
    assert resposta.status_code == 422
    assert "Explique melhor o problema" in resposta.json()["detail"]
    assert fotos_no_disco() == []  # nada gravado


def test_motivo_longo_demais(client, aguardando, cliente_logado):
    motivo = "a" * (config.MOTIVO_MAXIMO + 1)
    assert contestar(client, aguardando["id"], cliente_logado[1], motivo=motivo).status_code == 422


def test_sem_foto_e_recusado(client, aguardando, cliente_logado):
    resposta = contestar(client, aguardando["id"], cliente_logado[1], fotos=0)
    assert resposta.status_code == 422
    assert "pelo menos 1 foto" in resposta.json()["detail"]
    # O pedido continua aguardando: dá para tentar de novo, agora com foto
    pedido = client.get(f"/pedidos/{aguardando['id']}", headers=cliente_logado[1]).json()
    assert pedido["status"] == "aguardando_confirmacao"


def test_mais_de_5_fotos_e_recusado(client, aguardando, cliente_logado):
    resposta = contestar(client, aguardando["id"], cliente_logado[1], fotos=6)
    assert resposta.status_code == 422
    assert fotos_no_disco() == []


def test_arquivo_que_nao_e_imagem_nao_grava_nada(client, aguardando, cliente_logado):
    resposta = client.post(
        f"/pedidos/{aguardando['id']}/contestar",
        data={"motivo": MOTIVO_DETALHADO},
        files=[
            ("fotos", ("boa.png", PNG_1PX, "image/png")),
            ("fotos", ("virus.exe", b"MZ...", "application/octet-stream")),
        ],
        headers=cliente_logado[1],
    )
    assert resposta.status_code == 415
    assert fotos_no_disco() == []  # nem a foto boa ficou perdida no disco


def test_prestador_nao_contesta(client, aguardando, prestador_logado):
    assert contestar(client, aguardando["id"], prestador_logado[1]).status_code == 403


# ---------- Fotos privadas ----------
def url_da_primeira_foto(client, pedido_id, headers):
    resposta = contestar(client, pedido_id, headers)
    return resposta.json()["fotos_contestacao"][0]["url"]


def test_cliente_e_prestador_veem_a_foto(client, aguardando, cliente_logado, prestador_logado):
    url = url_da_primeira_foto(client, aguardando["id"], cliente_logado[1])
    for headers in (cliente_logado[1], prestador_logado[1]):
        resposta = client.get(url, headers=headers)
        assert resposta.status_code == 200
        assert resposta.content == PNG_1PX
        assert "private" in resposta.headers["cache-control"]


def test_sem_login_nao_ve(client, aguardando, cliente_logado):
    url = url_da_primeira_foto(client, aguardando["id"], cliente_logado[1])
    assert client.get(url).status_code == 401


def test_outra_pessoa_nao_ve(client, aguardando, cliente_logado, criar_usuario, login):
    url = url_da_primeira_foto(client, aguardando["id"], cliente_logado[1])
    criar_usuario("curioso", email="curioso@teste.com")
    assert client.get(url, headers=login("curioso@teste.com")).status_code == 404


def test_foto_de_outro_pedido_nao_vale(client, aguardando, cliente_logado):
    url = url_da_primeira_foto(client, aguardando["id"], cliente_logado[1])
    foto_id = url.rsplit("/", 1)[-1]
    # Mesmo id de foto, mas pendurado em outro número de pedido
    assert client.get(f"/pedidos/9999/contestacao/fotos/{foto_id}", headers=cliente_logado[1]).status_code == 404


def test_fotos_nao_ficam_na_pasta_publica(client, aguardando, cliente_logado):
    url_da_primeira_foto(client, aguardando["id"], cliente_logado[1])
    publicas = [p for p in arquivos.PASTA_UPLOADS.iterdir() if p.is_file()]
    assert publicas == []


# ---------- LGPD ----------
def test_excluir_conta_apaga_as_fotos(client, db, aguardando, cliente_logado):
    _, headers = cliente_logado
    contestar(client, aguardando["id"], headers, fotos=2)
    mudar_status(client, aguardando["id"], "concluido", headers)  # acordo: resolveu e confirmou
    assert client.post("/me/excluir-conta", json={"senha": "Chave-Teste-2026"}, headers=headers).status_code == 204
    assert fotos_no_disco() == []
    assert db.query(models.FotoContestacao).count() == 0
