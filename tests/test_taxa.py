"""
A taxa do Home In Work: a de lançamento (menor, por um tempo) e a mínima, que
cobre o custo fixo de cada pagamento no intermediador.
"""
from datetime import date, timedelta
from decimal import Decimal

from app import config, pagamentos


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


def test_taxa_padrao_e_3_5_sem_aviso_de_aumento():
    """Sem .env, a taxa é 3,5% e os termos não falam de taxa futura maior."""
    import importlib
    import os

    from app import config as cfg, textos_legais

    nomes = ("TAXA_PLATAFORMA_PERCENTUAL", "TAXA_LANCAMENTO_ATE")
    guardados = {n: os.environ.pop(n) for n in nomes if n in os.environ}
    try:
        novo = importlib.reload(cfg)
        assert novo.TAXA_PLATAFORMA_PERCENTUAL == Decimal("3.5")
        assert novo.TAXA_LANCAMENTO_ATE is None
    finally:
        os.environ.update(guardados)
        importlib.reload(cfg)
    termos = " ".join(textos_legais.REGRAS_DE_USO)
    assert "3,5%" in termos
    assert "5%" not in termos.replace("3,5%", "")
    assert "lançamento" not in termos
