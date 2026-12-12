"""
Testes do pagamento com cartão de crédito ou débito.

As regras que importam:
- a taxa do cartão é paga pelo CLIENTE e cobre exatamente o custo do Asaas;
- os 3,5% do Home In Work (5% nos testes) são só sobre o preço do serviço;
- o profissional recebe o mesmo que no Pix;
- o repasse só sai com o dinheiro na conta (pago ou ANTECIPADO);
- chargeback para o dinheiro, aparece para a equipe e, perdido, é descontado.
"""
from decimal import Decimal

import pytest

from app import config, models, pagamentos
from app.pagamentos import taxa_do_cartao
from tests.conftest import mudar_status
from tests.test_asaas import CPF_VALIDO, concluir, pagamento_do, webhook


@pytest.fixture(autouse=True)
def cartao_ligado(monkeypatch):
    monkeypatch.setattr(config, "CARTAO_LIGADO", True)
    monkeypatch.setattr(config, "CARTAO_PERCENTUAL", Decimal("2.99"))
    monkeypatch.setattr(config, "CARTAO_ANTECIPACAO_PERCENTUAL", Decimal("1.25"))
    monkeypatch.setattr(config, "CARTAO_TAXA_FIXA", Decimal("0.49"))
    monkeypatch.setattr(config, "CARTAO_LIMITE_POR_PEDIDO", Decimal("300"))


def pedir_no_cartao(client, pedido_id, headers, cpf=None):
    corpo = {"forma": "cartao"}
    if cpf:
        corpo["cpf"] = cpf
    return client.post(f"/pedidos/{pedido_id}/pagamento", headers=headers, json=corpo)


# ---------- A conta da taxa do cartão ----------
def test_taxa_do_cartao_cobre_o_custo_do_asaas():
    # Serviço de R$ 80: o cliente paga R$ 84,06 no cartão
    assert taxa_do_cartao(Decimal("80.00")) == Decimal("4.06")
    for preco in ["10.00", "80.00", "120.00", "299.99"]:
        preco = Decimal(preco)
        total = preco + taxa_do_cartao(preco)
        custo_do_asaas = total * Decimal("0.0424") + Decimal("0.49")
        # Depois do Asaas tirar a parte dele, sobra pelo menos o preço do serviço...
        assert total - custo_do_asaas >= preco
        # ...e no máximo 1 centavo a mais (o cliente não paga a mais)
        assert total - custo_do_asaas < preco + Decimal("0.02")


def test_opcoes_mostram_o_total_de_cada_forma(client, pedido, cliente_logado):
    _, headers = cliente_logado
    pix, cartao = client.get(f"/pedidos/{pedido['id']}/pagamento/opcoes", headers=headers).json()
    assert pix["forma"] == "pix_boleto" and Decimal(pix["total"]) == Decimal("120.00")
    assert Decimal(pix["taxa_cartao"]) == 0
    assert cartao["forma"] == "cartao" and cartao["disponivel"] is True
    assert Decimal(cartao["total"]) == Decimal("125.83")
    assert Decimal(cartao["taxa_cartao"]) == Decimal("5.83")


def test_opcoes_so_para_o_cliente(client, pedido, prestador_logado):
    assert client.get(f"/pedidos/{pedido['id']}/pagamento/opcoes", headers=prestador_logado[1]).status_code == 403


def test_cartao_desligado(client, pedido, prestador_logado, cliente_logado, monkeypatch):
    monkeypatch.setattr(config, "CARTAO_LIGADO", False)
    _, headers = cliente_logado
    [pix] = client.get(f"/pedidos/{pedido['id']}/pagamento/opcoes", headers=headers).json()
    assert pix["forma"] == "pix_boleto"  # o app nem mostra o cartão
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "aceito"}, headers=prestador_logado[1])
    assert pedir_no_cartao(client, pedido["id"], headers).status_code == 409


def test_limite_por_pedido_no_cartao(client, pedido, prestador_logado, cliente_logado, monkeypatch):
    monkeypatch.setattr(config, "CARTAO_LIMITE_POR_PEDIDO", Decimal("100"))
    _, headers = cliente_logado
    _, cartao = client.get(f"/pedidos/{pedido['id']}/pagamento/opcoes", headers=headers).json()
    assert cartao["disponivel"] is False and "100,00" in cartao["motivo"]
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "aceito"}, headers=prestador_logado[1])
    resposta = pedir_no_cartao(client, pedido["id"], headers)
    assert resposta.status_code == 409 and "Pix" in resposta.json()["detail"]


