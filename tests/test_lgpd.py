"""Testes de LGPD: consentimento, direitos do titular e exclusão de conta."""
import pytest

from app import config
from tests.conftest import AMANHA, LOCAL_E_CONTATO, mudar_status
from tests.test_servicos import PNG_1PX


def excluir_conta(client, headers, senha="Chave-Teste-2026"):
    return client.post("/me/excluir-conta", json={"senha": senha}, headers=headers)


# ---------- Consentimento no cadastro ----------
@pytest.mark.parametrize("campo", ["aceite_termos_e_privacidade", "declara_maior_de_18"])
def test_cadastro_sem_aceite_e_recusado(client, campo):
    dados = {
        "nome": "Ana", "email": "ana@teste.com", "senha": "Chave-Teste-2026", **LOCAL_E_CONTATO,
        "aceite_termos_e_privacidade": True, "declara_maior_de_18": True,
    }
    dados[campo] = False

    assert client.post("/usuarios", json=dados).status_code == 422


def test_cadastro_sem_os_campos_de_aceite_e_recusado(client):
    resposta = client.post("/usuarios", json={
        "nome": "Ana", "email": "ana@teste.com", "senha": "Chave-Teste-2026", **LOCAL_E_CONTATO,
    })

    assert resposta.status_code == 422


def test_aceite_fica_registrado_com_versao(client, cliente_logado):
    _, headers = cliente_logado

    consentimentos = client.get("/me/exportar", headers=headers).json()["consentimentos"]

    tipos = {c["tipo"] for c in consentimentos}
    assert tipos == {"termos_e_privacidade", "declaracao_maioridade"}
    assert all(c["versao"] == config.VERSAO_TERMOS for c in consentimentos)


# ---------- Transparência ----------
def test_pagina_de_privacidade_e_publica(client):
    resposta = client.get("/privacidade")

    assert resposta.status_code == 200
    assert resposta.json()["versao_termos"] == config.VERSAO_TERMOS
    assert "telefone" in resposta.json()["dados_coletados"]


# ---------- Corrigir ----------
def test_corrigir_meus_dados(client, cliente_logado):
    _, headers = cliente_logado

    resposta = client.patch("/me", json={"telefone": "81911112222", "cidade": "Olinda"}, headers=headers)

    assert resposta.status_code == 200
    assert resposta.json()["telefone"] == "81911112222"
    assert resposta.json()["cidade"] == "Olinda"
    assert resposta.json()["nome"] == "Usuário Teste"  # o que não foi enviado não muda


def test_patch_nao_troca_o_email(client, cliente_logado):
    # Trocar o e-mail exige senha e código (tests/test_email_conta.py)
    _, headers = cliente_logado

    resposta = client.patch("/me", json={"email": "outro@teste.com"}, headers=headers)

    assert resposta.status_code == 422
    assert client.get("/auth/me", headers=headers).json()["email"] == "ana@teste.com"


def test_patch_com_o_mesmo_email_funciona(client, cliente_logado):
    _, headers = cliente_logado
    resposta = client.patch("/me", json={"email": "ana@teste.com", "nome": "Ana Maria"}, headers=headers)
    assert resposta.status_code == 200


def test_nao_da_para_se_dizer_prestador_sem_servico(client, cliente_logado):
    # "oferece_servicos" é calculado pelo banco: mandar no PATCH não muda nada
    _, headers = cliente_logado

    resposta = client.patch("/me", json={"oferece_servicos": True, "tipo": "prestador"}, headers=headers)

    assert resposta.json()["oferece_servicos"] is False


