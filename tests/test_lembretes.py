"""
O relógio da API: lembretes de horário (véspera e 1 hora antes, para o cliente
E o profissional), conclusão pelo prazo com aviso, e o lembrete de avaliar.
Os testes chamam as funções direto, com um "agora" fixo (o relógio de verdade
fica desligado nos testes, veja conftest.py).
"""
from datetime import datetime, timedelta

from sqlalchemy import select

from app import models
from app.lembretes import dia_falado, enviar_lembretes, enviar_lembretes_de_avaliar, hora_curta, rodar_uma_vez
from app.security import agora_utc
from tests.conftest import aceitar_e_pagar, levar_ate_em_andamento, mudar_status
from tests.test_combinar_horario import DEPOIS_DE_AMANHA_8H, propor, responder


def lembretes(db, tipo="lembrete_horario"):
    db.expire_all()  # o que a API gravou por outra sessão
    return db.scalars(
        select(models.Notificacao).where(models.Notificacao.tipo == tipo)
        .order_by(models.Notificacao.id)
    ).all()


def quando_do(db, pedido_id) -> datetime:
    db.expire_all()
    return db.get(models.Pedido, pedido_id).data_desejada


# ---------- Textos ----------
def test_hora_e_dia_do_jeito_que_se_fala():
    agora = datetime(2027, 1, 14, 20, 0)
    assert hora_curta(datetime(2027, 1, 15, 10, 0)) == "10h"
    assert hora_curta(datetime(2027, 1, 15, 9, 30)) == "9h30"
    assert dia_falado(datetime(2027, 1, 14, 22, 0), agora) == "hoje"
    assert dia_falado(datetime(2027, 1, 15, 10, 0), agora) == "amanhã"
    assert dia_falado(datetime(2027, 1, 20, 10, 0), agora) == "dia 20/01"


# ---------- Véspera ----------
def test_vespera_vai_para_os_dois_uma_vez_so(client, pedido, prestador_logado, cliente_logado, db):
    joao, headers_prestador = prestador_logado
    ana, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)
    quando = quando_do(db, pedido["id"])

    # 25h antes: ainda não
    assert enviar_lembretes(db, agora=quando - timedelta(hours=25)) == 0
    # 23h antes: sai
    assert enviar_lembretes(db, agora=quando - timedelta(hours=23)) == 1
    avisos = lembretes(db)
    assert {a.usuario_id for a in avisos} == {joao["id"], ana["id"]}
    assert all(a.pedido_id == pedido["id"] for a in avisos)
    assert avisos[0].titulo.startswith("Lembrete: ") and "10h" in avisos[0].titulo

    # O relógio passa de novo (de minuto em minuto): não repete
    assert enviar_lembretes(db, agora=quando - timedelta(hours=22, minutes=59)) == 0
    assert len(lembretes(db)) == 2


def test_uma_hora_antes(client, pedido, prestador_logado, cliente_logado, db):
    aceitar_e_pagar(client, pedido["id"], prestador_logado[1], cliente_logado[1])
    quando = quando_do(db, pedido["id"])
    enviar_lembretes(db, agora=quando - timedelta(hours=20))   # véspera
    # Entre a véspera e 1h antes: nada
    assert enviar_lembretes(db, agora=quando - timedelta(hours=3)) == 0
    assert enviar_lembretes(db, agora=quando - timedelta(minutes=59)) == 1
    assert enviar_lembretes(db, agora=quando - timedelta(minutes=58)) == 0
    avisos = lembretes(db)
    assert len(avisos) == 4
    assert avisos[-1].titulo.startswith("Daqui a pouco")


def test_combinado_em_cima_da_hora_so_recebe_o_de_1h(client, pedido, prestador_logado, cliente_logado, db):
    """Faltando menos de 2h, a véspera não sai: só o de 1 hora antes."""
    aceitar_e_pagar(client, pedido["id"], prestador_logado[1], cliente_logado[1])
    quando = quando_do(db, pedido["id"])
    assert enviar_lembretes(db, agora=quando - timedelta(minutes=90)) == 0
    assert enviar_lembretes(db, agora=quando - timedelta(minutes=50)) == 1
    db.expire_all()
    pedido_db = db.get(models.Pedido, pedido["id"])
    assert pedido_db.lembrete_uma_hora_em is not None and pedido_db.lembrete_vespera_em is not None
    assert len(lembretes(db)) == 2


