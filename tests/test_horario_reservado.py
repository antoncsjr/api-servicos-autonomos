"""
O pedido RESERVA o horário do profissional assim que é feito:
- outro cliente não consegue pedir o mesmo horário (nem um que se sobreponha);
- se o profissional recusa (ou o cliente cancela), o horário fica livre de novo;
- se o profissional aceita, o horário continua ocupado.
(O serviço de teste leva 1 hora e o profissional atende das 8h às 18h.)
E sem dias marcados no calendário, o profissional não recebe pedidos.
"""
from datetime import timedelta

from app import agenda
from tests.test_agenda import AMANHA, as_, livres, pedir, salvar


def mudar_status(client, pedido_id, novo, headers):
    return client.patch(f"/pedidos/{pedido_id}/status", json={"status": novo}, headers=headers)


def outro_cliente(criar_usuario, login, email="bia@teste.com"):
    criar_usuario("cliente", email=email)
    return login(email)


# ---------- O horário fica reservado ----------
def test_mesmo_horario_fica_reservado(client, servico, cliente_logado, criar_usuario, login):
    _, headers_ana = cliente_logado
    headers_bia = outro_cliente(criar_usuario, login)
    assert pedir(client, servico["id"], headers_ana, as_(AMANHA, 14)).status_code == 201

    resposta = pedir(client, servico["id"], headers_bia, as_(AMANHA, 14))
    assert resposta.status_code == 409
    # A mensagem não conta quem pediu (é de outro cliente)
    assert "não está livre" in resposta.json()["detail"]
    assert "Ana" not in resposta.json()["detail"]


def test_horario_que_se_sobrepoe_tambem_nao(client, servico, cliente_logado, criar_usuario, login):
    _, headers_ana = cliente_logado
    headers_bia = outro_cliente(criar_usuario, login)
    pedir(client, servico["id"], headers_ana, as_(AMANHA, 14))  # ocupa das 14h às 15h

    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 14, 30)).status_code == 409
    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 13, 30)).status_code == 409
    # Encostado (termina quando o outro começa, ou começa quando o outro termina) pode
    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 15)).status_code == 201
    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 13)).status_code == 201


def test_recusado_libera_o_horario(
    client, servico, prestador_logado, cliente_logado, criar_usuario, login,
):
    _, headers_prestador = prestador_logado
    _, headers_ana = cliente_logado
    headers_bia = outro_cliente(criar_usuario, login)
    pedido = pedir(client, servico["id"], headers_ana, as_(AMANHA, 14)).json()
    assert mudar_status(client, pedido["id"], "recusado", headers_prestador).status_code == 200

    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 14)).status_code == 201


def test_cancelado_libera_o_horario(client, servico, cliente_logado, criar_usuario, login):
    _, headers_ana = cliente_logado
    headers_bia = outro_cliente(criar_usuario, login)
    pedido = pedir(client, servico["id"], headers_ana, as_(AMANHA, 14)).json()
    assert mudar_status(client, pedido["id"], "cancelado", headers_ana).status_code == 200

    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 14)).status_code == 201


def test_aceito_continua_ocupado(
    client, servico, prestador_logado, cliente_logado, criar_usuario, login,
):
    _, headers_prestador = prestador_logado
    _, headers_ana = cliente_logado
    headers_bia = outro_cliente(criar_usuario, login)
    pedido = pedir(client, servico["id"], headers_ana, as_(AMANHA, 14)).json()
    assert mudar_status(client, pedido["id"], "aceito", headers_prestador).status_code == 200

    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 14)).status_code == 409


def test_outro_dia_ou_outra_hora_pode(client, servico, cliente_logado, criar_usuario, login):
    _, headers_ana = cliente_logado
    headers_bia = outro_cliente(criar_usuario, login)
    pedir(client, servico["id"], headers_ana, as_(AMANHA, 14))
    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 9)).status_code == 201
    assert pedir(client, servico["id"], headers_bia, as_(AMANHA + timedelta(days=1), 14)).status_code == 201


def test_a_combinar_reserva_uma_hora(client, servico, prestador_logado, cliente_logado, criar_usuario, login):
    _, headers_prestador = prestador_logado
    _, headers_ana = cliente_logado
    headers_bia = outro_cliente(criar_usuario, login)
    resposta = client.patch(f"/servicos/{servico['id']}", headers=headers_prestador, json={"duracao_minutos": None})
    assert resposta.status_code == 200, resposta.text
    pedir(client, servico["id"], headers_ana, as_(AMANHA, 14))

    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 14, 30)).status_code == 409
    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 15)).status_code == 201


