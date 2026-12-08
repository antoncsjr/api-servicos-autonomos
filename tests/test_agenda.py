"""
Agenda em CALENDÁRIO: o profissional marca os dias em que atende e cada dia
tem o seu horário (em minutos desde a meia-noite). O cliente só pede nos
horários livres desses dias, de 30 em 30 minutos, e só onde o trabalho CABE
inteiro (o serviço de teste leva 1 hora, o padrão de um anúncio novo).
"""
from datetime import date, datetime, timedelta

from app import agenda, models
from tests.conftest import SENHA_PADRAO

# Das 8h às 10h (fácil de prever: um trabalho de 1h pode começar 8:00, 8:30 ou 9:00)
MANHA = {"inicio": 8 * 60, "fim": 10 * 60}
HOJE = datetime.now().date()
AMANHA = HOJE + timedelta(days=1)
PROXIMOS_10 = [AMANHA + timedelta(days=i) for i in range(10)]


def dia(data: date, horario: dict = MANHA) -> dict:
    return {"data": str(data), **horario}


def salvar(client, headers, padrao=MANHA, dias=None):
    dias = [dia(d) for d in PROXIMOS_10] if dias is None else dias
    return client.put("/me/agenda", headers=headers, json={"padrao": padrao, "dias": dias})


def pedir(client, servico_id, headers, quando):
    return client.post("/pedidos", headers=headers, json={
        "servico_id": servico_id, "data_desejada": quando.isoformat(), "endereco": "Rua das Flores, 123",
    })


def as_(data: date, hora: int, minuto: int = 0) -> datetime:
    return datetime.combine(data, datetime.min.time()).replace(hour=hora, minute=minuto)


def livres(client, servico, com_servico=False):
    url = f"/prestadores/{servico['prestador']['id']}/horarios-livres"
    if com_servico:
        url += f"?servico_id={servico['id']}"
    return client.get(url).json()


def mudar_duracao(client, servico, headers, minutos):
    resposta = client.patch(f"/servicos/{servico['id']}", headers=headers, json={"duracao_minutos": minutos})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def test_salvar_e_ler(client, prestador_logado):
    _, headers = prestador_logado
    depois = AMANHA + timedelta(days=1)
    sabado = {"inicio": 8 * 60 + 30, "fim": 12 * 60 + 15}  # minutos "quebrados" valem (de 5 em 5)
    resposta = salvar(client, headers, dias=[dia(depois, sabado), dia(AMANHA)])
    assert resposta.status_code == 200, resposta.text
    dados = resposta.json()
    assert [d["data"] for d in dados["dias"]] == [str(AMANHA), str(depois)]  # em ordem
    assert dados["dias"][1]["inicio"] == 510 and dados["dias"][1]["fim"] == 735
    assert dados["padrao"] == {"inicio": 480, "fim": 600, "pausa_inicio": None, "pausa_fim": None}
    assert client.get("/me/agenda", headers=headers).json() == dados


def test_horario_invalido(client, prestador_logado):
    _, headers = prestador_logado
    assert salvar(client, headers, padrao={"inicio": 600, "fim": 480}).status_code == 422  # fim antes do começo
    assert salvar(client, headers, padrao={"inicio": 482, "fim": 600}).status_code == 422  # não é de 5 em 5
    # Pausa fora do horário, ou só com o começo
    assert salvar(client, headers, padrao={**MANHA, "pausa_inicio": 420, "pausa_fim": 500}).status_code == 422
    assert salvar(client, headers, padrao={**MANHA, "pausa_inicio": 500}).status_code == 422
    # O mesmo dia duas vezes
    assert salvar(client, headers, dias=[dia(AMANHA), dia(AMANHA)]).status_code == 422
    # Dias marcados sem horário padrão
    assert salvar(client, headers, padrao=None).status_code == 422


def test_nao_marca_dias_muito_longe(client, prestador_logado):
    _, headers = prestador_logado
    longe = HOJE + timedelta(days=agenda.DIAS_MAXIMOS_NA_AGENDA + 1)
    assert salvar(client, headers, dias=[dia(longe)]).status_code == 422


def test_dias_que_ja_passaram_nao_sao_guardados(client, prestador_logado):
    _, headers = prestador_logado
    ontem = HOJE - timedelta(days=1)
    datas = [d["data"] for d in salvar(client, headers, dias=[dia(ontem), dia(AMANHA)]).json()["dias"]]
    assert datas == [str(AMANHA)]