# ---------- Quando NÃO manda ----------
def test_pendente_nao_recebe_lembrete(client, pedido, db):
    quando = quando_do(db, pedido["id"])
    assert enviar_lembretes(db, agora=quando - timedelta(hours=20)) == 0
    assert lembretes(db) == []


def test_cancelado_nao_recebe_lembrete(client, pedido, prestador_logado, cliente_logado, db):
    mudar_status(client, pedido["id"], "aceito", prestador_logado[1])
    resposta = mudar_status(client, pedido["id"], "cancelado", cliente_logado[1])
    assert resposta.status_code == 200, resposta.text
    quando = quando_do(db, pedido["id"])
    assert enviar_lembretes(db, agora=quando - timedelta(hours=20)) == 0


def test_depois_do_horario_nao_manda(client, pedido, prestador_logado, cliente_logado, db):
    aceitar_e_pagar(client, pedido["id"], prestador_logado[1], cliente_logado[1])
    quando = quando_do(db, pedido["id"])
    assert enviar_lembretes(db, agora=quando + timedelta(minutes=5)) == 0


# ---------- Pago x não pago ----------
def test_sem_pagamento_o_lembrete_avisa(client, pedido, prestador_logado, cliente_logado, db):
    joao, headers_prestador = prestador_logado
    ana, _ = cliente_logado
    mudar_status(client, pedido["id"], "aceito", headers_prestador)
    quando = quando_do(db, pedido["id"])
    enviar_lembretes(db, agora=quando - timedelta(hours=20))
    por_pessoa = {a.usuario_id: a.texto for a in lembretes(db)}
    assert "Falta pagar" in por_pessoa[ana["id"]]
    assert "ainda não pagou" in por_pessoa[joao["id"]]


def test_pago_fala_do_codigo_e_nada_de_endereco_ou_valor(client, pedido, prestador_logado, cliente_logado, db):
    aceitar_e_pagar(client, pedido["id"], prestador_logado[1], cliente_logado[1])
    quando = quando_do(db, pedido["id"])
    enviar_lembretes(db, agora=quando - timedelta(hours=20))
    for aviso in lembretes(db):
        assert "código de início" in aviso.texto
        assert "Instalação de chuveiro" in aviso.texto
        # Push aparece na tela bloqueada: sem endereço e sem dinheiro
        assert "Rua das Flores" not in aviso.texto and "R$" not in aviso.texto and "120" not in aviso.texto


# ---------- Horário mudou ----------
def test_novo_horario_ganha_lembretes_novos(client, pedido, prestador_logado, cliente_logado, db):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)
    quando = quando_do(db, pedido["id"])
    enviar_lembretes(db, agora=quando - timedelta(hours=20))
    assert len(lembretes(db)) == 2

    # Combinaram outro dia: os lembretes do horário velho não valem mais
    assert propor(client, pedido["id"], headers_prestador).status_code == 200
    assert responder(client, pedido["id"], headers_cliente, True).status_code == 200
    novo = quando_do(db, pedido["id"])
    assert novo == DEPOIS_DE_AMANHA_8H
    pedido_db = db.get(models.Pedido, pedido["id"])
    assert pedido_db.lembrete_vespera_em is None and pedido_db.lembrete_uma_hora_em is None

    assert enviar_lembretes(db, agora=novo - timedelta(hours=20)) == 1
    assert len(lembretes(db)) == 4
    assert "8h" in lembretes(db)[-1].titulo


# ---------- Prazo de confirmação: o relógio conclui e avisa ----------
def vencer_prazo(client, db, pedido_id, headers_prestador, headers_cliente):
    """Leva até "aguardando confirmação" e põe o prazo no passado."""
    levar_ate_em_andamento(client, pedido_id, headers_prestador, headers_cliente)
    mudar_status(client, pedido_id, "aguardando_confirmacao", headers_prestador)
    registro = db.get(models.Pedido, pedido_id)
    registro.prazo_confirmacao = agora_utc() - timedelta(minutes=1)
    db.commit()