# ---------- A lista de horários livres ----------
def test_com_agenda_recusado_volta_para_a_lista(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    pedido = pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).json()
    # Enquanto espera a resposta, o horário some da lista
    assert "09:00" not in livres(client, servico)["dias"][0]["horarios"]

    mudar_status(client, pedido["id"], "recusado", headers_prestador)
    assert "09:00" in livres(client, servico)["dias"][0]["horarios"]


def test_com_agenda_aceito_continua_fora_da_lista(
    client, servico, prestador_logado, cliente_logado, criar_usuario, login,
):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    pedido = pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).json()
    mudar_status(client, pedido["id"], "aceito", headers_prestador)

    assert "09:00" not in livres(client, servico)["dias"][0]["horarios"]
    headers_bia = outro_cliente(criar_usuario, login)
    assert pedir(client, servico["id"], headers_bia, as_(AMANHA, 9)).status_code == 409


# ---------- Dois pedidos ao mesmo tempo ----------
def test_cada_profissional_tem_a_sua_trava():
    # O mesmo profissional usa sempre a MESMA trava (os pedidos dele entram
    # um de cada vez); profissionais diferentes não esperam um pelo outro
    assert agenda.trava_da_agenda(1) is agenda.trava_da_agenda(1)
    assert agenda.trava_da_agenda(1) is not agenda.trava_da_agenda(2)


def test_pedido_espera_a_trava_do_profissional(client, servico, cliente_logado):
    # Enquanto outro pedido está sendo conferido (trava ocupada), este espera;
    # quando a trava é liberada, ele passa e reserva normalmente
    import threading
    _, headers = cliente_logado
    trava = agenda.trava_da_agenda(servico["prestador"]["id"])
    resultado = {}
    trava.acquire()
    try:
        t = threading.Thread(target=lambda: resultado.update(
            r=pedir(client, servico["id"], headers, as_(AMANHA, 14)).status_code))
        t.start()
        t.join(timeout=0.5)
        assert t.is_alive()  # ainda esperando a trava
    finally:
        trava.release()
    t.join(timeout=10)
    assert resultado["r"] == 201


def test_regra_pura_choca_sem_ignorar_pedido(db, prestador_logado):
    # Sem pedido nenhum, nada choca
    prestador, _ = prestador_logado
    assert not agenda.choca_com_outro_pedido(db, prestador["id"], as_(AMANHA, 14), 60)


# ---------- Sem dias marcados, sem pedidos ----------
def test_sem_agenda_montada_nao_recebe_pedido(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers = cliente_logado
    salvar(client, headers_prestador, padrao=None, dias=[])  # desliga a agenda

    resposta = pedir(client, servico["id"], headers, as_(AMANHA, 10))
    assert resposta.status_code == 409
    assert "ainda não abriu horários" in resposta.json()["detail"]
    assert livres(client, servico) == {"tem_agenda": False, "dias": []}


def test_agenda_sem_dias_marcados_nao_recebe_pedido(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers = cliente_logado
    salvar(client, headers_prestador, dias=[])

    resposta = pedir(client, servico["id"], headers, as_(AMANHA, 10))
    assert resposta.status_code == 409
    assert "ainda não abriu horários" in resposta.json()["detail"]


def test_dia_nao_marcado_e_dia_sem_atendimento(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers = cliente_logado
    salvar(client, headers_prestador, dias=[{"data": str(AMANHA), "inicio": 8 * 60, "fim": 10 * 60}])

    depois = AMANHA + timedelta(days=1)
    resposta = pedir(client, servico["id"], headers, as_(depois, 9))
    assert resposta.status_code == 409
    assert "não está livre" in resposta.json()["detail"]
    assert pedir(client, servico["id"], headers, as_(AMANHA, 9)).status_code == 201


def test_regra_pura_tem_dias_abertos(client, db, servico, prestador_logado):
    prestador, headers = prestador_logado
    assert agenda.tem_dias_abertos(db, prestador["id"])
    salvar(client, headers, dias=[])
    assert not agenda.tem_dias_abertos(db, prestador["id"])