# ---------- Exportar (portabilidade) ----------
def test_exportar_traz_tudo_sobre_a_pessoa(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado
    client.post(f"/pedidos/{pedido_concluido['id']}/avaliacao", json={"nota": 5}, headers=headers)

    resposta = client.get("/me/exportar", headers=headers)

    assert resposta.status_code == 200
    dados = resposta.json()
    assert dados["perfil"]["email"] == "ana@teste.com"
    assert len(dados["pedidos"]) == 1
    assert len(dados["avaliacoes_feitas"]) == 1
    assert dados["sessoes_ativas"] == 1
    assert "senha_hash" not in str(dados)


def test_exportar_exige_login(client):
    assert client.get("/me/exportar").status_code == 401


# ---------- Excluir conta ----------
def test_excluir_conta_exige_a_senha_correta(client, cliente_logado):
    _, headers = cliente_logado

    assert excluir_conta(client, headers, senha="errada123").status_code == 403


def test_nao_exclui_com_pedido_em_aberto(client, pedido, cliente_logado):
    _, headers = cliente_logado

    assert excluir_conta(client, headers).status_code == 409


def test_conta_excluida_nao_consegue_mais_entrar(client, cliente_logado):
    _, headers = cliente_logado

    assert excluir_conta(client, headers).status_code == 204

    # o token que ela já tinha para de valer na hora
    assert client.get("/auth/me", headers=headers).status_code == 401
    # e não dá para logar de novo
    login = client.post("/auth/login", data={"username": "ana@teste.com", "password": "Chave-Teste-2026"})
    assert login.status_code == 401


def test_exclusao_derruba_todas_as_sessoes(client, criar_usuario):
    criar_usuario("cliente", email="ana@teste.com")
    form = {"username": "ana@teste.com", "password": "Chave-Teste-2026"}
    celular = client.post("/auth/login", data=form).json()
    tablet = client.post("/auth/login", data=form).json()

    excluir_conta(client, {"Authorization": f"Bearer {celular['access_token']}"})

    assert client.post("/auth/refresh", json={"refresh_token": tablet["refresh_token"]}).status_code == 401


def test_email_fica_livre_para_novo_cadastro(client, cliente_logado, criar_usuario):
    _, headers = cliente_logado
    excluir_conta(client, headers)

    criar_usuario("cliente", email="ana@teste.com")  # não pode dar 409


def test_historico_do_prestador_fica_anonimizado(client, pedido_concluido, cliente_logado, prestador_logado):
    """O prestador continua vendo o pedido, mas sem os dados pessoais da cliente."""
    _, headers_cliente = cliente_logado
    _, headers_prestador = prestador_logado
    client.post(f"/pedidos/{pedido_concluido['id']}/avaliacao",
                json={"nota": 5, "comentario": "Ótimo"}, headers=headers_cliente)

    excluir_conta(client, headers_cliente)

    pedido = client.get(f"/pedidos/{pedido_concluido['id']}", headers=headers_prestador).json()
    assert pedido["cliente"]["nome"] == "Usuário removido"
    assert pedido["cliente"]["telefone"] is None
    assert pedido["endereco"] == "[removido]"
    # a avaliação continua valendo para o prestador, mas sem identificar a autora
    avaliacoes = client.get(f"/prestadores/{pedido['prestador']['id']}/avaliacoes").json()
    assert avaliacoes["total"] == 1
    assert avaliacoes["avaliacoes"][0]["autor"]["nome"] == "Usuário removido"


def test_prestador_excluido_some_das_buscas(client, servico, prestador_logado, tmp_path):
    prestador, headers = prestador_logado
    client.post(f"/servicos/{servico['id']}/fotos",
                files={"arquivo": ("foto.png", PNG_1PX, "image/png")}, headers=headers)
    assert len(list(tmp_path.iterdir())) == 1

    excluir_conta(client, headers)

    assert client.get("/servicos").json() == []
    assert client.get(f"/servicos/{servico['id']}").status_code == 404
    assert client.get(f"/prestadores/{prestador['id']}").status_code == 404
    assert list(tmp_path.iterdir()) == []  # a foto foi apagada do disco


def test_nao_da_para_pedir_servico_de_prestador_excluido(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    excluir_conta(client, headers_prestador)

    resposta = client.post("/pedidos", headers=headers_cliente, json={
        "servico_id": servico["id"], "data_desejada": AMANHA, "endereco": "Rua das Flores, 123",
    })

    assert resposta.status_code == 404


def test_pode_excluir_depois_de_cancelar_o_pedido(client, pedido, cliente_logado):
    _, headers = cliente_logado
    mudar_status(client, pedido["id"], "cancelado", headers)

    assert excluir_conta(client, headers).status_code == 204


def test_politica_informa_a_transferencia_internacional(client):
    """LGPD, art. 33: os servidores (nuvem, push da Expo) podem ficar fora do Brasil."""
    pagina = client.get("/politica-de-privacidade").text
    assert "Onde seus dados ficam" in pagina and "art. 33" in pagina
    assert "onde_seus_dados_ficam" in client.get("/privacidade").json()["dados_coletados"]
