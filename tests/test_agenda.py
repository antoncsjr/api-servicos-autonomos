"""
Agenda: o profissional diz quando atende; o cliente só pede nos horários livres.
"""
from datetime import date, datetime, timedelta

from app import agenda, models
from tests.conftest import SENHA_PADRAO

# Todos os dias da semana, das 8h às 12h (fácil de prever nos testes)
TODOS_OS_DIAS = [{"dia_semana": d, "inicio": 8, "fim": 12} for d in range(7)]
AMANHA = (datetime.now() + timedelta(days=1)).date()


def salvar(client, headers, faixas=TODOS_OS_DIAS, folgas=()):
    return client.put("/me/agenda", headers=headers, json={"faixas": faixas, "folgas": [str(f) for f in folgas]})


def pedir(client, servico_id, headers, quando):
    return client.post("/pedidos", headers=headers, json={
        "servico_id": servico_id, "data_desejada": quando.isoformat(), "endereco": "Rua das Flores, 123",
    })


def as_(dia: date, hora: int) -> datetime:
    return datetime.combine(dia, datetime.min.time()).replace(hour=hora)


def test_salvar_e_ler(client, prestador_logado):
    _, headers = prestador_logado
    resposta = salvar(client, headers, [{"dia_semana": 0, "inicio": 14, "fim": 18}, {"dia_semana": 0, "inicio": 8, "fim": 12}],
                      [AMANHA, AMANHA])
    assert resposta.status_code == 200, resposta.text
    dados = resposta.json()
    assert [f["inicio"] for f in dados["faixas"]] == [8, 14]  # em ordem
    assert dados["folgas"] == [str(AMANHA)]  # repetida vira uma
    assert client.get("/me/agenda", headers=headers).json() == dados


def test_faixas_invalidas(client, prestador_logado):
    _, headers = prestador_logado
    assert salvar(client, headers, [{"dia_semana": 7, "inicio": 8, "fim": 12}]).status_code == 422
    assert salvar(client, headers, [{"dia_semana": 1, "inicio": 12, "fim": 8}]).status_code == 422
    cruzando = [{"dia_semana": 1, "inicio": 8, "fim": 12}, {"dia_semana": 1, "inicio": 10, "fim": 14}]
    assert salvar(client, headers, cruzando).status_code == 422


def test_sem_agenda_qualquer_horario(client, servico, cliente_logado):
    _, headers = cliente_logado
    livres = client.get(f"/prestadores/{servico['prestador']['id']}/horarios-livres").json()
    assert livres == {"tem_agenda": False, "dias": []}
    assert pedir(client, servico["id"], headers, as_(AMANHA, 21)).status_code == 201


def test_horarios_livres_de_14_dias(client, servico, prestador_logado):
    _, headers = prestador_logado
    salvar(client, headers)
    livres = client.get(f"/prestadores/{servico['prestador']['id']}/horarios-livres").json()
    assert livres["tem_agenda"] is True
    assert len(livres["dias"]) == 14
    assert livres["dias"][0] == {"data": str(AMANHA), "horas": [8, 9, 10, 11]}


def test_so_os_dias_da_agenda(client, servico, prestador_logado):
    _, headers = prestador_logado
    salvar(client, headers, [{"dia_semana": AMANHA.weekday(), "inicio": 9, "fim": 11}])
    dias = client.get(f"/prestadores/{servico['prestador']['id']}/horarios-livres").json()["dias"]
    assert [d["data"] for d in dias] == [str(AMANHA), str(AMANHA + timedelta(days=7))]
    assert dias[0]["horas"] == [9, 10]


def test_folga_some_da_lista_e_recusa_pedido(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador, folgas=[AMANHA])
    dias = client.get(f"/prestadores/{servico['prestador']['id']}/horarios-livres").json()["dias"]
    assert str(AMANHA) not in [d["data"] for d in dias]
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).status_code == 409


def test_pedido_ocupa_o_horario(client, servico, prestador_logado, cliente_logado, criar_usuario, login):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).status_code == 201

    dia = client.get(f"/prestadores/{servico['prestador']['id']}/horarios-livres").json()["dias"][0]
    assert dia["horas"] == [8, 10, 11]
    # Outra pessoa não consegue o mesmo horário
    criar_usuario("cliente", email="bia@teste.com")
    assert pedir(client, servico["id"], login("bia@teste.com"), as_(AMANHA, 9)).status_code == 409


def test_pedido_cancelado_libera_o_horario(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    pedido = pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).json()
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "cancelado"}, headers=headers_cliente)
    dia = client.get(f"/prestadores/{servico['prestador']['id']}/horarios-livres").json()["dias"][0]
    assert 9 in dia["horas"]


def test_fora_da_agenda_e_hora_quebrada(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 12)).status_code == 409  # termina às 12h
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9).replace(minute=30)).status_code == 409


def test_desligar_a_agenda(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    salvar(client, headers_prestador, faixas=[])
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 21)).status_code == 201


def test_regra_pura_horario_disponivel(db, prestador_logado):
    joao, _ = prestador_logado
    db.add(models.HorarioAtendimento(usuario_id=joao["id"], dia_semana=AMANHA.weekday(), hora_inicio=8, hora_fim=10))
    db.commit()
    assert agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 8))
    assert not agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 10))


def test_horarios_de_quem_nao_e_prestador(client, cliente_logado):
    ana, _ = cliente_logado
    assert client.get(f"/prestadores/{ana['id']}/horarios-livres").status_code == 404


def test_exportacao_e_exclusao(client, prestador_logado, db):
    _, headers = prestador_logado
    salvar(client, headers, folgas=[AMANHA])
    assert len(client.get("/me/exportar", headers=headers).json()["agenda"]["faixas"]) == 7
    client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers)
    assert db.query(models.HorarioAtendimento).count() == 0 and db.query(models.Folga).count() == 0
