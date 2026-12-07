"""
Testes do pagamento: taxa, dinheiro retido, liberado, devolvido
e, principalmente, as tentativas de BURLAR.
"""
import json
from datetime import timedelta
from decimal import Decimal

from app import config, models
from app.pagamentos import assinar, calcular_valores
from app.security import agora_utc
from tests.conftest import aceitar_e_pagar, levar_ate_em_andamento, mudar_status, pagar


def ver(client, pedido_id, headers):
    return client.get(f"/pedidos/{pedido_id}", headers=headers).json()


def pedir_link(client, pedido_id, headers):
    return client.post(f"/pedidos/{pedido_id}/pagamento", headers=headers)


def enviar_aviso(client, dados: dict, assinatura: str | None = None):
    """Simula o intermediador chamando o webhook (com a assinatura certa, se não for passada outra)."""
    corpo = json.dumps(dados).encode()
    return client.post(
        "/pagamentos/webhook/simulado",
        content=corpo,
        headers={"X-Assinatura": assinatura if assinatura is not None else assinar(corpo)},
    )


# ---------- Taxa ----------
def test_calculo_da_taxa():
    assert calcular_valores(Decimal("120.00"), Decimal("5")) == (Decimal("5"), Decimal("6.00"), Decimal("114.00"))
    # Arredondamento "da escola": 99,99 x 5% = 4,9995 -> 5,00
    assert calcular_valores(Decimal("99.99"), Decimal("5"))[1:] == (Decimal("5.00"), Decimal("94.99"))
    # Taxa + parte do prestador SEMPRE fecha com o preço (nenhum centavo some)
    for preco in ["0.10", "1.01", "33.33", "1234.57"]:
        _, taxa, prestador = calcular_valores(Decimal(preco), Decimal("5"))
        assert taxa + prestador == Decimal(preco)


def test_rota_mostra_a_taxa(client):
    resposta = client.get("/pagamentos/taxa")
    assert resposta.status_code == 200
    assert Decimal(resposta.json()["percentual"]) == Decimal("5")


def test_pedido_ja_nasce_com_a_taxa(pedido):
    # Serviço de R$ 120,00: cliente paga 120, Home In Work fica com 6, prestador recebe 114
    assert Decimal(pedido["preco_no_pedido"]) == Decimal("120.00")
    assert Decimal(pedido["valor_taxa"]) == Decimal("6.00")
    assert Decimal(pedido["valor_prestador"]) == Decimal("114.00")
    assert pedido["pagamento"] is None


def test_taxa_fica_congelada_no_pedido(client, pedido, prestador_logado, monkeypatch):
    _, headers = prestador_logado
    # A taxa sobe depois do pedido feito: o pedido continua com a combinada
    monkeypatch.setattr(config, "TAXA_PLATAFORMA_PERCENTUAL", Decimal("10"))
    assert Decimal(ver(client, pedido["id"], headers)["valor_prestador"]) == Decimal("114.00")


# ---------- Pagar ----------
def test_so_paga_depois_do_aceite(client, pedido, cliente_logado):
    _, headers = cliente_logado
    assert pedir_link(client, pedido["id"], headers).status_code == 409


def test_prestador_nao_paga(client, pedido, prestador_logado):
    _, headers = prestador_logado
    mudar_status(client, pedido["id"], "aceito", headers)
    assert pedir_link(client, pedido["id"], headers).status_code == 403


def test_outro_cliente_nao_paga_pedido_alheio(client, pedido, prestador_logado, criar_usuario, login):
    _, headers_prestador = prestador_logado
    mudar_status(client, pedido["id"], "aceito", headers_prestador)
    criar_usuario("cliente", email="intrusa@teste.com")
    assert pedir_link(client, pedido["id"], login("intrusa@teste.com")).status_code == 404


