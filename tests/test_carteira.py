"""
Carteira do prestador: o dinheiro dos pedidos concluídos fica disponível e ele
saca por Pix. E a taxa zero do lançamento.
"""
from datetime import date, timedelta
from decimal import Decimal

from app import config, models, pagamentos
from tests.conftest import SENHA_PADRAO, aceitar_e_pagar

CPF_VALIDO = "529.982.247-25"


def carteira(client, headers):
    resposta = client.get("/me/carteira", headers=headers)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def salvar_pix(client, headers, tipo="cpf", chave=CPF_VALIDO, senha=SENHA_PADRAO):
    return client.put("/me/carteira/pix", headers=headers, json={"tipo": tipo, "chave": chave, "senha": senha})


def sacar(client, headers, valor):
    return client.post("/me/saques", headers=headers, json={"valor": str(valor)})


# ---------- Saldo ----------
def test_carteira_vazia(client, prestador_logado):
    _, headers = prestador_logado
    dados = carteira(client, headers)
    assert Decimal(dados["saldo_disponivel"]) == 0 and Decimal(dados["a_receber"]) == 0
    assert dados["pix"] is None and dados["saques"] == []


def test_dinheiro_retido_ainda_nao_saca(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)
    dados = carteira(client, headers_prestador)
    assert Decimal(dados["a_receber"]) == Decimal("114.00")
    assert Decimal(dados["saldo_disponivel"]) == 0


