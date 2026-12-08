"""
Recusar e cancelar com motivo, e o profissional desistindo de um pedido aceito.

O motivo aparece para a outra pessoa NO PEDIDO; o push só diz "toque para ver
o motivo" (texto livre não vai para a tela bloqueada).
"""
from sqlalchemy import select

from app import models
from tests.conftest import aceitar_e_pagar, mudar_status


def cancelar(client, pedido_id, headers, motivo=None, status="cancelado"):
    corpo = {"status": status}
    if motivo is not None:
        corpo["motivo"] = motivo
    return client.patch(f"/pedidos/{pedido_id}/status", json=corpo, headers=headers)


def ultimo_aviso(db, usuario_id):
    db.expire_all()
    return db.scalars(
        select(models.Notificacao).where(models.Notificacao.usuario_id == usuario_id)
        .order_by(models.Notificacao.id.desc())
    ).first()


def test_recusar_com_motivo(client, pedido, prestador_logado, cliente_logado, db):
    ana, headers_cliente = cliente_logado
    resposta = cancelar(client, pedido["id"], prestador_logado[1], "Não atendo nesse bairro", status="recusado")
    assert resposta.status_code == 200, resposta.text
    visto_pelo_cliente = client.get(f"/pedidos/{pedido['id']}", headers=headers_cliente).json()
    assert visto_pelo_cliente["cancelado_por"] == "prestador"
    assert visto_pelo_cliente["motivo_cancelamento"] == "Não atendo nesse bairro"
    aviso = ultimo_aviso(db, ana["id"])
    assert aviso.tipo == "pedido_recusado"
    assert "Toque para ver o motivo" in aviso.texto and "bairro" not in aviso.texto  # o motivo fica no app


def test_recusar_sem_motivo_continua_valendo(client, pedido, prestador_logado):
    resposta = cancelar(client, pedido["id"], prestador_logado[1], status="recusado")
    assert resposta.status_code == 200
    assert resposta.json()["motivo_cancelamento"] is None


def test_cliente_cancela_com_motivo_opcional(client, pedido, prestador_logado, cliente_logado):
    resposta = cancelar(client, pedido["id"], cliente_logado[1], "  Resolvi sozinho  ")
    assert resposta.status_code == 200
    visto = client.get(f"/pedidos/{pedido['id']}", headers=prestador_logado[1]).json()
    assert visto["cancelado_por"] == "cliente" and visto["motivo_cancelamento"] == "Resolvi sozinho"


def test_motivo_tem_limite(client, pedido, cliente_logado):
    assert cancelar(client, pedido["id"], cliente_logado[1], "x" * 201).status_code == 422


def test_profissional_cancela_aceito_so_com_motivo(client, pedido, prestador_logado, cliente_logado, db):
    _, headers_prestador = prestador_logado
    ana, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)

    for sem_motivo in (None, "", "   ", "ok"):
        resposta = cancelar(client, pedido["id"], headers_prestador, sem_motivo)
        assert resposta.status_code == 422, sem_motivo
        assert "por que" in resposta.json()["detail"]

    resposta = cancelar(client, pedido["id"], headers_prestador, "Fiquei doente, desculpe")
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["status"] == "cancelado"

    db.expire_all()
    registro = db.get(models.Pedido, pedido["id"])
    # Já estava pago: o dinheiro volta para o cliente
    assert registro.pagamento.status == models.StatusPagamento.DEVOLVIDO
    aviso = ultimo_aviso(db, ana["id"])
    assert aviso.titulo == "Pedido cancelado pelo profissional"
    assert "devolvido" in aviso.texto and "Toque para ver o motivo" in aviso.texto
    assert "doente" not in aviso.texto


def test_profissional_cancela_aceito_sem_pagamento(client, pedido, prestador_logado, cliente_logado, db):
    ana, _ = cliente_logado
    mudar_status(client, pedido["id"], "aceito", prestador_logado[1])
    resposta = cancelar(client, pedido["id"], prestador_logado[1], "Imprevisto de família")
    assert resposta.status_code == 200
    assert "devolvido" not in ultimo_aviso(db, ana["id"]).texto


def test_profissional_continua_sem_cancelar_pendente(client, pedido, prestador_logado):
    """Pedido pendente o profissional RECUSA (não cancela)."""
    assert cancelar(client, pedido["id"], prestador_logado[1], "Não posso").status_code == 403


def test_excluir_conta_apaga_o_motivo_de_quem_escreveu(client, pedido, prestador_logado, cliente_logado, db):
    from tests.test_lgpd import excluir_conta

    cancelar(client, pedido["id"], cliente_logado[1], "Mudei de casa")
    assert excluir_conta(client, cliente_logado[1]).status_code == 204
    db.expire_all()
    assert db.get(models.Pedido, pedido["id"]).motivo_cancelamento is None


# ---------- Desistências no perfil do profissional ----------

def desistencias(client, prestador_id):
    return client.get(f"/prestadores/{prestador_id}").json()["desistencias_12_meses"]


def test_desistir_de_pedido_aceito_conta_no_perfil(client, pedido, prestador_logado):
    joao, headers_prestador = prestador_logado
    assert desistencias(client, joao["id"]) == 0
    mudar_status(client, pedido["id"], "aceito", headers_prestador)
    resposta = cancelar(client, pedido["id"], headers_prestador, "Fiquei doente, desculpe")
    assert resposta.status_code == 200, resposta.text
    assert desistencias(client, joao["id"]) == 1


def test_recusar_ou_cliente_cancelar_nao_conta(client, pedido, prestador_logado, cliente_logado, servico):
    joao, headers_prestador = prestador_logado
    cancelar(client, pedido["id"], headers_prestador, "Não atendo nesse bairro", status="recusado")
    outro = client.post("/pedidos", headers=cliente_logado[1], json={
        "servico_id": servico["id"], "data_desejada": pedido["data_desejada"], "endereco": "Rua das Flores, 123",
    }).json()
    mudar_status(client, outro["id"], "aceito", headers_prestador)
    mudar_status(client, outro["id"], "cancelado", cliente_logado[1])  # quem desistiu foi o cliente
    assert desistencias(client, joao["id"]) == 0


def test_desistencia_antiga_sai_da_conta(client, pedido, prestador_logado, db):
    joao, headers_prestador = prestador_logado
    mudar_status(client, pedido["id"], "aceito", headers_prestador)
    cancelar(client, pedido["id"], headers_prestador, "Fiquei doente, desculpe")
    # Faz de conta que foi há 13 meses
    from datetime import datetime, timedelta
    db.get(models.Pedido, pedido["id"]).atualizado_em = datetime.now() - timedelta(days=400)
    db.commit()
    assert desistencias(client, joao["id"]) == 0
