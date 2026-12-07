"""
Testes do perfil do prestador: perfil completo, foto de perfil,
edição e desativação de serviços e remoção de fotos de trabalhos.
"""
from pathlib import Path

import pytest

from tests.conftest import AMANHA, SENHA_PADRAO
from tests.test_avaliacoes import avaliar, concluir_novo_pedido
from tests.test_servicos import PNG_1PX


def enviar_foto_servico(client, servico_id, headers, legenda="Trabalho pronto"):
    return client.post(
        f"/servicos/{servico_id}/fotos",
        files={"arquivo": ("foto.png", PNG_1PX, "image/png")},
        data={"legenda": legenda},
        headers=headers,
    )


def enviar_foto_perfil(client, headers):
    return client.put(
        "/me/foto-perfil",
        files={"arquivo": ("rosto.png", PNG_1PX, "image/png")},
        headers=headers,
    )


def arquivo_no_disco(pasta: Path, caminho: str) -> Path:
    """Caminho "/uploads/abc.png" -> arquivo de verdade na pasta temporária do teste."""
    return pasta / Path(caminho).name


# ---------- Perfil completo ----------
def test_perfil_traz_servicos_com_preco_e_fotos(client, prestador_logado, servico):
    prestador, headers = prestador_logado
    enviar_foto_servico(client, servico["id"], headers)

    perfil = client.get(f"/prestadores/{prestador['id']}").json()

    assert len(perfil["servicos"]) == 1
    servico_no_perfil = perfil["servicos"][0]
    assert servico_no_perfil["titulo"] == "Instalação de chuveiro"
    assert servico_no_perfil["preco"] == "120.00"
    assert servico_no_perfil["unidade_preco"] == "por_servico"
    assert servico_no_perfil["categoria"]["nome"] == "Elétrica"
    assert len(servico_no_perfil["fotos"]) == 1


def test_perfil_nao_mostra_contato(client, prestador_logado):
    """LGPD: o perfil é público, então e-mail e telefone nunca aparecem."""
    prestador, _ = prestador_logado

    perfil = client.get(f"/prestadores/{prestador['id']}").json()

    assert "email" not in perfil
    assert "telefone" not in perfil


def test_perfil_traz_avaliacoes_e_servicos_concluidos(
    client, servico, pedido_concluido, cliente_logado, prestador_logado
):
    prestador, _ = prestador_logado
    avaliar(client, pedido_concluido["id"], cliente_logado[1], nota=4,
            comentario="Muito bom", pontos_fortes=["pontualidade", "capricho"])

    perfil = client.get(f"/prestadores/{prestador['id']}").json()

    assert perfil["media_avaliacoes"] == 4.0
    assert perfil["total_avaliacoes"] == 1
    assert perfil["servicos_concluidos"] == 1
    assert {p["ponto_forte"] for p in perfil["pontos_fortes"]} == {"pontualidade", "capricho"}
    assert perfil["ultimas_avaliacoes"][0]["comentario"] == "Muito bom"
    assert perfil["ultimas_avaliacoes"][0]["autor"] == {"nome": "Usuário Teste"}


def test_perfil_mostra_so_as_5_ultimas_avaliacoes(client, servico, cliente_logado, prestador_logado):
    prestador, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    for numero in range(6):
        pedido = concluir_novo_pedido(client, servico["id"], headers_cliente, headers_prestador)
        avaliar(client, pedido["id"], headers_cliente, comentario=f"Avaliação {numero}")

    perfil = client.get(f"/prestadores/{prestador['id']}").json()

    assert perfil["total_avaliacoes"] == 6  # o total conta todas...
    assert len(perfil["ultimas_avaliacoes"]) == 5  # ...mas a lista traz só as 5 mais recentes
    assert perfil["ultimas_avaliacoes"][0]["comentario"] == "Avaliação 5"


def test_perfil_de_prestador_novo_vem_zerado(client, prestador_logado, servico):
    prestador, _ = prestador_logado

    perfil = client.get(f"/prestadores/{prestador['id']}").json()

    assert perfil["media_avaliacoes"] is None
    assert perfil["total_avaliacoes"] == 0
    assert perfil["servicos_concluidos"] == 0
    assert len(perfil["servicos"]) == 1
    assert perfil["foto_perfil"] is None


def test_vitrine_aparece_com_o_primeiro_servico(client, prestador_logado, servico, login):
    prestador, headers = prestador_logado
    assert client.get("/auth/me", headers=headers).json()["oferece_servicos"] is True
    assert client.get(f"/prestadores/{prestador['id']}").status_code == 200


def test_sem_servico_nao_tem_vitrine(client, prestador_logado):
    prestador, headers = prestador_logado
    assert client.get("/auth/me", headers=headers).json()["oferece_servicos"] is False
    assert client.get(f"/prestadores/{prestador['id']}").status_code == 404


