"""
Denunciar e bloquear:
- denúncia com motivo da lista e descrição; o denunciado não fica sabendo;
  uma denúncia em aberto por pessoa; pedido opcional (precisa ser entre os dois);
- bloqueio vale para os dois lados: sem pedido novo, sem aceitar pedido antigo,
  sem mensagem; cancelar/recusar continua funcionando;
- a equipe vê e analisa as denúncias;
- LGPD: exportação e exclusão de conta.
"""
import pytest

from app import equipe, models
from tests.conftest import AMANHA, mudar_status

DESCRICAO = "Pediu para pagar por fora do app e depois parou de responder"


@pytest.fixture
def admin(client, db, criar_usuario, login):
    criar_usuario("equipe", email="equipe@teste.com")
    equipe.definir_admin(db, "equipe@teste.com", True)
    return login("equipe@teste.com")


def denunciar(client, usuario_id, headers, motivo="golpe", descricao=DESCRICAO, **extras):
    return client.post(
        f"/usuarios/{usuario_id}/denunciar", json={"motivo": motivo, "descricao": descricao, **extras},
        headers=headers,
    )


def fazer_pedido(client, servico_id, headers):
    return client.post("/pedidos", headers=headers, json={
        "servico_id": servico_id, "data_desejada": AMANHA, "endereco": "Rua das Flores, 123",
    })