def test_pedido_concluido_entra_no_saldo(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado
    dados = carteira(client, headers)
    assert Decimal(dados["saldo_disponivel"]) == Decimal("114.00")  # já sem a taxa
    assert Decimal(dados["a_receber"]) == 0


# ---------- Chave Pix ----------
def test_salvar_pix_mascara_a_chave(client, prestador_logado):
    _, headers = prestador_logado
    resposta = salvar_pix(client, headers)
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["pix"] == {"tipo": "cpf", "chave_mascarada": "***.982.247-**"}
    assert "52998224725" not in resposta.text  # a chave inteira nunca volta


def test_pix_pede_a_senha_e_confere_a_chave(client, prestador_logado):
    _, headers = prestador_logado
    assert salvar_pix(client, headers, senha="errada").status_code == 403
    assert salvar_pix(client, headers, chave="529.982.247-24").status_code == 422  # dígito errado
    assert salvar_pix(client, headers, tipo="email", chave="sem-arroba").status_code == 422
    assert salvar_pix(client, headers, tipo="telefone", chave="(81) 99999-0000").status_code == 200
    assert salvar_pix(client, headers, tipo="aleatoria", chave="123").status_code == 422


def test_trocar_a_chave_avisa(client, prestador_logado, db):
    joao, headers = prestador_logado
    salvar_pix(client, headers)
    assert db.query(models.Notificacao).filter_by(tipo="pix_alterado").count() == 0  # primeira vez não avisa
    salvar_pix(client, headers, tipo="email", chave="Joao@Teste.com")
    aviso = db.query(models.Notificacao).filter_by(tipo="pix_alterado").one()
    assert aviso.usuario_id == joao["id"]
    assert carteira(client, headers)["pix"]["chave_mascarada"] == "j***@teste.com"


def test_remover_a_chave(client, prestador_logado):
    _, headers = prestador_logado
    salvar_pix(client, headers)
    assert client.delete("/me/carteira/pix", headers=headers).json()["pix"] is None


# ---------- Saque ----------
def test_sacar(client, pedido_concluido, prestador_logado, db):
    _, headers = prestador_logado
    salvar_pix(client, headers)
    resposta = sacar(client, headers, "100.00")
    assert resposta.status_code == 201, resposta.text
    dados = resposta.json()
    assert Decimal(dados["saldo_disponivel"]) == Decimal("14.00")
    assert Decimal(dados["total_sacado"]) == Decimal("100.00")
    saque = dados["saques"][0]
    assert saque["status"] == "pago" and saque["chave_mascarada"] == "***.982.247-**"
    # O aviso não leva o valor
    aviso = db.query(models.Notificacao).filter_by(tipo="saque_enviado").one()
    assert "100" not in aviso.texto


def test_saque_sem_pix_ou_sem_saldo(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado
    assert sacar(client, headers, "50.00").status_code == 409  # sem chave
    salvar_pix(client, headers)
    assert sacar(client, headers, "114.01").status_code == 409  # mais que o saldo
    assert sacar(client, headers, "0").status_code == 422
    assert sacar(client, headers, "10.001").status_code == 422  # centavo quebrado


def test_saque_minimo_mas_pode_sacar_tudo(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado
    salvar_pix(client, headers)
    assert sacar(client, headers, "5.00").status_code == 409  # abaixo do mínimo
    assert sacar(client, headers, "110.00").status_code == 201
    # Sobraram R$ 4,00: menos que o mínimo, mas é o saldo inteiro
    assert sacar(client, headers, "4.00").status_code == 201
    assert Decimal(carteira(client, headers)["saldo_disponivel"]) == 0


def test_saque_que_falhou_devolve_o_saldo(client, pedido_concluido, prestador_logado, db):
    joao, headers = prestador_logado
    salvar_pix(client, headers)
    sacar(client, headers, "100.00")
    saque = db.query(models.Saque).one()
    saque.status = models.StatusSaque.FALHOU
    db.commit()
    assert Decimal(carteira(client, headers)["saldo_disponivel"]) == Decimal("114.00")


def test_saque_em_andamento_bloqueia_outro(client, pedido_concluido, prestador_logado, monkeypatch):
    _, headers = prestador_logado
    salvar_pix(client, headers)
    # Intermediador "de verdade": o Pix ainda não caiu na hora
    monkeypatch.setattr(pagamentos.ProvedorSimulado, "transferir", lambda self, saque: (f"x{saque.id}", False))
    assert sacar(client, headers, "50.00").status_code == 201
    assert carteira(client, headers)["saques"][0]["status"] == "solicitado"
    assert sacar(client, headers, "50.00").status_code == 409
    assert salvar_pix(client, headers, tipo="email", chave="outro@teste.com").status_code == 409  # não troca no meio


def test_cliente_nao_ve_carteira_de_outro(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado  # a Ana não é prestadora deste pedido
    assert Decimal(carteira(client, headers)["saldo_disponivel"]) == 0


# ---------- Privacidade ----------
def test_nao_exclui_conta_com_dinheiro_na_carteira(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado
    resposta = client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers)
    assert resposta.status_code == 409 and "carteira" in resposta.json()["detail"]


def test_exportar_e_excluir_com_saque(client, pedido_concluido, prestador_logado, db):
    _, headers = prestador_logado
    salvar_pix(client, headers)
    sacar(client, headers, "114.00")
    exportado = client.get("/me/exportar", headers=headers).json()
    assert exportado["chave_pix"] == {"tipo": "cpf", "chave": "52998224725"}  # o dado é dela: vai inteiro
    assert len(exportado["saques"]) == 1

    assert client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers).status_code == 204
    db.expire_all()
    assert db.query(models.Saque).one().pix_chave == "[removido]"
    assert db.query(models.Usuario).filter(models.Usuario.pix_chave.is_not(None)).count() == 0


# ---------- Taxa de lançamento ----------
def test_taxa_menor_no_lancamento(client, servico, cliente_logado, monkeypatch):
    monkeypatch.setattr(config, "TAXA_LANCAMENTO_ATE", date.today() + timedelta(days=30))
    taxa = client.get("/pagamentos/taxa").json()
    assert Decimal(taxa["percentual"]) == Decimal("3.5")
    assert Decimal(taxa["minimo"]) == Decimal("2.50")
    assert taxa["lancamento_ate"] == str(date.today() + timedelta(days=30))
    assert Decimal(taxa["percentual_depois"]) == Decimal("5")

    _, headers = cliente_logado
    pedido = client.post("/pedidos", headers=headers, json={
        "servico_id": servico["id"], "data_desejada": (date.today() + timedelta(days=2)).isoformat() + "T10:00:00",
        "endereco": "Rua das Flores, 123",
    }).json()
    # 3,5% de R$ 120,00 = R$ 4,20
    assert Decimal(pedido["valor_taxa"]) == Decimal("4.20") and Decimal(pedido["valor_prestador"]) == Decimal("115.80")


def test_depois_do_lancamento_volta_a_taxa(client, monkeypatch):
    monkeypatch.setattr(config, "TAXA_LANCAMENTO_ATE", date.today() - timedelta(days=1))
    taxa = client.get("/pagamentos/taxa").json()
    assert Decimal(taxa["percentual"]) == Decimal("5") and taxa["lancamento_ate"] is None
    # no último dia ainda era a de lançamento
    assert pagamentos.taxa_atual(date.today() - timedelta(days=1)) == Decimal("3.5")


def test_taxa_minima_cobre_o_custo_do_pagamento():
    """
    A taxa mínima existe porque o intermediador cobra um valor FIXO por pagamento.
    Conferimos contra os preços normais do Asaas (Pix R$ 2,15; crédito à vista
    R$ 0,49 + 2,99%): com 3,5% e mínimo de R$ 2,50, nenhum valor dá prejuízo.
    """
    custo_credito = lambda preco: Decimal("0.49") + preco * Decimal("0.0299")  # noqa: E731
    for texto in ["30", "40", "60", "100", "120", "250", "1000"]:
        preco = Decimal(texto)
        _, taxa, _ = pagamentos.calcular_valores(preco, Decimal("3.5"))
        assert taxa >= Decimal("2.15") and taxa >= custo_credito(preco), texto
    # Serviço barato: vale o mínimo
    assert pagamentos.calcular_valores(Decimal("40.00"), Decimal("3.5"))[1:] == (Decimal("2.50"), Decimal("37.50"))
    # A taxa nunca passa do preço (o prestador nunca "deve" dinheiro)
    assert pagamentos.calcular_valores(Decimal("1.00"), Decimal("3.5"))[1:] == (Decimal("1.00"), Decimal("0.00"))
    # Taxa zero (se um dia for configurada) não cobra mínimo
    assert pagamentos.calcular_valores(Decimal("40.00"), Decimal("0"))[1] == 0