def test_sem_agenda_nenhum_horario(client, servico, prestador_logado, cliente_logado):
    # Sem agenda montada o profissional não recebe pedidos (o app avisa ele)
    _, headers_prestador = prestador_logado
    _, headers = cliente_logado
    salvar(client, headers_prestador, padrao=None, dias=[])
    assert livres(client, servico) == {"tem_agenda": False, "dias": []}
    assert pedir(client, servico["id"], headers, as_(AMANHA, 9)).status_code == 409


def test_cada_dia_com_o_seu_horario(client, servico, prestador_logado):
    _, headers = prestador_logado
    depois = AMANHA + timedelta(days=5)
    tarde = {"inicio": 14 * 60 + 15, "fim": 15 * 60 + 30}
    salvar(client, headers, dias=[dia(AMANHA), dia(depois, tarde)])
    dados = livres(client, servico)
    assert dados["tem_agenda"] is True
    assert dados["dias"] == [
        {"data": str(AMANHA), "horarios": ["08:00", "08:30", "09:00"]},
        {"data": str(depois), "horarios": ["14:15"]},  # 1h cabe só começando 14:15 (até 15:30)
    ]


def test_pausa_fica_de_fora(client, servico, prestador_logado):
    _, headers = prestador_logado
    com_almoco = {"inicio": 11 * 60, "fim": 14 * 60, "pausa_inicio": 12 * 60, "pausa_fim": 13 * 60}
    salvar(client, headers, padrao=com_almoco, dias=[dia(AMANHA, com_almoco)])
    # 11:30 termina 13:30 (para 1h no almoço); 13:30 já não cabe (iria até 14:30)
    assert livres(client, servico)["dias"][0]["horarios"] == ["11:00", "11:30", "13:00"]


def test_hoje_nao_aparece_para_o_cliente(client, servico, prestador_logado):
    # O profissional precisa de tempo para responder: a lista começa amanhã
    _, headers = prestador_logado
    salvar(client, headers, dias=[dia(HOJE), dia(AMANHA)])
    assert [d["data"] for d in livres(client, servico)["dias"]] == [str(AMANHA)]


def test_dia_nao_marcado_recusa_pedido(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador, dias=[dia(AMANHA + timedelta(days=1))])
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).status_code == 409


def test_pedido_segura_o_tempo_dele(client, servico, prestador_logado, cliente_logado, criar_usuario, login):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    dia_longo = {"inicio": 8 * 60, "fim": 11 * 60}
    salvar(client, headers_prestador, padrao=dia_longo, dias=[dia(AMANHA, dia_longo)])
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 8, 30)).status_code == 201

    # O pedido das 8h30 ocupa até 9h30: 8:00, 8:30 e 9:00 batem nele
    assert livres(client, servico)["dias"][0]["horarios"] == ["09:30", "10:00"]
    # Outra pessoa não consegue um horário encostado
    criar_usuario("cliente", email="bia@teste.com")
    assert pedir(client, servico["id"], login("bia@teste.com"), as_(AMANHA, 9)).status_code == 409


def test_dia_lotado_some_da_lista(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    curtinho = {"inicio": 9 * 60, "fim": 10 * 60}
    salvar(client, headers_prestador, padrao=curtinho, dias=[dia(AMANHA, curtinho)])
    pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9))
    assert livres(client, servico)["dias"] == []


def test_pedido_cancelado_libera_o_horario(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    pedido = pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).json()
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "cancelado"}, headers=headers_cliente)
    assert "09:00" in livres(client, servico)["dias"][0]["horarios"]


def test_fora_do_horario_e_fora_da_grade(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 10)).status_code == 409  # termina às 10h
    # Só de 30 em 30 minutos a partir do começo do dia
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 8, 15)).status_code == 409


def test_desligar_a_agenda(client, servico, prestador_logado, cliente_logado):
    # Agenda desligada = o profissional não está atendendo: ninguém consegue pedir
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    salvar(client, headers_prestador, padrao=None, dias=[])
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).status_code == 409


def test_agenda_ligada_sem_dias_nao_aceita_pedido(client, servico, prestador_logado, cliente_logado):
    # Horário salvo, mas nenhum dia marcado: o profissional não está atendendo
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador, dias=[])
    assert livres(client, servico) == {"tem_agenda": True, "dias": []}
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 9)).status_code == 409