# ---------- Foto de perfil ----------
def test_prestador_envia_foto_de_perfil(client, prestador_logado, servico, tmp_path):
    prestador, headers = prestador_logado

    resposta = enviar_foto_perfil(client, headers)

    assert resposta.status_code == 200
    caminho = resposta.json()["foto_perfil"]
    assert caminho.startswith("/uploads/")
    assert arquivo_no_disco(tmp_path, caminho).exists()
    assert client.get(f"/prestadores/{prestador['id']}").json()["foto_perfil"] == caminho


def test_trocar_foto_de_perfil_apaga_a_antiga(client, prestador_logado, tmp_path):
    _, headers = prestador_logado
    antiga = enviar_foto_perfil(client, headers).json()["foto_perfil"]

    nova = enviar_foto_perfil(client, headers).json()["foto_perfil"]

    assert nova != antiga
    assert arquivo_no_disco(tmp_path, nova).exists()
    assert not arquivo_no_disco(tmp_path, antiga).exists()  # não fica lixo no servidor


def test_remover_foto_de_perfil(client, prestador_logado, servico, tmp_path):
    prestador, headers = prestador_logado
    caminho = enviar_foto_perfil(client, headers).json()["foto_perfil"]

    resposta = client.delete("/me/foto-perfil", headers=headers)

    assert resposta.status_code == 204
    assert not arquivo_no_disco(tmp_path, caminho).exists()
    assert client.get(f"/prestadores/{prestador['id']}").json()["foto_perfil"] is None


def test_foto_de_perfil_aparece_no_cartao_da_busca(client, prestador_logado, servico):
    _, headers = prestador_logado
    caminho = enviar_foto_perfil(client, headers).json()["foto_perfil"]

    resultado = client.get("/servicos").json()

    assert resultado[0]["prestador"]["foto_perfil"] == caminho


def test_cliente_tambem_tem_foto_de_perfil(client, cliente_logado, tmp_path):
    # O cliente também tem perfil próprio no app, com foto
    _, headers = cliente_logado

    resposta = enviar_foto_perfil(client, headers)

    assert resposta.status_code == 200
    caminho = resposta.json()["foto_perfil"]
    assert arquivo_no_disco(tmp_path, caminho).exists()
    assert client.get("/auth/me", headers=headers).json()["foto_perfil"] == caminho
    assert client.delete("/me/foto-perfil", headers=headers).status_code == 204


def test_foto_de_perfil_precisa_ser_imagem(client, prestador_logado):
    _, headers = prestador_logado

    resposta = client.put(
        "/me/foto-perfil",
        files={"arquivo": ("virus.exe", b"conteudo qualquer", "application/octet-stream")},
        headers=headers,
    )

    assert resposta.status_code == 415


def test_excluir_conta_apaga_a_foto_de_perfil(client, prestador_logado, tmp_path):
    """LGPD: foto de rosto é dado pessoal e precisa sumir junto com a conta."""
    _, headers = prestador_logado
    caminho = enviar_foto_perfil(client, headers).json()["foto_perfil"]

    resposta = client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers)

    assert resposta.status_code == 204
    assert not arquivo_no_disco(tmp_path, caminho).exists()


# ---------- Editar serviço ----------
def test_dono_muda_o_preco_do_servico(client, prestador_logado, servico):
    _, headers = prestador_logado

    resposta = client.patch(f"/servicos/{servico['id']}", json={"preco": "150.00"}, headers=headers)

    assert resposta.status_code == 200
    assert resposta.json()["preco"] == "150.00"
    assert resposta.json()["titulo"] == "Instalação de chuveiro"  # o que não foi enviado não muda