# ---------- Denunciar ----------
def test_denunciar(client, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    resposta = denunciar(client, joao["id"], cliente_logado[1])
    assert resposta.status_code == 201, resposta.text
    corpo = resposta.json()
    assert corpo["motivo"] == "golpe"
    assert corpo["analisada_em"] is None


def test_denunciado_nao_fica_sabendo(client, prestador_logado, cliente_logado, pushes_enviados):
    joao, h_joao = prestador_logado
    denunciar(client, joao["id"], cliente_logado[1])
    assert client.get("/me/notificacoes", headers=h_joao).json() == []
    assert pushes_enviados == []


def test_descricao_curta_e_motivo_invalido(client, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    assert denunciar(client, joao["id"], cliente_logado[1], descricao="golpista").status_code == 422
    assert denunciar(client, joao["id"], cliente_logado[1], motivo="nao_gostei").status_code == 422


def test_nao_denuncia_a_si_mesmo_nem_quem_nao_existe(client, cliente_logado):
    ana, headers = cliente_logado
    assert denunciar(client, ana["id"], headers).status_code == 400
    assert denunciar(client, 9999, headers).status_code == 404


def test_uma_denuncia_em_aberto_por_pessoa(client, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    assert denunciar(client, joao["id"], cliente_logado[1]).status_code == 201
    assert denunciar(client, joao["id"], cliente_logado[1], motivo="assedio").status_code == 409


def test_pedido_da_denuncia_precisa_ser_entre_os_dois(client, pedido, prestador_logado, cliente_logado, criar_usuario, login):
    joao, _ = prestador_logado
    assert denunciar(client, joao["id"], cliente_logado[1], pedido_id=pedido["id"]).status_code == 201
    criar_usuario("outro", email="outro@teste.com")
    assert denunciar(client, joao["id"], login("outro@teste.com"), pedido_id=pedido["id"]).status_code == 404


def test_denunciar_exige_login(client, prestador_logado):
    joao, _ = prestador_logado
    assert client.post(f"/usuarios/{joao['id']}/denunciar", json={"motivo": "golpe", "descricao": DESCRICAO}).status_code == 401


# ---------- Bloquear ----------
def test_bloquear_listar_e_desbloquear(client, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    _, h_ana = cliente_logado
    assert client.put(f"/me/bloqueios/{joao['id']}", headers=h_ana).status_code == 204
    assert client.put(f"/me/bloqueios/{joao['id']}", headers=h_ana).status_code == 204  # repetir não faz mal
    lista = client.get("/me/bloqueios", headers=h_ana).json()
    assert [b["usuario_id"] for b in lista] == [joao["id"]]
    assert client.delete(f"/me/bloqueios/{joao['id']}", headers=h_ana).status_code == 204
    assert client.get("/me/bloqueios", headers=h_ana).json() == []


def test_nao_bloqueia_a_si_mesmo(client, cliente_logado):
    ana, headers = cliente_logado
    assert client.put(f"/me/bloqueios/{ana['id']}", headers=headers).status_code == 400


def test_bloqueado_nao_recebe_pedido(client, servico, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    _, h_ana = cliente_logado
    client.put(f"/me/bloqueios/{joao['id']}", headers=h_ana)
    resposta = fazer_pedido(client, servico["id"], h_ana)
    assert resposta.status_code == 403


def test_bloqueio_vale_para_os_dois_lados(client, servico, prestador_logado, cliente_logado):
    _, h_joao = prestador_logado
    ana, h_ana = cliente_logado
    client.put(f"/me/bloqueios/{ana['id']}", headers=h_joao)  # quem bloqueou foi o PRESTADOR
    resposta = fazer_pedido(client, servico["id"], h_ana)
    assert resposta.status_code == 403
    assert "bloque" not in resposta.json()["detail"].lower()  # não expõe quem bloqueou


def test_pedido_antigo_nao_pode_ser_aceito_mas_pode_ser_recusado(client, pedido, prestador_logado, cliente_logado):
    _, h_joao = prestador_logado
    ana, _ = cliente_logado
    client.put(f"/me/bloqueios/{ana['id']}", headers=h_joao)
    assert mudar_status(client, pedido["id"], "aceito", h_joao).status_code == 403
    assert mudar_status(client, pedido["id"], "recusado", h_joao).status_code == 200


def test_bloqueio_fecha_o_chat_mas_o_historico_continua(client, pedido, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    _, h_ana = cliente_logado
    url = f"/pedidos/{pedido['id']}/mensagens"
    assert client.post(url, json={"texto": "Oi, tudo bem?"}, headers=h_ana).status_code == 201
    client.put(f"/me/bloqueios/{joao['id']}", headers=h_ana)
    assert client.post(url, json={"texto": "Outra"}, headers=h_ana).status_code == 403
    assert client.post(url, json={"texto": "Oi?"}, headers=prestador_logado[1]).status_code == 403
    assert len(client.get(url, headers=h_ana).json()) == 1


def test_desbloquear_libera_de_novo(client, servico, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    _, h_ana = cliente_logado
    client.put(f"/me/bloqueios/{joao['id']}", headers=h_ana)
    client.delete(f"/me/bloqueios/{joao['id']}", headers=h_ana)
    assert fazer_pedido(client, servico["id"], h_ana).status_code == 201


# ---------- Equipe ----------
def test_equipe_ve_e_analisa(client, admin, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    denuncia = denunciar(client, joao["id"], cliente_logado[1]).json()
    fila = client.get("/admin/denuncias", headers=admin).json()
    assert len(fila) == 1
    assert fila[0]["denunciado"]["id"] == joao["id"]
    assert fila[0]["denuncias_contra_essa_pessoa"] == 1

    url = f"/admin/denuncias/{denuncia['id']}/analisar"
    resposta = client.post(url, json={"observacao": "Conversamos com o prestador e advertimos."}, headers=admin)
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["analisada_em"]
    assert client.get("/admin/denuncias", headers=admin).json() == []  # saiu da fila de abertas
    assert len(client.get("/admin/denuncias?abertas=false", headers=admin).json()) == 1
    assert client.post(url, json={"observacao": "De novo"}, headers=admin).status_code == 409
    # Analisada: a pessoa pode denunciar de novo se acontecer outra vez
    assert denunciar(client, joao["id"], cliente_logado[1]).status_code == 201


def test_so_a_equipe_ve_denuncias(client, cliente_logado):
    assert client.get("/admin/denuncias", headers=cliente_logado[1]).status_code == 403


def test_equipe_nao_analisa_denuncia_contra_si(client, db, prestador_logado, cliente_logado):
    joao, h_joao = prestador_logado
    denuncia = denunciar(client, joao["id"], cliente_logado[1]).json()
    equipe.definir_admin(db, "joao@teste.com", True)
    resposta = client.post(
        f"/admin/denuncias/{denuncia['id']}/analisar", json={"observacao": "Arquivada, não procede."}, headers=h_joao,
    )
    assert resposta.status_code == 403


# ---------- LGPD ----------
def test_exportacao_traz_o_que_a_pessoa_fez(client, prestador_logado, cliente_logado):
    joao, h_joao = prestador_logado
    ana, h_ana = cliente_logado
    denunciar(client, joao["id"], h_ana)
    client.put(f"/me/bloqueios/{joao['id']}", headers=h_ana)
    da_ana = client.get("/me/exportar", headers=h_ana).json()
    assert len(da_ana["denuncias_feitas"]) == 1
    assert [b["usuario_id"] for b in da_ana["bloqueios"]] == [joao["id"]]
    # O denunciado NÃO vê a denúncia contra ele (revelaria quem denunciou)
    do_joao = client.get("/me/exportar", headers=h_joao).json()
    assert do_joao["denuncias_feitas"] == []
    assert do_joao["bloqueios"] == []


def test_excluir_conta_apaga_bloqueios_e_mantem_denuncias(client, db, prestador_logado, cliente_logado):
    joao, _ = prestador_logado
    _, h_ana = cliente_logado
    denunciar(client, joao["id"], h_ana)
    client.put(f"/me/bloqueios/{joao['id']}", headers=h_ana)
    assert client.post("/me/excluir-conta", json={"senha": "Chave-Teste-2026"}, headers=h_ana).status_code == 204
    assert db.query(models.Bloqueio).count() == 0
    assert db.query(models.Denuncia).count() == 1


def test_privacidade_explica_denuncias(client):
    assert "denuncias_e_bloqueios" in client.get("/privacidade").json()["dados_coletados"]