def test_regra_pura_horario_disponivel(db, prestador_logado):
    joao, _ = prestador_logado
    db.add(models.HorarioAtendimento(usuario_id=joao["id"], inicio_min=480, fim_min=600))
    db.add(models.DiaAtendimento(usuario_id=joao["id"], data=AMANHA, inicio_min=480, fim_min=600))
    db.commit()
    assert agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 8))
    assert agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 9))
    assert not agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 9, 30))  # 1h não cabe até 10h
    assert agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 9, 30), duracao=30)
    assert not agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 10))
    assert not agenda.horario_disponivel(db, joao["id"], as_(AMANHA + timedelta(days=1), 8))


def test_horarios_de_quem_nao_e_prestador(client, cliente_logado):
    ana, _ = cliente_logado
    assert client.get(f"/prestadores/{ana['id']}/horarios-livres").status_code == 404


def test_exportacao_e_exclusao(client, prestador_logado, db):
    _, headers = prestador_logado
    salvar(client, headers)
    exportado = client.get("/me/exportar", headers=headers).json()["agenda"]
    assert exportado["padrao"]["inicio"] == 480 and len(exportado["dias"]) == 10
    client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers)
    assert db.query(models.HorarioAtendimento).count() == 0 and db.query(models.DiaAtendimento).count() == 0


# ---------- Duração do serviço ----------
def test_servico_novo_leva_uma_hora_e_pode_mudar(client, servico, prestador_logado):
    _, headers = prestador_logado
    assert servico["duracao_minutos"] == 60
    assert mudar_duracao(client, servico, headers, 240)["duracao_minutos"] == 240
    assert mudar_duracao(client, servico, headers, None)["duracao_minutos"] is None  # a combinar
    for errada in (0, 45, 750):
        resposta = client.patch(f"/servicos/{servico['id']}", headers=headers, json={"duracao_minutos": errada})
        assert resposta.status_code == 422


def test_servico_longo_so_comeca_onde_cabe(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    expediente = {"inicio": 8 * 60, "fim": 18 * 60, "pausa_inicio": 12 * 60, "pausa_fim": 13 * 60}
    salvar(client, headers_prestador, padrao=expediente, dias=[dia(AMANHA, expediente)])
    servico = mudar_duracao(client, servico, headers_prestador, 480)  # dia inteiro

    # 8h de trabalho + 1h de almoço: só cabe começando 8:00, 8:30 ou 9:00
    assert livres(client, servico, com_servico=True)["dias"][0]["horarios"] == ["08:00", "08:30", "09:00"]
    assert pedir(client, servico["id"], headers_cliente, as_(AMANHA, 14)).status_code == 409
    pedido = pedir(client, servico["id"], headers_cliente, as_(AMANHA, 8))
    assert pedido.status_code == 201 and pedido.json()["duracao_minutos"] == 480
    # O pedido ocupa das 8h às 17h (com o almoço): para 1h, só sobra 17:00
    servico_curto = mudar_duracao(client, servico, headers_prestador, 60)
    assert livres(client, servico_curto, com_servico=True)["dias"][0]["horarios"] == ["17:00"]


def test_servico_de_meio_periodo_atravessa_o_almoco(db, prestador_logado):
    joao, _ = prestador_logado
    db.add(models.HorarioAtendimento(usuario_id=joao["id"], inicio_min=480, fim_min=1080))
    db.add(models.DiaAtendimento(
        usuario_id=joao["id"], data=AMANHA, inicio_min=480, fim_min=1080, pausa_inicio_min=720, pausa_fim_min=780,
    ))
    db.commit()
    # 4h começando 10h: 10-12 + almoço + 13-15. Cabe (até 18h)
    assert agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 10), duracao=240)
    # Começando 14:30 terminaria 18:30: não cabe
    assert not agenda.horario_disponivel(db, joao["id"], as_(AMANHA, 14, 30), duracao=240)


def test_horarios_livres_de_servico_de_outro(client, servico, prestador_logado, criar_usuario, login, categoria):
    criar_usuario("prestador", email="carlos@teste.com")
    outro = client.post("/servicos", headers=login("carlos@teste.com"), json={
        "titulo": "Pintura", "preco": "300.00", "unidade_preco": "por_servico", "categoria_id": categoria["id"],
    }).json()
    url = f"/prestadores/{servico['prestador']['id']}/horarios-livres?servico_id={outro['id']}"
    assert client.get(url).status_code == 404


def test_a_combinar_segura_uma_hora(client, servico, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    salvar(client, headers_prestador)
    servico = mudar_duracao(client, servico, headers_prestador, None)
    pedido = pedir(client, servico["id"], headers_cliente, as_(AMANHA, 8)).json()
    assert pedido["duracao_minutos"] is None
    assert livres(client, servico, com_servico=True)["dias"][0]["horarios"] == ["09:00"]
