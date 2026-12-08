"""
A equipe resolve disputas sem acordo:
- só administradores entram (401 sem login, 403 para os outros);
- vê tudo para julgar: linha do tempo, motivo, resposta, fotos dos dois lados e o chat;
- decide "liberar" (concluído, dinheiro ao prestador) ou "devolver" (cancelado,
  dinheiro ao cliente), sempre com justificativa;
- ninguém julga a própria causa; os dois lados são avisados;
- virar administrador só pelo comando no servidor (nunca pela API).
"""
import pytest

from app import equipe, models
from tests.conftest import contestar, levar_ate_em_andamento, mudar_status

JUSTIFICATIVA = "As fotos mostram a fiação exposta e o chuveiro sem funcionar depois do serviço"


@pytest.fixture
def admin(client, db, criar_usuario, login):
    criar_usuario("equipe", email="equipe@teste.com")
    equipe.definir_admin(db, "equipe@teste.com", True)
    return login("equipe@teste.com")


@pytest.fixture
def em_disputa(client, pedido, prestador_logado, cliente_logado):
    _, h_prestador = prestador_logado
    _, h_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], h_prestador, h_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", h_prestador)
    contestar(client, pedido["id"], h_cliente, fotos=1)
    client.post(f"/pedidos/{pedido['id']}/mensagens", json={"texto": "Volta aqui para arrumar?"}, headers=h_cliente)
    return pedido


def decidir(client, pedido_id, headers, decisao="devolver", justificativa=JUSTIFICATIVA):
    return client.post(
        f"/admin/disputas/{pedido_id}/decidir", json={"decisao": decisao, "justificativa": justificativa},
        headers=headers,
    )


# ---------- Quem entra ----------
def test_sem_login_nao_entra(client):
    assert client.get("/admin/disputas").status_code == 401


def test_usuario_comum_nao_entra(client, em_disputa, cliente_logado, prestador_logado):
    for headers in (cliente_logado[1], prestador_logado[1]):
        assert client.get("/admin/disputas", headers=headers).status_code == 403
        assert client.get(f"/admin/disputas/{em_disputa['id']}", headers=headers).status_code == 403
        assert decidir(client, em_disputa["id"], headers).status_code == 403


def test_ninguem_vira_admin_pela_api(client, cliente_logado):
    _, headers = cliente_logado
    resposta = client.patch("/me", json={"eh_admin": True}, headers=headers)
    assert resposta.status_code == 200
    assert resposta.json()["eh_admin"] is False
    assert client.get("/admin/disputas", headers=headers).status_code == 403


def test_auth_me_mostra_quem_e_da_equipe(client, admin, cliente_logado):
    assert client.get("/auth/me", headers=admin).json()["eh_admin"] is True
    assert client.get("/auth/me", headers=cliente_logado[1]).json()["eh_admin"] is False


# ---------- Ver ----------
def test_fila_mostra_so_disputas(client, admin, em_disputa):
    fila = client.get("/admin/disputas", headers=admin).json()
    assert [d["pedido_id"] for d in fila] == [em_disputa["id"]]
    assert fila[0]["servico"] == "Instalação de chuveiro"
    assert fila[0]["prestador_respondeu"] is False


def test_detalhe_tem_tudo_para_julgar(client, admin, em_disputa):
    resposta = client.get(f"/admin/disputas/{em_disputa['id']}", headers=admin)
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["pedido"]["motivo_contestacao"]
    assert corpo["pedido"]["iniciado_em"] and corpo["pedido"]["finalizado_em"]
    assert corpo["pedido"]["codigo_inicio"] is None  # o código de início nunca sai para a equipe
    assert [m["texto"] for m in corpo["mensagens"]] == ["Volta aqui para arrumar?"]
    assert len(corpo["fotos"]) == 1
    # A foto abre pela rota da equipe...
    url = corpo["fotos"][0]["url"]
    assert url.startswith("/admin/disputas/")
    assert client.get(url, headers=admin).status_code == 200


def test_foto_da_equipe_exige_admin(client, admin, em_disputa, cliente_logado):
    url = client.get(f"/admin/disputas/{em_disputa['id']}", headers=admin).json()["fotos"][0]["url"]
    assert client.get(url).status_code == 401
    assert client.get(url, headers=cliente_logado[1]).status_code == 403


def test_pedido_que_nao_esta_em_disputa_nao_aparece(client, admin, pedido):
    assert client.get(f"/admin/disputas/{pedido['id']}", headers=admin).status_code == 404
    assert decidir(client, pedido["id"], admin).status_code == 404


