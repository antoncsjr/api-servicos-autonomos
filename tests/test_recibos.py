"""Recibo do serviço (GET /pedidos/{id}/recibo), para o Imposto de Renda do autônomo."""
from datetime import datetime
from decimal import Decimal

from app import recibos
from tests.conftest import aceitar_e_pagar


def recibo(client, pedido_id, headers):
    return client.get(f"/pedidos/{pedido_id}/recibo", headers=headers)


def test_cliente_recebe_o_recibo_sem_a_taxa(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado
    resposta = recibo(client, pedido_concluido["id"], headers)
    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/html")
    html = resposta.text
    assert "Recibo de serviço" in html
    assert "Instalação de chuveiro" in html and "Elétrica" in html
    assert "R$ 120,00" in html
    assert f"HIW-{datetime.now().year}-{pedido_concluido['id']:06d}" in html
    # A taxa é um acerto entre o profissional e a plataforma: o cliente não vê
    assert "Taxa da plataforma" not in html and "R$ 114,00" not in html


def test_profissional_ve_o_quadro_de_controle(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado
    html = recibo(client, pedido_concluido["id"], headers).text
    assert "Para o seu controle" in html
    assert "Taxa da plataforma (5%)" in html and "- R$ 6,00" in html
    assert "R$ 114,00" in html


def test_recibo_nao_mostra_endereco_nem_telefone(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado
    html = recibo(client, pedido_concluido["id"], headers).text
    assert "Rua das Flores" not in html


def test_recibo_nao_fica_em_cache_e_bloqueia_scripts(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado
    resposta = recibo(client, pedido_concluido["id"], headers)
    assert resposta.headers["cache-control"] == "private, no-store"
    assert "default-src 'none'" in resposta.headers["content-security-policy"]


def test_antes_de_concluir_ainda_nao_tem_recibo(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, headers_cliente)  # pago, mas não concluído
    resposta = recibo(client, pedido["id"], headers_cliente)
    assert resposta.status_code == 409
    assert client.get(f"/pedidos/{pedido['id']}", headers=headers_cliente).json()["recibo_disponivel"] is False


def test_pedido_concluido_avisa_que_o_recibo_esta_pronto(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado
    assert client.get(f"/pedidos/{pedido_concluido['id']}", headers=headers).json()["recibo_disponivel"] is True


def test_quem_nao_participa_nao_ve_o_recibo(client, pedido_concluido, criar_usuario, login):
    criar_usuario("curioso", email="curioso@teste.com")
    resposta = recibo(client, pedido_concluido["id"], login("curioso@teste.com"))
    assert resposta.status_code == 404


def test_recibo_pede_login(client, pedido_concluido):
    assert client.get(f"/pedidos/{pedido_concluido['id']}/recibo").status_code == 401


def test_nome_com_html_nao_vira_codigo(client, pedido_concluido, cliente_logado, db):
    from app import models
    pedido = db.get(models.Pedido, pedido_concluido["id"])
    pedido.cliente.nome = "<script>alert(1)</script>"
    db.commit()
    html = recibo(client, pedido_concluido["id"], cliente_logado[1]).text
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_reais_no_formato_brasileiro():
    assert recibos.reais(Decimal("1234.5")) == "R$ 1.234,50"
    assert recibos.reais(Decimal("0")) == "R$ 0,00"
    assert recibos.reais(Decimal("1000000")) == "R$ 1.000.000,00"


def test_porcentagem_sem_zeros_sobrando():
    assert recibos.porcentagem(Decimal("5.00")) == "5%"
    assert recibos.porcentagem(Decimal("7.50")) == "7,5%"
    assert recibos.porcentagem(Decimal("10")) == "10%"


def test_recibo_tem_a_logo_e_o_nome_do_app(client, pedido_concluido, cliente_logado):
    html = recibo(client, pedido_concluido["id"], cliente_logado[1]).text
    # A logo vai embutida (o PDF é gerado no celular, sem acesso a links da API)
    assert 'class="doc-marca"' in html and "data:image/png;base64," in html
    assert 'home <span class="in">in</span> work' in html