def test_mudar_preco_nao_altera_pedido_ja_feito(client, prestador_logado, pedido, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado

    client.patch(f"/servicos/{pedido['servico']['id']}", json={"preco": "999.00"}, headers=headers_prestador)

    pedido_depois = client.get(f"/pedidos/{pedido['id']}", headers=headers_cliente).json()
    assert pedido_depois["preco_no_pedido"] == "120.00"  # o combinado continua valendo


def test_outro_prestador_nao_edita_servico(client, criar_usuario, login, servico):
    criar_usuario("prestador", email="maria@teste.com")

    resposta = client.patch(f"/servicos/{servico['id']}", json={"preco": "1.00"},
                            headers=login("maria@teste.com"))

    assert resposta.status_code == 403


def test_editar_servico_sem_login_retorna_401(client, servico):
    assert client.patch(f"/servicos/{servico['id']}", json={"preco": "1.00"}).status_code == 401


@pytest.mark.parametrize("alteracao", [{"preco": None}, {"preco": "0"}, {"titulo": None}, {"titulo": "ab"}])
def test_edicao_invalida_e_recusada(client, prestador_logado, servico, alteracao):
    _, headers = prestador_logado

    resposta = client.patch(f"/servicos/{servico['id']}", json=alteracao, headers=headers)

    assert resposta.status_code == 422


def test_descricao_pode_ser_apagada(client, prestador_logado, servico):
    _, headers = prestador_logado
    client.patch(f"/servicos/{servico['id']}", json={"descricao": "Com material"}, headers=headers)

    resposta = client.patch(f"/servicos/{servico['id']}", json={"descricao": None}, headers=headers)

    assert resposta.json()["descricao"] is None


def test_editar_para_categoria_inexistente_retorna_404(client, prestador_logado, servico):
    _, headers = prestador_logado

    resposta = client.patch(f"/servicos/{servico['id']}", json={"categoria_id": 999}, headers=headers)

    assert resposta.status_code == 404


# ---------- Desativar serviço ----------
def test_servico_desativado_some_da_busca_e_do_perfil(client, prestador_logado, servico):
    prestador, headers = prestador_logado

    resposta = client.patch(f"/servicos/{servico['id']}", json={"ativo": False}, headers=headers)

    assert resposta.status_code == 200
    assert client.get("/servicos").json() == []
    assert client.get(f"/servicos/{servico['id']}").status_code == 404
    assert client.get(f"/prestadores/{prestador['id']}").json()["servicos"] == []


def test_servico_desativado_nao_recebe_pedido(client, prestador_logado, servico, cliente_logado):
    _, headers_prestador = prestador_logado
    client.patch(f"/servicos/{servico['id']}", json={"ativo": False}, headers=headers_prestador)

    resposta = client.post("/pedidos", headers=cliente_logado[1], json={
        "servico_id": servico["id"], "data_desejada": AMANHA, "endereco": "Rua das Flores, 123",
    })

    assert resposta.status_code == 404


def test_dono_ve_servico_desativado_e_reativa(client, prestador_logado, servico):
    _, headers = prestador_logado
    client.patch(f"/servicos/{servico['id']}", json={"ativo": False}, headers=headers)

    meus = client.get("/me/servicos", headers=headers).json()
    assert [(s["id"], s["ativo"]) for s in meus] == [(servico["id"], False)]

    client.patch(f"/servicos/{servico['id']}", json={"ativo": True}, headers=headers)
    assert len(client.get("/servicos").json()) == 1


def test_meus_servicos_vazio_para_quem_so_contrata(client, cliente_logado):
    resposta = client.get("/me/servicos", headers=cliente_logado[1])
    assert resposta.status_code == 200
    assert resposta.json() == []


# ---------- Apagar foto de trabalho ----------
def test_dono_apaga_foto_do_servico(client, prestador_logado, servico, tmp_path):
    _, headers = prestador_logado
    foto = enviar_foto_servico(client, servico["id"], headers).json()

    resposta = client.delete(f"/servicos/{servico['id']}/fotos/{foto['id']}", headers=headers)

    assert resposta.status_code == 204
    assert client.get(f"/servicos/{servico['id']}").json()["fotos"] == []
    assert not arquivo_no_disco(tmp_path, foto["caminho"]).exists()


def test_outro_prestador_nao_apaga_foto(client, criar_usuario, login, prestador_logado, servico):
    _, headers = prestador_logado
    foto = enviar_foto_servico(client, servico["id"], headers).json()
    criar_usuario("prestador", email="maria@teste.com")

    resposta = client.delete(f"/servicos/{servico['id']}/fotos/{foto['id']}",
                             headers=login("maria@teste.com"))

    assert resposta.status_code == 403


def test_nao_apaga_foto_de_outro_servico_trocando_a_url(
    client, criar_usuario, login, categoria, prestador_logado, servico
):
    """
    Maria tenta apagar a foto do João usando o número do serviço DELA na URL.
    O serviço é dela (passa na regra de dono), mas a foto não é daquele serviço.
    """
    _, headers_joao = prestador_logado
    foto_do_joao = enviar_foto_servico(client, servico["id"], headers_joao).json()
    criar_usuario("prestador", email="maria@teste.com")
    headers_maria = login("maria@teste.com")
    servico_da_maria = client.post("/servicos", headers=headers_maria, json={
        "titulo": "Pintura", "preco": "300.00", "unidade_preco": "por_servico",
        "categoria_id": categoria["id"],
    }).json()

    resposta = client.delete(f"/servicos/{servico_da_maria['id']}/fotos/{foto_do_joao['id']}",
                             headers=headers_maria)

    assert resposta.status_code == 404
    assert len(client.get(f"/servicos/{servico['id']}").json()["fotos"]) == 1  # continua lá