# ---------- Pagar no cartão (intermediador simulado) ----------
def test_cliente_paga_a_taxa_e_o_profissional_recebe_o_mesmo(client, pedido, prestador_logado, cliente_logado, db):
    _, h_prestador = prestador_logado
    _, h_cliente = cliente_logado
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "aceito"}, headers=h_prestador)
    resposta = pedir_no_cartao(client, pedido["id"], h_cliente)
    assert resposta.status_code == 200, resposta.text
    pago = resposta.json()["pedido"]["pagamento"]
    assert pago["forma"] == "cartao"
    assert Decimal(pago["valor"]) == Decimal("125.83")
    assert Decimal(pago["valor_taxa_cartao"]) == Decimal("5.83")
    # A taxa do Home In Work continua sobre os R$ 120 (não sobre os R$ 125,83)
    pagamento = pagamento_do(db, pedido["id"])
    assert pagamento.valor_taxa == Decimal("6.00")
    assert pagamento.valor_prestador == Decimal("114.00")
    assert pagamento.valor_servico == Decimal("120.00")

    # Paga na página do intermediador e o aviso com o TOTAL é aceito
    id_externo = resposta.json()["link_pagamento"].rsplit("/", 1)[-1]
    assert client.post(f"/pagamentos/simulado/{id_externo}").status_code == 200
    assert pagamento_do(db, pedido["id"]).status == models.StatusPagamento.RETIDO


def test_trocar_de_pix_para_cartao_apaga_a_cobranca_antiga(client, pedido, prestador_logado, cliente_logado, db):
    _, h_cliente = cliente_logado
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "aceito"}, headers=prestador_logado[1])
    pix = client.post(f"/pedidos/{pedido['id']}/pagamento", headers=h_cliente).json()
    cartao = pedir_no_cartao(client, pedido["id"], h_cliente).json()
    assert pix["link_pagamento"] != cartao["link_pagamento"]
    # O link antigo (Pix, R$ 120) não existe mais: não dá para pagar duas vezes
    antigo = pix["link_pagamento"].rsplit("/", 1)[-1]
    assert client.get(f"/pagamentos/simulado/{antigo}").status_code == 404
    assert db.query(models.Pagamento).filter_by(pedido_id=pedido["id"]).count() == 1
    # Pedir de novo no cartão devolve a MESMA cobrança
    assert pedir_no_cartao(client, pedido["id"], h_cliente).json()["link_pagamento"] == cartao["link_pagamento"]


def test_recibo_do_profissional_mostra_o_valor_do_servico(client, pedido, prestador_logado, cliente_logado, db):
    _, h_prestador = prestador_logado
    _, h_cliente = cliente_logado
    client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "aceito"}, headers=h_prestador)
    resposta = pedir_no_cartao(client, pedido["id"], h_cliente)
    client.post(f"/pagamentos/simulado/{resposta.json()['link_pagamento'].rsplit('/', 1)[-1]}")
    codigo = client.get(f"/pedidos/{pedido['id']}", headers=h_cliente).json()["codigo_inicio"]
    client.post(f"/pedidos/{pedido['id']}/iniciar", json={"codigo": codigo}, headers=h_prestador)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", h_prestador)
    mudar_status(client, pedido["id"], "concluido", h_cliente)

    do_prestador = client.get(f"/pedidos/{pedido['id']}/recibo", headers=h_prestador).text
    assert "R$ 120,00" in do_prestador and "125,83" not in do_prestador
    do_cliente = client.get(f"/pedidos/{pedido['id']}/recibo", headers=h_cliente).text
    assert "Taxa do cartão" in do_cliente and "R$ 125,83" in do_cliente and "R$ 5,83" in do_cliente

    ganhos = client.get("/me/ganhos", headers=h_prestador).json()
    assert Decimal(ganhos["repasses"][0]["valor"]) == Decimal("120.00")


# ---------- Cartão no Asaas ----------
@pytest.fixture
def asaas(monkeypatch):
    from tests.test_asaas import ligar_asaas
    return ligar_asaas(monkeypatch)


@pytest.fixture
def aceito(client, pedido, prestador_logado, db):
    usuario, headers = prestador_logado
    db.get(models.Usuario, usuario["id"]).asaas_wallet_id = "wal_do_joao"
    db.commit()
    assert client.patch(f"/pedidos/{pedido['id']}/status", json={"status": "aceito"},
                        headers=headers).status_code == 200
    return pedido


