"""
Filtro de palavras ofensivas nos textos públicos (exigência da App Store, diretriz 1.2).
"""
import pytest

from app.moderacao import MENSAGEM, tem_ofensa
from tests.conftest import PNG_1PX


@pytest.mark.parametrize("texto", [
    "Que merda de serviço",
    "MERDA",
    "porraaaa",          # letras repetidas
    "p0rr4",             # números no lugar de letras
    "Profissional otário",  # com acento
    "uns otarios",       # plural
    "fdp",
    "vai, idiota!",
])
def test_barra_ofensas(texto):
    assert tem_ofensa(texto)


@pytest.mark.parametrize("texto", [
    "Ótimo custo-benefício",       # "cu" dentro de "custo" não conta
    "Conserto de computador",      # "puta" dentro de "computador" não conta
    "Pintura de casa em Curitiba - PR",
    "Instalação de chuveiro por R$ 150,00",
    "Corra que ainda tem horário",
    "Pica-pau no jardim",          # palavra com outro sentido fica de fora
    "",
    None,
])
def test_nao_barra_texto_normal(texto):
    assert not tem_ofensa(texto)


def test_anuncio_com_ofensa_e_recusado(client, prestador_logado, categoria):
    _, headers = prestador_logado
    resposta = client.post("/servicos", headers=headers, json={
        "titulo": "Serviço de merda", "preco": "50.00", "unidade_preco": "por_servico",
        "categoria_id": categoria["id"],
    })
    assert resposta.status_code == 422
    assert MENSAGEM in resposta.text


def test_bio_com_ofensa_e_recusada(client, prestador_logado):
    _, headers = prestador_logado
    assert client.patch("/me", headers=headers, json={"bio": "Não aceito cliente otário"}).status_code == 422
    assert client.patch("/me", headers=headers, json={"bio": "Eletricista há 10 anos"}).status_code == 200


def test_legenda_com_ofensa_e_recusada(client, prestador_logado, categoria):
    _, headers = prestador_logado
    servico = client.post("/servicos", headers=headers, json={
        "titulo": "Instalação de chuveiro", "preco": "120.00", "unidade_preco": "por_servico",
        "categoria_id": categoria["id"],
    }).json()
    resposta = client.post(
        f"/servicos/{servico['id']}/fotos", headers=headers,
        files={"arquivo": ("foto.png", PNG_1PX, "image/png")}, data={"legenda": "olha essa porra"},
    )
    assert resposta.status_code == 422 and resposta.json()["detail"] == MENSAGEM
    assert client.get(f"/servicos/{servico['id']}").json()["fotos"] == []  # nada foi gravado
