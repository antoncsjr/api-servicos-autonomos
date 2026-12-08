"""
Testes do jeito justo de iniciar e concluir um pedido:
código de início, "terminei", confirmação do cliente, contestação e prazo automático.
"""
from datetime import timedelta

from app import models
from app.security import agora_utc
from tests.conftest import aceitar_e_pagar, levar_ate_em_andamento, mudar_status
from tests.conftest import contestar as contestar_com_fotos


def ver(client, pedido_id, headers):
    return client.get(f"/pedidos/{pedido_id}", headers=headers).json()


def iniciar(client, pedido_id, codigo, headers):
    return client.post(f"/pedidos/{pedido_id}/iniciar", json={"codigo": codigo}, headers=headers)


def contestar(client, pedido_id, motivo, headers):
    return contestar_com_fotos(client, pedido_id, headers, motivo=motivo)


def codigo_errado(certo):
    return "0000" if certo != "0000" else "1111"


# ---------- Código de início ----------
def test_codigo_aparece_so_para_o_cliente(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)

    codigo = ver(client, pedido["id"], headers_cliente)["codigo_inicio"]

    assert codigo and len(codigo) == 4 and codigo.isdigit()
    # O prestador NÃO vê o código: nem no detalhe, nem na lista, nem na resposta do aceite
    assert ver(client, pedido["id"], headers_prestador)["codigo_inicio"] is None
    lista = client.get("/pedidos", headers=headers_prestador).json()
    assert lista[0]["codigo_inicio"] is None
    exportacao = client.get("/me/exportar", headers=headers_prestador).json()
    assert exportacao["pedidos"][0]["codigo_inicio"] is None


def test_pedido_pendente_ainda_nao_tem_codigo(client, pedido, cliente_logado):
    _, headers = cliente_logado
    assert ver(client, pedido["id"], headers)["codigo_inicio"] is None


def test_nao_inicia_sem_codigo_pelo_patch(client, pedido, prestador_logado):
    _, headers = prestador_logado
    mudar_status(client, pedido["id"], "aceito", headers)

    resposta = mudar_status(client, pedido["id"], "em_andamento", headers)

    assert resposta.status_code == 409
    assert "código" in resposta.json()["detail"]


def test_codigo_errado_nao_inicia(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)
    certo = ver(client, pedido["id"], headers_cliente)["codigo_inicio"]

    resposta = iniciar(client, pedido["id"], codigo_errado(certo), headers_prestador)

    assert resposta.status_code == 400
    assert "Tentativas restantes: 4" in resposta.json()["detail"]
    assert ver(client, pedido["id"], headers_cliente)["status"] == "aceito"


def test_muitos_erros_trocam_o_codigo(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)
    antigo = ver(client, pedido["id"], headers_cliente)["codigo_inicio"]

    respostas = [iniciar(client, pedido["id"], codigo_errado(antigo), headers_prestador) for _ in range(5)]

    assert [r.status_code for r in respostas] == [400, 400, 400, 400, 429]
    novo = ver(client, pedido["id"], headers_cliente)["codigo_inicio"]
    # O código novo funciona (e o antigo não vale mais, a não ser que o sorteio repita)
    assert iniciar(client, pedido["id"], novo, headers_prestador).status_code == 200


def test_cliente_nao_inicia(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)
    codigo = ver(client, pedido["id"], headers_cliente)["codigo_inicio"]

    assert iniciar(client, pedido["id"], codigo, headers_cliente).status_code == 403


def test_codigo_precisa_ter_4_numeros(client, pedido, prestador_logado):
    _, headers = prestador_logado
    mudar_status(client, pedido["id"], "aceito", headers)
    assert iniciar(client, pedido["id"], "12a4", headers).status_code == 422
    assert iniciar(client, pedido["id"], "123", headers).status_code == 422


# ---------- "Terminei" e confirmação ----------
def test_prestador_nao_conclui_sozinho(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], headers_prestador, headers_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", headers_prestador)

    # O prestador tenta confirmar o próprio trabalho: não pode
    assert mudar_status(client, pedido["id"], "concluido", headers_prestador).status_code == 403


def test_prazo_de_48_horas(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], headers_prestador, headers_cliente)

    pedido_agora = mudar_status(client, pedido["id"], "aguardando_confirmacao", headers_prestador).json()

    from datetime import datetime
    finalizado = datetime.fromisoformat(pedido_agora["finalizado_em"])
    prazo = datetime.fromisoformat(pedido_agora["prazo_confirmacao"])
    assert prazo - finalizado == timedelta(hours=48)