def pagar_no_cartao_pelo_asaas(client, pedido_id, headers, asaas):
    assert pedir_no_cartao(client, pedido_id, headers, CPF_VALIDO).status_code == 200
    numero = list(asaas.cobrancas)[-1]
    asaas.cobrancas[numero]["status"] = "CONFIRMED"  # cartão aprovado
    assert webhook(client, "PAYMENT_CONFIRMED", {"id": numero, "value": 125.83, "status": "CONFIRMED"}).status_code == 200
    return numero


def test_cobranca_no_cartao_vai_como_credit_card_com_o_total(client, aceito, cliente_logado, asaas):
    assert pedir_no_cartao(client, aceito["id"], cliente_logado[1], CPF_VALIDO).status_code == 200
    [cobranca] = asaas.feitas("POST", "/payments")
    assert cobranca["billingType"] == "CREDIT_CARD"
    assert cobranca["value"] == 125.83


def test_pix_nunca_vai_como_undefined(client, aceito, cliente_logado, asaas, monkeypatch):
    # Mesmo que alguém configure UNDEFINED, o Pix/boleto não deixa pagar no cartão sem a taxa
    monkeypatch.setattr(config, "ASAAS_FORMA_DE_PAGAMENTO", "UNDEFINED")
    client.post(f"/pedidos/{aceito['id']}/pagamento", headers=cliente_logado[1], json={"cpf": CPF_VALIDO})
    [cobranca] = asaas.feitas("POST", "/payments")
    assert cobranca["billingType"] == "BOLETO"


def test_cartao_antecipado_repassa_na_conclusao(client, aceito, cliente_logado, prestador_logado, asaas, db):
    _, h_cliente = cliente_logado
    numero = pagar_no_cartao_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    # Sem antecipação ainda: o dinheiro não caiu, o repasse espera (sem capital de giro)
    concluir(client, aceito["id"], prestador_logado[1], h_cliente)
    assert asaas.feitas("POST", "/transfers") == []
    # O Asaas antecipou (dias úteis depois): agora repassa, só a parte do profissional
    asaas.cobrancas[numero]["anticipated"] = True
    pagamentos.sincronizar_pagamentos(db)
    [repasse] = asaas.feitas("POST", "/transfers")
    assert repasse["value"] == 114.0
    assert pagamento_do(db, aceito["id"]).status == models.StatusPagamento.LIBERADO


# ---------- Chargeback ----------
def test_chargeback_aberto_segura_o_dinheiro(client, aceito, cliente_logado, prestador_logado, asaas, db):
    _, h_cliente = cliente_logado
    numero = pagar_no_cartao_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    asaas.cobrancas[numero]["anticipated"] = True
    assert webhook(client, "PAYMENT_CHARGEBACK_REQUESTED",
                   {"id": numero, "value": 125.83, "status": "CHARGEBACK_REQUESTED"}).status_code == 200
    concluir(client, aceito["id"], prestador_logado[1], h_cliente)
    # Contestado no banco: nada vai para o profissional enquanto não resolver
    assert asaas.feitas("POST", "/transfers") == []
    pagamento = pagamento_do(db, aceito["id"])
    assert pagamento.chargeback_status == "aberto" and pagamento.status == models.StatusPagamento.RETIDO


def test_equipe_ve_e_resolve_o_chargeback(client, aceito, cliente_logado, prestador_logado, asaas, db,
                                          criar_usuario, login):
    _, h_cliente = cliente_logado
    numero = pagar_no_cartao_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    asaas.cobrancas[numero]["anticipated"] = True
    webhook(client, "PAYMENT_CHARGEBACK_REQUESTED", {"id": numero, "value": 125.83})
    concluir(client, aceito["id"], prestador_logado[1], h_cliente)

    equipe = criar_usuario("cliente", email="equipe@teste.com")
    db.get(models.Usuario, equipe["id"]).eh_admin = True
    db.commit()
    h_equipe = login("equipe@teste.com")
    assert client.get("/admin/chargebacks", headers=h_cliente).status_code == 403  # só a equipe
    [caso] = client.get("/admin/chargebacks", headers=h_equipe).json()
    assert caso["pedido_id"] == aceito["id"] and caso["chargeback_status"] == "aberto"

    # Ganhamos a disputa: o dinheiro volta a andar e o profissional recebe
    resposta = client.post(f"/admin/chargebacks/{caso['pagamento_id']}", json={"situacao": "revertido"},
                           headers=h_equipe)
    assert resposta.status_code == 200 and resposta.json()["chargeback_status"] == "revertido"
    assert len(asaas.feitas("POST", "/transfers")) == 1


