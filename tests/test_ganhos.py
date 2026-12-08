"""
Aba "Ganhos" do profissional e a conta de recebimento, com o intermediador
SIMULADO (o do Asaas de verdade fica em test_asaas.py).

O caminho do dinheiro: pago -> "a receber" (retido) -> serviço confirmado ->
repassado à conta de recebimento do profissional ("recebido").
"""
import json
from datetime import date, timedelta
from decimal import Decimal

from app import models
from tests.conftest import SENHA_PADRAO, aceitar_e_pagar

CPF_VALIDO = "529.982.247-25"
CNPJ_VALIDO = "11.222.333/0001-81"


def ganhos(client, headers):
    resposta = client.get("/me/ganhos", headers=headers)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def dados_da_conta(**mudar):
    dados = {
        "cpf_cnpj": CPF_VALIDO, "data_nascimento": "1990-05-20", "renda_mensal": "3000.00",
        "cep": "50000-000", "endereco": "Rua das Flores", "numero": "123", "bairro": "Boa Vista",
        "senha": SENHA_PADRAO,
    }
    dados.update(mudar)
    return dados


def abrir_conta(client, headers, **mudar):
    return client.post("/me/conta-recebimento", headers=headers, json=dados_da_conta(**mudar))


# ---------- Valores ----------
def test_ganhos_vazio(client, prestador_logado):
    _, headers = prestador_logado
    dados = ganhos(client, headers)
    assert Decimal(dados["a_receber"]) == 0 and Decimal(dados["recebido_no_mes"]) == 0
    assert dados["repasses"] == [] and len(dados["meses"]) == 6
    # O simulado não exige conta de recebimento (dá para estudar sem cadastrar nada)
    assert dados["conta_recebimento"] == {"situacao": "nao_cadastrada", "exigida": False}


def test_pago_fica_a_receber(client, pedido, prestador_logado, cliente_logado):
    _, headers_prestador = prestador_logado
    aceitar_e_pagar(client, pedido["id"], headers_prestador, cliente_logado[1])
    dados = ganhos(client, headers_prestador)
    assert Decimal(dados["a_receber"]) == Decimal("114.00")  # já sem a taxa
    [repasse] = dados["repasses"]
    assert repasse["situacao"] == "a_receber" and repasse["recebido_em"] is None
    assert Decimal(repasse["valor"]) == Decimal("120.00") and Decimal(repasse["valor_taxa"]) == Decimal("6.00")


def test_concluido_vai_para_a_conta(client, pedido_concluido, prestador_logado, db):
    _, headers = prestador_logado
    dados = ganhos(client, headers)
    assert Decimal(dados["a_receber"]) == 0
    assert Decimal(dados["recebido_no_mes"]) == Decimal("114.00")
    assert Decimal(dados["meses"][-1]["ganhos"]) == Decimal("114.00")
    [repasse] = dados["repasses"]
    assert repasse["situacao"] == "recebido" and repasse["recebido_em"]
    assert repasse["servico"] == "Instalação de chuveiro"
    pagamento = db.query(models.Pagamento).one()
    assert pagamento.status == models.StatusPagamento.LIBERADO
    assert pagamento.repasse_status == models.StatusRepasse.FEITO
    assert pagamento.repasse_id_externo.startswith("sim_repasse_")


def test_cliente_nao_ve_ganhos_de_outro(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado  # a Ana não é prestadora deste pedido
    dados = ganhos(client, headers)
    assert dados["repasses"] == [] and Decimal(dados["recebido_no_mes"]) == 0


def test_ganhos_pede_login(client):
    assert client.get("/me/ganhos").status_code == 401


# ---------- Conta de recebimento ----------
def test_abrir_conta_confere_os_dados(client, prestador_logado):
    _, headers = prestador_logado
    assert abrir_conta(client, headers, senha="errada").status_code == 403
    assert abrir_conta(client, headers, cpf_cnpj="111.111.111-11").status_code == 422
    assert abrir_conta(client, headers, cep="123").status_code == 422
    assert abrir_conta(client, headers, renda_mensal="0").status_code == 422
    # Pessoa física: precisa da data de nascimento e ser maior de idade
    assert abrir_conta(client, headers, data_nascimento=None).status_code == 422
    menor = (date.today() - timedelta(days=365 * 16)).isoformat()
    assert abrir_conta(client, headers, data_nascimento=menor).status_code == 422
    # CNPJ: precisa do tipo da empresa
    assert abrir_conta(client, headers, cpf_cnpj=CNPJ_VALIDO, data_nascimento=None).status_code == 422
    assert ganhos(client, headers)["conta_recebimento"]["situacao"] == "nao_cadastrada"


def test_abrir_conta(client, prestador_logado, db):
    usuario, headers = prestador_logado
    resposta = abrir_conta(client, headers)
    assert resposta.status_code == 201, resposta.text
    assert resposta.json() == {"situacao": "aprovada", "exigida": False}
    assert abrir_conta(client, headers).status_code == 409  # uma por pessoa

    # O CPF, a renda e o endereço não ficam no nosso banco: vão só para o intermediador
    pessoa = db.get(models.Usuario, usuario["id"])
    guardado = json.dumps({k: str(v) for k, v in vars(pessoa).items()})
    assert "52998224725" not in guardado and "Boa Vista" not in guardado and "3000" not in guardado
    assert pessoa.asaas_wallet_id


def test_abrir_conta_com_cnpj(client, prestador_logado):
    _, headers = prestador_logado
    resposta = abrir_conta(client, headers, cpf_cnpj=CNPJ_VALIDO, data_nascimento=None, tipo_empresa="MEI")
    assert resposta.status_code == 201, resposta.text


# ---------- Privacidade ----------
def test_exportar_e_excluir_com_repasse(client, pedido_concluido, prestador_logado, db):
    _, headers = prestador_logado
    abrir_conta(client, headers)
    exportado = client.get("/me/exportar", headers=headers).json()
    assert exportado["conta_recebimento"]["situacao"] == "aprovada"
    assert len(exportado["repasses"]) == 1 and exportado["repasses"][0]["situacao"] == "recebido"

    # O dinheiro já chegou à conta dele: excluir a conta do app não atrapalha nada
    assert client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers).status_code == 204
    db.expire_all()
    assert db.query(models.Usuario).filter(models.Usuario.asaas_conta_id.is_not(None)).count() == 0
    # O registro financeiro do pagamento continua (obrigação fiscal)
    assert db.query(models.Pagamento).one().repasse_status == models.StatusRepasse.FEITO
