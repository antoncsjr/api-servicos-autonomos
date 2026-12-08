"""
Agenda em CALENDÁRIO: o profissional marca os dias em que atende e diz o
horário uma vez só; o cliente só pede nos horários livres desses dias.
"""
from datetime import date, datetime, timedelta

from app import agenda, models
from tests.conftest import SENHA_PADRAO

# Das 8h às 12h (fácil de prever nos testes)
MANHA = [{"inicio": 8, "fim": 12}]
HOJE = datetime.now().date()
AMANHA = HOJE + timedelta(days=1)
PROXIMOS_10 = [AMANHA + timedelta(days=i) for i in range(10)]


def salvar(client, headers, faixas=MANHA, dias=PROXIMOS_10):
    return client.put("/me/agenda", headers=headers, json={"faixas": faixas, "dias": [str(d) for d in dias]})


def pedir(client, servico_id, headers, quando):
    return client.post("/pedidos", headers=headers, json={
        "servico_id": servico_id, "data_desejada": quando.isoformat(), "endereco": "Rua das Flores, 123",
    })


def as_(dia: date, hora: int) -> datetime:
    return datetime.combine(dia, datetime.min.time()).replace(hour=hora)


def livres(client, servico):
    return client.get(f"/prestadores/{servico['prestador']['id']}/horarios-livres").json()


def test_salvar_e_ler(client, prestador_logado):
    _, headers = prestador_logado
    resposta = salvar(client, headers, [{"inicio": 13, "fim": 18}, {"inicio": 8, "fim": 12}], [AMANHA, AMANHA])
    assert resposta.status_code == 200, resposta.text
    dados = resposta.json()
    assert [f["inicio"] for f in dados["faixas"]] == [8, 13]  # em ordem
    assert dados["dias"] == [str(AMANHA)]  # repetido vira um só
    assert client.get("/me/agenda", headers=headers).json() == dados


def test_horario_invalido(client, prestador_logado):
    _, headers = prestador_logado
    assert salvar(client, headers, [{"inicio": 12, "fim": 8}]).status_code == 422
    assert salvar(client, headers, [{"inicio": 8, "fim": 12}, {"inicio": 10, "fim": 14}]).status_code == 422
    # Dias marcados sem dizer o horário
    assert salvar(client, headers, []).status_code == 422


def test_nao_marca_dias_muito_longe(client, prestador_logado):
    _, headers = prestador_logado
    longe = HOJE + timedelta(days=agenda.DIAS_MAXIMOS_NA_AGENDA + 1)
    assert salvar(client, headers, dias=[longe]).status_code == 422


def test_dias_que_ja_passaram_nao_sao_guardados(client, prestador_logado):
    _, headers = prestador_logado
    ontem = HOJE - timedelta(days=1)
    assert salvar(client, headers, dias=[ontem, AMANHA]).json()["dias"] == [str(AMANHA)]


def test_sem_agenda_qualquer_horario(client, servico, cliente_logado):
    _, headers = cliente_logado
    assert livres(client, servico) == {"tem_agenda": False, "dias": []}
    assert pedir(client, servico["id"], headers, as_(AMANHA, 21)).status_code == 201


def test_so_os_dias_marcados(client, servico, prestador_logado):
    _, headers = prestador_logado
    depois = AMANHA + timedelta(days=5)
    salvar(client, headers, [{"inicio": 9, "fim": 11}], [AMANHA, depois])
    dados = livres(client, servico)
    assert dados["tem_agenda"] is True
    assert dados["dias"] == [{"data": str(AMANHA), "horas": [9, 10]}, {"data": str(depois), "horas": [9, 10]}]


def test_hoje_nao_aparece_para_o_cliente(client, servico, prestador_logado):
    # O profissional precisa de tempo para responder: a lista começa amanhã
    _, headers = prestador_logado
    salvar(client, headers, dias=[HOJE, AMANHA])
    assert [d["data"] for d in livres(client, servico)["dias"]] == [str(AMANHA)]


def test_dia_nao_marcado_recusa_pedido(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador, dias=[AMANHA + timedelta(days=1)])
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).status_code == 409


def test_pedido_ocupa_o_horario(client, servico, prestador_logado, cliente_logado, criar_usuario, login):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).status_code == 201

    assert livres(client, servico)["dias"][0]["horas"] == [8, 10, 11]
    # Outra pessoa não consegue o mesmo horário
    criar_usuario("cliente", email="bia@teste.com")
    assert pedir(client, servico["id"], login("bia@teste.com"), as_(AMANHA, 9)).status_code == 409


def test_dia_lotado_some_da_lista(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador, [{"inicio": 9, "fim": 10}], [AMANHA])
    pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9))
    assert livres(client, servico)["dias"] == []


def test_pedido_cancelado_libera_o_horario(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    pedido = pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).json()
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "cancelado"}, headers=headers_cliente)
    assert 9 in livres(client, servico)["dias"][0]["horas"]


def test_fora_do_horario_e_hora_quebrada(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 12)).status_code == 409  # termina às 12h
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9).replace(minute=30)).status_code == 409


def test_desligar_a_agenda(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    salvar(client, headers_prestador, faixas=[], dias=[])
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 21)).status_code == 201


def test_agenda_ligada_sem_dias_nao_aceita_pedido(client, servico, prestador_logado, cliente_logado):
    # Horário salvo, mas nenhum dia marcado: o profissional não está atendendo
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador, dias=[])
    assert livres(client, servico) == {"tem_agenda": True, "dias": []}
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).status_code == 409


def test_regra_pura_horario_disponivel(db, prestador_logado):
    joao, _ = prestador_logado
    db.add(models.HorarioAtendimento(usuario_id=joao["id"], hora_inicio=8, hora_fim=10))
    db.add(models.DiaAtendimento(usuario_id=joao["id"], data=AMANHA))
    db.commit()
    assert agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 8))
    assert not agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 10))
    assert not agenda.horario_disponivel(db, joao["id"], as_(AMANHA + timedelta(days=1), 8))


def test_horarios_de_quem_nao_e_prestador(client, cliente_logado):
    ana, _ = cliente_logado
    assert client.get(f"/prestadores/{ana['id']}/horarios-livres").status_code == 404


def test_exportacao_e_exclusao(client, prestador_logado, db):
    _, headers = prestador_logado
    salvar(client, headers)
    exportado = client.get("/me/exportar", headers=headers).json()["agenda"]
    assert len(exportado["faixas"]) == 1 and len(exportado["dias"]) == 10
    client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers)
    assert db.query(models.HorarioAtendimento).count() == 0 and db.query(models.DiaAtendimento).count() == 0