def test_pedir_link_duas_vezes_nao_cobra_duas_vezes(client, db, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    mudar_status(client, pedido["id"], "aceito", headers_prestador)

    primeiro = pedir_link(client, pedido["id"], headers_cliente).json()["link_pagamento"]
    segundo = pedir_link(client, pedido["id"], headers_cliente).json()["link_pagamento"]

    assert primeiro == segundo
    assert db.query(models.Pagamento).count() == 1


def test_pagamento_fica_retido_e_libera_o_codigo(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    mudar_status(client, pedido["id"], "aceito", headers_prestador)
    pedir_link(client, pedido["id"], headers_cliente)

    # Antes de pagar: cliente ainda não vê o código e o prestador não consegue iniciar
    antes = ver(client, pedido["id"], headers_cliente)
    assert antes["codigo_inicio"] is None
    assert antes["pagamento"]["status"] == "aguardando"
    tentativa = client.post(f"/pedidos/{pedido['id']}/iniciar", json={"codigo": "1234"}, headers=headers_prestador)
    assert tentativa.status_code == 409
    assert "pagou" in tentativa.json()["detail"]

    pagar(client, pedido["id"], headers_cliente)

    depois = ver(client, pedido["id"], headers_cliente)
    assert depois["pagamento"]["status"] == "retido"
    assert depois["pagamento"]["pago_em"]
    assert len(depois["codigo_inicio"]) == 4
    assert ver(client, pedido["id"], headers_prestador)["codigo_inicio"] is None  # prestador continua sem ver


def test_nao_paga_de_novo_depois_de_pago(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)
    assert pedir_link(client, pedido["id"], headers_cliente).status_code == 409


def test_pagina_do_pagamento_simulado(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    mudar_status(client, pedido["id"], "aceito", headers_prestador)
    link = pedir_link(client, pedido["id"], headers_cliente).json()["link_pagamento"]

    pagina = client.get("/pagamentos/simulado/" + link.rsplit("/", 1)[-1])

    assert pagina.status_code == 200
    assert "R$ 120,00" in pagina.text


# ---------- Tentativas de burlar ----------
def preparar_cobranca(client, pedido_id, headers_prestador, headers_cliente):
    mudar_status(client, pedido_id, "aceito", headers_prestador)
    return pedir_link(client, pedido_id, headers_cliente).json()["link_pagamento"].rsplit("/", 1)[-1]


def test_aviso_falso_sem_assinatura_e_recusado(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    id_externo = preparar_cobranca(client, pedido["id"], headers_prestador, headers_cliente)

    # Alguém (o próprio cliente, por exemplo) tenta avisar "paguei" direto na API
    resposta = enviar_aviso(
        client, {"id_externo": id_externo, "evento": "pagamento_aprovado", "valor": "120.00"},
        assinatura="assinatura-inventada",
    )

    assert resposta.status_code == 400
    assert ver(client, pedido["id"], headers_cliente)["pagamento"]["status"] == "aguardando"


def test_aviso_com_valor_menor_e_recusado(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    id_externo = preparar_cobranca(client, pedido["id"], headers_prestador, headers_cliente)

    resposta = enviar_aviso(client, {"id_externo": id_externo, "evento": "pagamento_aprovado", "valor": "1.00"})

    assert resposta.status_code == 400
    assert ver(client, pedido["id"], headers_cliente)["pagamento"]["status"] == "aguardando"


def test_aviso_de_cobranca_que_nao_existe(client):
    resposta = enviar_aviso(client, {"id_externo": "sim_inventado", "evento": "pagamento_aprovado", "valor": "1.00"})
    assert resposta.status_code == 400


def test_aviso_repetido_nao_muda_nada(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    id_externo = preparar_cobranca(client, pedido["id"], headers_prestador, headers_cliente)
    aviso = {"id_externo": id_externo, "evento": "pagamento_aprovado", "valor": "120.00"}

    assert enviar_aviso(client, aviso).status_code == 200
    pago_em = ver(client, pedido["id"], headers_cliente)["pagamento"]["pago_em"]
    assert enviar_aviso(client, aviso).status_code == 200

    depois = ver(client, pedido["id"], headers_cliente)["pagamento"]
    assert depois["status"] == "retido"
    assert depois["pago_em"] == pago_em


# ---------- O dinheiro segue o pedido ----------
def test_concluido_libera_para_o_prestador(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado
    pagamento = ver(client, pedido_concluido["id"], headers)["pagamento"]
    assert pagamento["status"] == "liberado"
    assert pagamento["liberado_em"]


def test_prestador_nao_recebe_so_dizendo_que_terminou(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], headers_prestador, headers_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", headers_prestador)

    assert ver(client, pedido["id"], headers_prestador)["pagamento"]["status"] == "retido"


def test_prazo_vencido_libera_o_pagamento(client, db, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], headers_prestador, headers_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", headers_prestador)
    registro = db.get(models.Pedido, pedido["id"])
    registro.prazo_confirmacao = agora_utc() - timedelta(minutes=1)
    db.commit()

    assert ver(client, pedido["id"], headers_prestador)["pagamento"]["status"] == "liberado"


def test_cancelado_depois_de_pago_devolve(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)

    resposta = mudar_status(client, pedido["id"], "cancelado", headers_cliente)

    assert resposta.json()["pagamento"]["status"] == "devolvido"
    assert resposta.json()["pagamento"]["devolvido_em"]


def test_cancelado_antes_de_pagar_anula_a_cobranca(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    id_externo = preparar_cobranca(client, pedido["id"], headers_prestador, headers_cliente)
    mudar_status(client, pedido["id"], "cancelado", headers_cliente)
    assert ver(client, pedido["id"], headers_cliente)["pagamento"]["status"] == "cancelado"

    # O cliente paga o link antigo mesmo assim: o dinheiro volta na hora
    client.post(f"/pagamentos/simulado/{id_externo}")

    assert ver(client, pedido["id"], headers_cliente)["pagamento"]["status"] == "devolvido"


def test_disputa_segura_o_dinheiro_e_devolucao_do_prestador(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], headers_prestador, headers_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", headers_prestador)
    client.post(f"/pedidos/{pedido['id']}/contestar", json={"motivo": "Não terminou o serviço"}, headers=headers_cliente)
    assert ver(client, pedido["id"], headers_cliente)["pagamento"]["status"] == "retido"

    mudar_status(client, pedido["id"], "cancelado", headers_prestador)

    assert ver(client, pedido["id"], headers_cliente)["pagamento"]["status"] == "devolvido"


def test_exportacao_lgpd_inclui_o_pagamento(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado
    exportado = client.get("/me/exportar", headers=headers).json()
    assert exportado["pedidos"][0]["pagamento"]["status"] == "liberado"