def test_relogio_conclui_o_prazo_vencido_e_avisa_os_dois(client, pedido, prestador_logado, cliente_logado, db):
    joao, headers_prestador = prestador_logado
    ana, headers_cliente = cliente_logado
    vencer_prazo(client, db, pedido["id"], headers_prestador, headers_cliente)

    # Ninguém abriu o app: só o relógio passou
    rodar_uma_vez(db)
    db.expire_all()
    registro = db.get(models.Pedido, pedido["id"])
    assert registro.status == models.StatusPedido.CONCLUIDO and registro.concluido_automaticamente
    assert registro.pagamento.status == models.StatusPagamento.LIBERADO  # o dinheiro segue o caminho

    avisos = {a.usuario_id: a for a in lembretes(db, "pedido_concluido")}
    assert set(avisos) == {joao["id"], ana["id"]}
    assert "prazo" in avisos[joao["id"]].texto and "avalie" in avisos[ana["id"]].texto

    # Outra volta do relógio (ou alguém abrindo o pedido): não avisa de novo
    rodar_uma_vez(db)
    client.get(f"/pedidos/{pedido['id']}", headers=headers_cliente)
    assert len(lembretes(db, "pedido_concluido")) == 2


def test_abrir_o_pedido_tambem_conclui_e_avisa(client, pedido, prestador_logado, cliente_logado, db):
    """Com o relógio desligado, a rota continua garantindo o prazo (e agora avisa)."""
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    vencer_prazo(client, db, pedido["id"], headers_prestador, headers_cliente)
    assert client.get(f"/pedidos/{pedido['id']}", headers=headers_prestador).json()["status"] == "concluido"
    assert len(lembretes(db, "pedido_concluido")) == 2


# ---------- Lembrete de avaliar ----------
def concluido_ha(db, pedido_id, tempo):
    registro = db.get(models.Pedido, pedido_id)
    registro.concluido_em = agora_utc() - tempo
    db.commit()


def test_lembra_de_avaliar_um_dia_depois_uma_vez_so(client, pedido_concluido, prestador_logado, cliente_logado, db):
    ana, _ = cliente_logado
    # Logo depois de concluir: ainda não (dá tempo de avaliar sozinho)
    assert enviar_lembretes_de_avaliar(db) == 0
    concluido_ha(db, pedido_concluido["id"], timedelta(days=1, minutes=1))
    assert enviar_lembretes_de_avaliar(db) == 1
    [aviso] = lembretes(db, "lembrete_avaliar")
    assert aviso.usuario_id == ana["id"] and aviso.pedido_id == pedido_concluido["id"]
    assert "Instalação de chuveiro" in aviso.texto and "R$" not in aviso.texto
    assert enviar_lembretes_de_avaliar(db) == 0  # uma vez só


def test_nao_lembra_quem_ja_avaliou(client, pedido_concluido, cliente_logado, db):
    resposta = client.post(
        f"/pedidos/{pedido_concluido['id']}/avaliacao", headers=cliente_logado[1],
        json={"nota": 5, "comentario": "", "pontos_fortes": []},
    )
    assert resposta.status_code == 201, resposta.text
    concluido_ha(db, pedido_concluido["id"], timedelta(days=2))
    assert enviar_lembretes_de_avaliar(db) == 0


def test_nao_lembra_servico_antigo_nem_tirado_da_lista(client, pedido_concluido, cliente_logado, db):
    concluido_ha(db, pedido_concluido["id"], timedelta(days=8))
    assert enviar_lembretes_de_avaliar(db) == 0

    concluido_ha(db, pedido_concluido["id"], timedelta(days=2))
    registro = db.get(models.Pedido, pedido_concluido["id"])
    registro.arquivado_cliente_em = agora_utc()
    db.commit()
    assert enviar_lembretes_de_avaliar(db) == 0