def test_chargeback_perdido_antes_do_repasse_ninguem_recebe(client, aceito, cliente_logado, prestador_logado,
                                                            asaas, db):
    _, h_cliente = cliente_logado
    numero = pagar_no_cartao_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    webhook(client, "PAYMENT_CHARGEBACK_REQUESTED", {"id": numero, "value": 125.83})
    concluir(client, aceito["id"], prestador_logado[1], h_cliente)  # parado pelo chargeback
    pagamentos.aplicar_chargeback(db, pagamento_do(db, aceito["id"]), "perdido")
    pagamentos.sincronizar_pagamentos(db)
    assert asaas.feitas("POST", "/transfers") == []
    assert asaas.feitas("POST", f"/payments/{numero}/refund") == []  # o banco já devolveu
    assert pagamento_do(db, aceito["id"]).status == models.StatusPagamento.DEVOLVIDO


def test_chargeback_perdido_depois_do_repasse_desconta_do_proximo(client, aceito, cliente_logado, prestador_logado,
                                                                  asaas, db, servico):
    usuario, h_prestador = prestador_logado
    _, h_cliente = cliente_logado
    numero = pagar_no_cartao_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    asaas.cobrancas[numero]["anticipated"] = True
    concluir(client, aceito["id"], h_prestador, h_cliente)
    assert len(asaas.feitas("POST", "/transfers")) == 1  # o profissional já recebeu R$ 114

    # Semanas depois, chargeback perdido: R$ 114 viram débito do profissional
    pagamentos.aplicar_chargeback(db, pagamento_do(db, aceito["id"]), "aberto")
    pagamentos.aplicar_chargeback(db, pagamento_do(db, aceito["id"]), "perdido")
    db.expire_all()
    assert db.get(models.Usuario, usuario["id"]).debito_chargeback == Decimal("114.00")

    # Próximo pedido (R$ 120 -> R$ 114 para ele): tudo vai para o débito
    from tests.conftest import AMANHA
    from datetime import datetime, timedelta
    outro_dia = (datetime.fromisoformat(AMANHA) + timedelta(days=1)).isoformat()
    novo = client.post("/pedidos", headers=h_cliente, json={
        "servico_id": servico["id"], "data_desejada": outro_dia, "endereco": "Rua das Flores, 123",
    }).json()
    client.patch(f"/pedidos/{novo['id']}/status", json={"status": "aceito"}, headers=h_prestador)
    numero2 = pagar_no_cartao_pelo_asaas(client, novo["id"], h_cliente, asaas)
    asaas.cobrancas[numero2]["anticipated"] = True
    concluir(client, novo["id"], h_prestador, h_cliente)

    assert len(asaas.feitas("POST", "/transfers")) == 1  # nada novo transferido
    pagamento = pagamento_do(db, novo["id"])
    assert pagamento.repasse_desconto == Decimal("114.00")
    assert pagamento.repasse_status == models.StatusRepasse.FEITO
    assert db.get(models.Usuario, usuario["id"]).debito_chargeback == Decimal("0.00")


def test_desconto_parcial_do_chargeback():
    pagamento = models.Pagamento(valor_prestador=Decimal("114.00"), repasse_desconto=Decimal("50.00"))
    assert pagamentos.valor_do_repasse(pagamento) == Decimal("64.00")


# ---------- Termos e produção ----------
def test_termos_falam_da_taxa_do_cartao_e_do_chargeback():
    from app.textos_legais import REGRAS_DE_USO
    texto = " ".join(REGRAS_DE_USO)
    assert "taxa do cartão" in texto and "chargeback" in texto


def test_producao_recusa_undefined(monkeypatch):
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    monkeypatch.setattr(config, "PROVEDOR_PAGAMENTO", "asaas")
    monkeypatch.setattr(config, "ASAAS_FORMA_DE_PAGAMENTO", "UNDEFINED")
    assert any("ASAAS_FORMA_DE_PAGAMENTO" in p for p in config.problemas_de_producao())


def test_comando_mostra_a_conta_do_cartao(capsys):
    from app.cartao import main
    assert main(["taxa", "80"]) == 0
    saida = capsys.readouterr().out
    assert "84,06" in saida.replace(".", ",") and "Serviço" in saida


def test_comando_liga_a_antecipacao_no_asaas(asaas, capsys):
    from app.cartao import main
    assert main(["antecipacao", "ligar"]) == 0
    assert asaas.feitas("PUT", "/anticipations/configurations") == [{"creditCardAutomaticEnabled": True}]