def test_prazo_vencido_conclui_sozinho(client, db, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], headers_prestador, headers_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", headers_prestador)

    # "Viajamos no tempo": colocamos o prazo no passado direto no banco
    registro = db.get(models.Pedido, pedido["id"])
    registro.prazo_confirmacao = agora_utc() - timedelta(minutes=1)
    db.commit()

    atual = ver(client, pedido["id"], headers_prestador)

    assert atual["status"] == "concluido"
    assert atual["concluido_automaticamente"] is True
    # E o cliente pode avaliar normalmente
    avaliacao = client.post(
        f"/pedidos/{pedido['id']}/avaliacao", json={"nota": 4, "comentario": "", "pontos_fortes": []},
        headers=headers_cliente,
    )
    assert avaliacao.status_code == 201


def test_prazo_ainda_nao_vencido_continua_aguardando(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], headers_prestador, headers_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", headers_prestador)

    assert ver(client, pedido["id"], headers_cliente)["status"] == "aguardando_confirmacao"


# ---------- Contestação ----------
def preparar_aguardando(client, pedido_id, headers_prestador, headers_cliente):
    levar_ate_em_andamento(client, pedido_id, headers_prestador, headers_cliente)
    mudar_status(client, pedido_id, "aguardando_confirmacao", headers_prestador)


def test_cliente_contesta_com_motivo(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    preparar_aguardando(client, pedido["id"], headers_prestador, headers_cliente)

    resposta = contestar(client, pedido["id"], "  A tomada continua   sem funcionar depois do conserto  ", headers_cliente)

    assert resposta.status_code == 200
    assert resposta.json()["status"] == "em_disputa"
    assert resposta.json()["motivo_contestacao"] == "A tomada continua sem funcionar depois do conserto"
    assert resposta.json()["contestado_em"]
    # O prestador também vê o motivo (para poder responder)
    assert ver(client, pedido["id"], headers_prestador)["motivo_contestacao"] == "A tomada continua sem funcionar depois do conserto"


def test_contestar_exige_motivo_de_verdade(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    preparar_aguardando(client, pedido["id"], headers_prestador, headers_cliente)

    assert contestar(client, pedido["id"], "ruim", headers_cliente).status_code == 422
    assert contestar(client, pedido["id"], "          ruim         ", headers_cliente).status_code == 422


def test_so_contesta_enquanto_aguarda(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado
    resposta = contestar(client, pedido_concluido["id"], "Mudei de ideia depois que o serviço ficou pronto", headers)
    assert resposta.status_code == 409


def test_prestador_nao_contesta(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    preparar_aguardando(client, pedido["id"], headers_prestador, headers_cliente)

    assert contestar(client, pedido["id"], "Quero contestar também porque o cliente sumiu", headers_prestador).status_code == 403


def test_disputa_nao_conclui_sozinha_pelo_prazo(client, db, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    preparar_aguardando(client, pedido["id"], headers_prestador, headers_cliente)
    contestar(client, pedido["id"], "O serviço não foi feito, a parede continua rachada", headers_cliente)
    registro = db.get(models.Pedido, pedido["id"])
    registro.prazo_confirmacao = agora_utc() - timedelta(days=1)
    db.commit()

    # Em disputa, o prazo não conta mais: o pagamento fica retido até resolver
    assert ver(client, pedido["id"], headers_cliente)["status"] == "em_disputa"


def test_acordo_cliente_retira_a_contestacao(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    preparar_aguardando(client, pedido["id"], headers_prestador, headers_cliente)
    contestar(client, pedido["id"], "Faltou passar a massa em toda a parede da sala", headers_cliente)

    resposta = mudar_status(client, pedido["id"], "concluido", headers_cliente)

    assert resposta.json()["status"] == "concluido"


def test_acordo_prestador_devolve_o_pagamento(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    preparar_aguardando(client, pedido["id"], headers_prestador, headers_cliente)
    contestar(client, pedido["id"], "Não apareceu para terminar a instalação da pia", headers_cliente)

    resposta = mudar_status(client, pedido["id"], "cancelado", headers_prestador)

    assert resposta.json()["status"] == "cancelado"


def test_nao_exclui_conta_com_pedido_em_disputa(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    preparar_aguardando(client, pedido["id"], headers_prestador, headers_cliente)
    contestar(client, pedido["id"], "O serviço não foi feito, a parede continua rachada", headers_cliente)

    resposta = client.post("/me/excluir-conta", json={"senha": "Chave-Teste-2026"}, headers=headers_prestador)

    assert resposta.status_code == 409