# ---------- Decidir ----------
def test_devolver_cancela_e_devolve_o_dinheiro(client, admin, em_disputa, cliente_logado):
    resposta = decidir(client, em_disputa["id"], admin, "devolver")
    assert resposta.status_code == 200, resposta.text
    corpo = resposta.json()
    assert corpo["status"] == "cancelado"
    assert corpo["pagamento"]["status"] == "devolvido"
    assert corpo["decisao_disputa"] == "devolver"
    assert corpo["justificativa_decisao"] == JUSTIFICATIVA
    # O cliente vê a decisão e o porquê no pedido
    do_cliente = client.get(f"/pedidos/{em_disputa['id']}", headers=cliente_logado[1]).json()
    assert do_cliente["justificativa_decisao"] == JUSTIFICATIVA


def test_liberar_conclui_e_paga_o_prestador(client, admin, em_disputa, cliente_logado):
    corpo = decidir(client, em_disputa["id"], admin, "liberar").json()
    assert corpo["status"] == "concluido"
    assert corpo["pagamento"]["status"] == "liberado"
    assert corpo["concluido_em"]
    # Concluído pela equipe: o cliente ainda pode avaliar o serviço
    avaliar = client.post(f"/pedidos/{em_disputa['id']}/avaliacao", json={"nota": 2}, headers=cliente_logado[1])
    assert avaliar.status_code == 201, avaliar.text


def test_fica_registrado_quem_decidiu(client, db, admin, em_disputa, cliente_logado):
    decidir(client, em_disputa["id"], admin)
    registro = db.get(models.Pedido, em_disputa["id"])
    equipe_id = client.get("/auth/me", headers=admin).json()["id"]
    assert registro.decidido_por_id == equipe_id
    assert registro.decidido_em is not None
    # ...mas QUEM decidiu não aparece para o cliente e o prestador
    do_cliente = client.get(f"/pedidos/{em_disputa['id']}", headers=cliente_logado[1]).json()
    assert "decidido_por_id" not in do_cliente


def test_justificativa_curta_e_recusada(client, admin, em_disputa):
    assert decidir(client, em_disputa["id"], admin, justificativa="procede").status_code == 422


def test_decisao_invalida_e_recusada(client, admin, em_disputa):
    assert decidir(client, em_disputa["id"], admin, decisao="metade").status_code == 422


def test_decide_uma_vez_so(client, admin, em_disputa):
    assert decidir(client, em_disputa["id"], admin, "devolver").status_code == 200
    assert decidir(client, em_disputa["id"], admin, "liberar").status_code == 404  # já não está em disputa


def test_ninguem_julga_a_propria_causa(client, db, em_disputa, prestador_logado):
    equipe.definir_admin(db, "joao@teste.com", True)  # o prestador do pedido também é da equipe
    resposta = decidir(client, em_disputa["id"], prestador_logado[1], "liberar")
    assert resposta.status_code == 403
    assert "outra pessoa da equipe" in resposta.json()["detail"]


def test_os_dois_lados_sao_avisados(client, admin, em_disputa, cliente_logado, prestador_logado):
    decidir(client, em_disputa["id"], admin, "devolver")
    for headers in (cliente_logado[1], prestador_logado[1]):
        avisos = client.get("/me/notificacoes", headers=headers).json()
        assert avisos[0]["tipo"] == "disputa_decidida"
        assert JUSTIFICATIVA not in avisos[0]["texto"]  # o porquê fica no app, não no push


# ---------- Comando da equipe ----------
def test_promover_e_remover(db, criar_usuario):
    criar_usuario("alguem", email="alguem@teste.com")
    assert equipe.definir_admin(db, " Alguem@Teste.com ", True).eh_admin is True
    assert [u.email for u in equipe.listar_admins(db)] == ["alguem@teste.com"]
    assert equipe.definir_admin(db, "alguem@teste.com", False).eh_admin is False
    assert equipe.listar_admins(db) == []


def test_promover_email_inexistente(db):
    with pytest.raises(equipe.ContaNaoEncontrada):
        equipe.definir_admin(db, "ninguem@teste.com", True)


def test_excluir_conta_tira_da_equipe(client, db, admin):
    assert client.post("/me/excluir-conta", json={"senha": "Chave-Teste-2026"}, headers=admin).status_code == 204
    assert equipe.listar_admins(db) == []
