"""
Testes do intermediador Asaas.

Nenhum teste fala com o Asaas de verdade: o "AsaasFalso" faz o papel dele
(um httpx.MockTransport responde no lugar da internet). Assim os testes rodam
sem chave, sem internet, e conferem EXATAMENTE o que a API mandaria ao Asaas.
"""
import json
from decimal import Decimal

import httpx
import pytest

from app import config, models, pagamentos
from tests.conftest import SENHA_PADRAO, mudar_status

CPF_VALIDO = "529.982.247-25"
TOKEN_WEBHOOK = "token-do-webhook-de-teste-com-32-caracteres"


class AsaasFalso:
    """Faz o papel do Asaas: guarda o que recebeu e responde como ele."""

    def __init__(self):
        self.chamadas = []  # (método, caminho, corpo)
        self.cobrancas = {}
        self.transferencias = {}
        self.contas = []
        self.situacao_da_transferencia = "PENDING"
        self.erro = {}  # caminho -> código HTTP para responder com erro
        self.sem_resposta = set()  # caminhos que "demoram demais"

    def __call__(self, request: httpx.Request) -> httpx.Response:
        caminho = request.url.path.removeprefix("/v3")
        corpo = json.loads(request.content) if request.content else None
        self.chamadas.append((request.method, caminho, corpo))
        assert request.headers["access_token"] == "chave-de-teste"
        if caminho in self.sem_resposta:
            raise httpx.ReadTimeout("demorou", request=request)
        if caminho in self.erro:
            return httpx.Response(self.erro[caminho], json={"errors": [{"code": "x", "description": "Recusado"}]})

        if request.method == "POST" and caminho == "/customers":
            return httpx.Response(200, json={"id": "cus_000001", "cpfCnpj": corpo["cpfCnpj"]})
        if request.method == "POST" and caminho == "/payments":
            numero = f"pay_{len(self.cobrancas) + 1}"
            self.cobrancas[numero] = {"id": numero, "status": "PENDING", "value": corpo["value"]}
            return httpx.Response(200, json={**self.cobrancas[numero], "invoiceUrl": f"https://sandbox.asaas.com/i/{numero}"})
        if caminho.startswith("/payments/"):
            numero = caminho.split("/")[2]
            if request.method == "GET":
                return httpx.Response(200, json=self.cobrancas[numero])
            if request.method == "DELETE":
                self.cobrancas[numero]["status"] = "DELETED"
                return httpx.Response(200, json={"deleted": True, "id": numero})
            if caminho.endswith("/refund"):
                self.cobrancas[numero]["status"] = "REFUNDED"
                return httpx.Response(200, json=self.cobrancas[numero])
        if request.method == "POST" and caminho == "/accounts":
            numero = len(self.contas) + 1
            self.contas.append(corpo)
            # Igual ao Asaas: devolve também uma chave de API da subconta (que a API descarta)
            return httpx.Response(200, json={"id": f"acc_{numero}", "walletId": f"wal_{numero}",
                                             "accessToken": "chave-secreta-da-subconta"})
        if request.method == "POST" and caminho == "/transfers":
            numero = f"tra_{len(self.transferencias) + 1}"
            self.transferencias[numero] = {"id": numero, "status": self.situacao_da_transferencia, "value": corpo["value"]}
            return httpx.Response(200, json=self.transferencias[numero])
        if request.method == "PUT" and caminho == "/anticipations/configurations":
            return httpx.Response(200, json=corpo)
        if request.method == "GET" and caminho.startswith("/transfers/"):
            return httpx.Response(200, json=self.transferencias[caminho.split("/")[2]])
        return httpx.Response(404, json={"errors": [{"code": "not_found", "description": "Não existe"}]})

    def feitas(self, metodo, caminho):
        return [corpo for m, c, corpo in self.chamadas if m == metodo and c == caminho]


def ligar_asaas(monkeypatch) -> AsaasFalso:
    falso = AsaasFalso()
    monkeypatch.setattr(config, "PROVEDOR_PAGAMENTO", "asaas")
    monkeypatch.setattr(config, "ASAAS_API_KEY", "chave-de-teste")
    monkeypatch.setattr(config, "ASAAS_WEBHOOK_TOKEN", TOKEN_WEBHOOK)
    monkeypatch.setattr(pagamentos.PROVEDORES["asaas"], "transporte", httpx.MockTransport(falso))
    return falso


@pytest.fixture
def asaas(monkeypatch):
    return ligar_asaas(monkeypatch)


@pytest.fixture
def aceito(client, pedido, prestador_logado, db):
    """Pedido aceito por um profissional que JÁ tem conta de recebimento no Asaas."""
    usuario, headers = prestador_logado
    db.get(models.Usuario, usuario["id"]).asaas_wallet_id = "wal_do_joao"
    db.commit()
    assert mudar_status(client, pedido["id"], "aceito", headers).status_code == 200
    return pedido


def pedir_link(client, pedido_id, headers, cpf=None):
    return client.post(f"/pedidos/{pedido_id}/pagamento", headers=headers, json={"cpf": cpf} if cpf else None)


def webhook(client, evento, dados, token=TOKEN_WEBHOOK):
    chave = "payment" if evento.startswith("PAYMENT_") else "transfer"
    return client.post(
        "/pagamentos/webhook/asaas",
        content=json.dumps({"id": "evt_1", "event": evento, chave: dados}).encode(),
        headers={"asaas-access-token": token},
    )


def status_do_pagamento(client, pedido_id, headers):
    return client.get(f"/pedidos/{pedido_id}", headers=headers).json()["pagamento"]["status"]


def pagar_pelo_asaas(client, pedido_id, headers, asaas):
    assert pedir_link(client, pedido_id, headers, CPF_VALIDO).status_code == 200
    numero = next(iter(asaas.cobrancas))
    asaas.cobrancas[numero]["status"] = "RECEIVED"  # o dinheiro caiu na conta
    assert webhook(client, "PAYMENT_RECEIVED", {"id": numero, "value": 120.0, "status": "RECEIVED"}).status_code == 200
    return numero


# ---------- Cobrar ----------
def test_primeiro_pagamento_pede_o_cpf(client, aceito, cliente_logado, asaas):
    _, headers = cliente_logado
    resposta = pedir_link(client, aceito["id"], headers)
    assert resposta.status_code == 428  # o app entende e pede o CPF
    assert "CPF" in resposta.json()["detail"]
    assert pedir_link(client, aceito["id"], headers, "111.111.111-11").status_code == 422
    assert asaas.chamadas == []  # nada foi mandado ao Asaas


def test_cobranca_criada_no_asaas(client, aceito, cliente_logado, asaas, db):
    usuario, headers = cliente_logado
    resposta = pedir_link(client, aceito["id"], headers, CPF_VALIDO)
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["link_pagamento"] == "https://sandbox.asaas.com/i/pay_1"

    [cliente_asaas] = asaas.feitas("POST", "/customers")
    assert cliente_asaas["cpfCnpj"] == "52998224725"
    assert cliente_asaas["notificationDisabled"] is True  # quem avisa é o app
    assert "email" not in cliente_asaas and "mobilePhone" not in cliente_asaas  # só o necessário (LGPD)

    [cobranca] = asaas.feitas("POST", "/payments")
    assert cobranca["value"] == 120.0  # o valor vem do pedido, nunca do app
    assert cobranca["billingType"] == "BOLETO"  # boleto com QR Code Pix (sem cartão no piloto)
    assert cobranca["customer"] == "cus_000001"
    assert "Ana" not in cobranca["description"]  # descrição sem dados pessoais

    # Guardamos só o número do cliente no Asaas: o CPF não fica no nosso banco
    pessoa = db.get(models.Usuario, usuario["id"])
    assert pessoa.asaas_cliente_id == "cus_000001"
    assert "52998224725" not in json.dumps({k: str(v) for k, v in vars(pessoa).items()})


def test_pedir_de_novo_devolve_a_mesma_cobranca(client, aceito, cliente_logado, asaas):
    _, headers = cliente_logado
    primeiro = pedir_link(client, aceito["id"], headers, CPF_VALIDO).json()["link_pagamento"]
    # Na segunda vez nem precisa de CPF: a cobrança já existe
    assert pedir_link(client, aceito["id"], headers).json()["link_pagamento"] == primeiro
    assert len(asaas.feitas("POST", "/payments")) == 1  # nunca cobra duas vezes
    assert len(asaas.feitas("POST", "/customers")) == 1


def test_cliente_ja_cadastrado_no_asaas_nao_precisa_de_cpf(client, aceito, cliente_logado, asaas, db):
    usuario, headers = cliente_logado
    db.get(models.Usuario, usuario["id"]).asaas_cliente_id = "cus_antigo"
    db.commit()
    assert pedir_link(client, aceito["id"], headers).status_code == 200
    assert asaas.feitas("POST", "/customers") == []
    assert asaas.feitas("POST", "/payments")[0]["customer"] == "cus_antigo"


def test_asaas_recusou_a_cobranca(client, aceito, cliente_logado, asaas):
    _, headers = cliente_logado
    asaas.erro["/payments"] = 400
    resposta = pedir_link(client, aceito["id"], headers, CPF_VALIDO)
    assert resposta.status_code == 502
    assert "Recusado" in resposta.json()["detail"]
    assert client.get(f"/pedidos/{aceito['id']}", headers=headers).json()["pagamento"] is None


def test_sem_chave_do_asaas_configurada(client, aceito, cliente_logado, asaas, monkeypatch):
    monkeypatch.setattr(config, "ASAAS_API_KEY", "")
    _, headers = cliente_logado
    resposta = pedir_link(client, aceito["id"], headers, CPF_VALIDO)
    assert resposta.status_code == 502
    assert "ASAAS_API_KEY" in resposta.json()["detail"]


# ---------- Aviso (webhook) ----------
def test_aviso_do_asaas_confirma_o_pagamento(client, aceito, cliente_logado, prestador_logado, asaas):
    _, headers = cliente_logado
    pagar_pelo_asaas(client, aceito["id"], headers, asaas)
    pedido = client.get(f"/pedidos/{aceito['id']}", headers=headers).json()
    assert pedido["pagamento"]["status"] == "retido"
    assert pedido["codigo_inicio"]  # agora o código de início aparece para o cliente


def test_aviso_sem_o_token_certo_e_recusado(client, aceito, cliente_logado, asaas):
    _, headers = cliente_logado
    pedir_link(client, aceito["id"], headers, CPF_VALIDO)
    dados = {"id": "pay_1", "value": 120.0}
    assert webhook(client, "PAYMENT_RECEIVED", dados, token="chute").status_code == 400
    assert webhook(client, "PAYMENT_RECEIVED", dados, token="").status_code == 400
    assert status_do_pagamento(client, aceito["id"], headers) == "aguardando"


def test_aviso_com_valor_diferente_e_recusado(client, aceito, cliente_logado, asaas):
    _, headers = cliente_logado
    pedir_link(client, aceito["id"], headers, CPF_VALIDO)
    assert webhook(client, "PAYMENT_RECEIVED", {"id": "pay_1", "value": 1.0}).status_code == 400
    assert status_do_pagamento(client, aceito["id"], headers) == "aguardando"


def test_aviso_repetido_nao_muda_nada(client, aceito, cliente_logado, asaas):
    _, headers = cliente_logado
    numero = pagar_pelo_asaas(client, aceito["id"], headers, asaas)
    assert webhook(client, "PAYMENT_CONFIRMED", {"id": numero, "value": 120.0}).status_code == 200
    assert status_do_pagamento(client, aceito["id"], headers) == "retido"


def test_outros_avisos_so_sao_recebidos(client, aceito, cliente_logado, asaas):
    _, headers = cliente_logado
    pedir_link(client, aceito["id"], headers, CPF_VALIDO)
    assert webhook(client, "PAYMENT_OVERDUE", {"id": "pay_1", "value": 120.0}).status_code == 200
    assert status_do_pagamento(client, aceito["id"], headers) == "aguardando"


def test_webhook_do_simulado_nao_vale_com_asaas_ligado(client, asaas):
    assert client.post("/pagamentos/webhook/simulado", content=b"{}").status_code == 404


# ---------- Consultar (sem webhook) ----------
def test_verificar_pergunta_ao_asaas(client, aceito, cliente_logado, prestador_logado, asaas):
    _, headers = cliente_logado
    pedir_link(client, aceito["id"], headers, CPF_VALIDO)
    url = f"/pedidos/{aceito['id']}/pagamento/verificar"
    # Ainda não pagou: continua aguardando
    assert client.post(url, headers=headers).json()["pagamento"]["status"] == "aguardando"
    # Pagou lá no Asaas: a consulta descobre
    asaas.cobrancas["pay_1"]["status"] = "RECEIVED"
    assert client.post(url, headers=headers).json()["pagamento"]["status"] == "retido"
    assert client.post(url, headers=prestador_logado[1]).status_code == 403  # só o cliente


def test_verificar_confere_o_valor(client, aceito, cliente_logado, asaas):
    _, headers = cliente_logado
    pedir_link(client, aceito["id"], headers, CPF_VALIDO)
    asaas.cobrancas["pay_1"].update(status="RECEIVED", value=1.0)
    resposta = client.post(f"/pedidos/{aceito['id']}/pagamento/verificar", headers=headers)
    assert resposta.status_code == 409
    assert status_do_pagamento(client, aceito["id"], headers) == "aguardando"


# ---------- Cancelar e devolver ----------
def test_cancelar_antes_de_pagar_apaga_a_cobranca(client, aceito, cliente_logado, asaas):
    _, headers = cliente_logado
    pedir_link(client, aceito["id"], headers, CPF_VALIDO)
    mudar_status(client, aceito["id"], "cancelado", headers)
    assert asaas.cobrancas["pay_1"]["status"] == "DELETED"
    assert status_do_pagamento(client, aceito["id"], headers) == "cancelado"


def test_cancelar_depois_de_pagar_estorna_no_asaas(client, aceito, cliente_logado, asaas):
    _, headers = cliente_logado
    numero = pagar_pelo_asaas(client, aceito["id"], headers, asaas)
    mudar_status(client, aceito["id"], "cancelado", headers)
    assert asaas.cobrancas[numero]["status"] == "REFUNDED"
    assert status_do_pagamento(client, aceito["id"], headers) == "devolvido"


def test_estorno_que_falhou_e_tentado_de_novo(client, aceito, cliente_logado, asaas, db):
    _, headers = cliente_logado
    numero = pagar_pelo_asaas(client, aceito["id"], headers, asaas)
    asaas.erro[f"/payments/{numero}/refund"] = 500
    assert mudar_status(client, aceito["id"], "cancelado", headers).status_code == 200
    # O Asaas falhou: o dinheiro continua guardado (nada some no caminho)
    assert status_do_pagamento(client, aceito["id"], headers) == "retido"
    del asaas.erro[f"/payments/{numero}/refund"]
    pagamentos.sincronizar_pagamentos(db)
    assert status_do_pagamento(client, aceito["id"], headers) == "devolvido"


# ---------- Conta de recebimento (subconta) ----------
DADOS_CONTA = {
    "cpf_cnpj": CPF_VALIDO, "data_nascimento": "1990-05-20", "renda_mensal": "3000.00",
    "cep": "50000-000", "endereco": "Rua das Flores", "numero": "123", "complemento": "Apto 2",
    "bairro": "Boa Vista", "senha": SENHA_PADRAO,
}


def test_abrir_conta_de_recebimento_no_asaas(client, prestador_logado, asaas, db):
    usuario, headers = prestador_logado
    resposta = client.post("/me/conta-recebimento", headers=headers, json=DADOS_CONTA)
    assert resposta.status_code == 201, resposta.text
    assert resposta.json() == {"situacao": "em_analise", "exigida": True}  # o Asaas confere os documentos

    [conta] = asaas.feitas("POST", "/accounts")
    assert conta["cpfCnpj"] == "52998224725" and conta["birthDate"] == "1990-05-20"
    assert conta["postalCode"] == "50000000" and conta["incomeValue"] == 3000.0
    assert conta["email"] == "joao@teste.com" and conta["name"] == usuario["nome"]
    assert conta["complement"] == "Apto 2" and "companyType" not in conta

    pessoa = db.get(models.Usuario, usuario["id"])
    assert (pessoa.asaas_conta_id, pessoa.asaas_wallet_id) == ("acc_1", "wal_1")
    # A chave de API da subconta NUNCA é guardada (a API não precisa dela)
    guardado = json.dumps({k: str(v) for k, v in vars(pessoa).items()})
    assert "chave-secreta-da-subconta" not in guardado and "52998224725" not in guardado


def test_asaas_recusou_a_conta(client, prestador_logado, asaas, db):
    usuario, headers = prestador_logado
    asaas.erro["/accounts"] = 400
    resposta = client.post("/me/conta-recebimento", headers=headers, json=DADOS_CONTA)
    assert resposta.status_code == 502 and "Recusado" in resposta.json()["detail"]
    assert db.get(models.Usuario, usuario["id"]).asaas_conta_id is None


def test_analise_da_conta_chega_por_aviso(client, prestador_logado, asaas, db):
    _, headers = prestador_logado
    client.post("/me/conta-recebimento", headers=headers, json=DADOS_CONTA)
    corpo = {"id": "evt_9", "event": "ACCOUNT_STATUS_GENERAL_APPROVAL_APPROVED", "account": {"id": "acc_1"}}
    resposta = client.post("/pagamentos/webhook/asaas", content=json.dumps(corpo).encode(),
                           headers={"asaas-access-token": TOKEN_WEBHOOK})
    assert resposta.status_code == 200
    assert client.get("/me/ganhos", headers=headers).json()["conta_recebimento"]["situacao"] == "aprovada"
    assert db.query(models.Notificacao).filter(models.Notificacao.titulo.contains("aprovada")).count() == 1
    corpo["event"] = "ACCOUNT_STATUS_GENERAL_APPROVAL_REJECTED"
    client.post("/pagamentos/webhook/asaas", content=json.dumps(corpo).encode(),
                headers={"asaas-access-token": TOKEN_WEBHOOK})
    assert client.get("/me/ganhos", headers=headers).json()["conta_recebimento"]["situacao"] == "recusada"


def test_sem_conta_de_recebimento_nao_aceita_nem_orca(client, pedido, prestador_logado, asaas):
    _, headers = prestador_logado
    resposta = mudar_status(client, pedido["id"], "aceito", headers)
    assert resposta.status_code == 409 and "conta de recebimento" in resposta.json()["detail"]
    orcamento = client.post(f"/pedidos/{pedido['id']}/orcamento", headers=headers,
                            json={"valor": "150.00", "descricao": "Troca da resistência e da fiação"})
    assert orcamento.status_code == 409
    assert mudar_status(client, pedido["id"], "recusado", headers).status_code == 200  # recusar continua livre


def test_pedido_aceito_antes_do_asaas_nao_cobra_sem_conta(client, pedido, prestador_logado, cliente_logado,
                                                          monkeypatch):
    mudar_status(client, pedido["id"], "aceito", prestador_logado[1])  # ainda no simulado
    asaas = ligar_asaas(monkeypatch)
    resposta = pedir_link(client, pedido["id"], cliente_logado[1], CPF_VALIDO)
    assert resposta.status_code == 409 and "ativando a conta" in resposta.json()["detail"]
    assert asaas.chamadas == []


# ---------- Repasse: a parte do profissional vai para a conta dele ----------
def concluir(client, pedido_id, headers_prestador, headers_cliente):
    """Já pago: o prestador inicia com o código, diz "terminei" e o cliente confirma."""
    codigo = client.get(f"/pedidos/{pedido_id}", headers=headers_cliente).json()["codigo_inicio"]
    assert client.post(f"/pedidos/{pedido_id}/iniciar", json={"codigo": codigo},
                       headers=headers_prestador).status_code == 200
    mudar_status(client, pedido_id, "aguardando_confirmacao", headers_prestador)
    assert mudar_status(client, pedido_id, "concluido", headers_cliente).status_code == 200


def pagamento_do(db, pedido_id) -> models.Pagamento:
    db.expire_all()
    return db.query(models.Pagamento).filter_by(pedido_id=pedido_id).one()


def test_conclusao_repassa_para_a_conta_do_profissional(client, aceito, cliente_logado, prestador_logado,
                                                         asaas, db):
    _, h_cliente = cliente_logado
    _, h_prestador = prestador_logado
    pagar_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    assert asaas.feitas("POST", "/transfers") == []  # pago, mas ainda guardado
    concluir(client, aceito["id"], h_prestador, h_cliente)

    [repasse] = asaas.feitas("POST", "/transfers")
    assert repasse["value"] == 114.0  # o preço menos a taxa, calculado aqui
    assert repasse["walletId"] == "wal_do_joao"  # para a conta DELE, nunca uma chave digitada
    assert repasse["externalReference"] == f"repasse-pedido-{aceito['id']}"
    pagamento = pagamento_do(db, aceito["id"])
    assert pagamento.status == models.StatusPagamento.LIBERADO
    assert pagamento.repasse_status == models.StatusRepasse.ENVIANDO

    # Abrir os Ganhos pergunta ao Asaas: a transferência caiu
    assert client.get("/me/ganhos", headers=h_prestador).json()["repasses"][0]["situacao"] == "enviando"
    asaas.transferencias["tra_1"]["status"] = "DONE"
    dados = client.get("/me/ganhos", headers=h_prestador).json()
    assert dados["repasses"][0]["situacao"] == "recebido"
    assert Decimal(dados["recebido_no_mes"]) == Decimal("114.00")


def test_aviso_de_transferencia_feita(client, aceito, cliente_logado, prestador_logado, asaas, db):
    _, h_cliente = cliente_logado
    pagar_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    concluir(client, aceito["id"], prestador_logado[1], h_cliente)
    assert webhook(client, "TRANSFER_DONE", {"id": "tra_1", "status": "DONE"}).status_code == 200
    assert webhook(client, "TRANSFER_DONE", {"id": "tra_1", "status": "DONE"}).status_code == 200  # repetido
    assert pagamento_do(db, aceito["id"]).repasse_status == models.StatusRepasse.FEITO
    assert webhook(client, "TRANSFER_DONE", {"id": "tra_inventada", "status": "DONE"}).status_code == 400


def test_repasse_recusado_fica_retido_e_tenta_de_novo(client, aceito, cliente_logado, prestador_logado, asaas, db):
    _, h_cliente = cliente_logado
    pagar_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    asaas.erro["/transfers"] = 400
    concluir(client, aceito["id"], prestador_logado[1], h_cliente)
    # Nada foi enviado: o dinheiro continua guardado (nada some no caminho)
    assert pagamento_do(db, aceito["id"]).status == models.StatusPagamento.RETIDO
    del asaas.erro["/transfers"]
    pagamentos.sincronizar_pagamentos(db)
    pagamento = pagamento_do(db, aceito["id"])
    assert pagamento.status == models.StatusPagamento.LIBERADO
    assert pagamento.repasse_status == models.StatusRepasse.ENVIANDO


def test_transferencia_que_voltou_e_mandada_de_novo(client, aceito, cliente_logado, prestador_logado, asaas, db):
    _, h_cliente = cliente_logado
    pagar_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    concluir(client, aceito["id"], prestador_logado[1], h_cliente)
    webhook(client, "TRANSFER_FAILED", {"id": "tra_1", "status": "FAILED", "failReason": "Conta bloqueada"})
    pagamento = pagamento_do(db, aceito["id"])
    assert pagamento.repasse_status == models.StatusRepasse.FALHOU
    assert pagamento.repasse_motivo == "Conta bloqueada"
    pagamentos.sincronizar_pagamentos(db)  # a próxima sincronização manda de novo
    assert len(asaas.feitas("POST", "/transfers")) == 2
    assert pagamento_do(db, aceito["id"]).repasse_status == models.StatusRepasse.ENVIANDO


def test_repasse_sem_resposta_nao_e_repetido(client, aceito, cliente_logado, prestador_logado, asaas, db):
    _, h_cliente = cliente_logado
    pagar_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    asaas.sem_resposta.add("/transfers")
    concluir(client, aceito["id"], prestador_logado[1], h_cliente)
    # Não sabemos se o dinheiro saiu: fica "a conferir" e NÃO tentamos de novo
    # sozinhos (senão o profissional poderia receber duas vezes)
    pagamento = pagamento_do(db, aceito["id"])
    assert pagamento.status == models.StatusPagamento.LIBERADO
    assert pagamento.repasse_status == models.StatusRepasse.VERIFICAR
    asaas.sem_resposta.clear()
    pagamentos.sincronizar_pagamentos(db)
    assert len(asaas.feitas("POST", "/transfers")) == 1
    dados = client.get("/me/ganhos", headers=prestador_logado[1]).json()
    assert dados["repasses"][0]["situacao"] == "verificar"


def test_nao_exclui_conta_com_repasse_a_caminho(client, aceito, cliente_logado, prestador_logado, asaas):
    _, h_cliente = cliente_logado
    _, h_prestador = prestador_logado
    pagar_pelo_asaas(client, aceito["id"], h_cliente, asaas)
    concluir(client, aceito["id"], h_prestador, h_cliente)
    resposta = client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=h_prestador)
    assert resposta.status_code == 409 and "a caminho" in resposta.json()["detail"]
    webhook(client, "TRANSFER_DONE", {"id": "tra_1", "status": "DONE"})
    assert client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=h_prestador).status_code == 204


def test_cobranca_nao_oferece_cartao(client, aceito, cliente_logado, asaas):
    """Piloto: boleto com QR Code Pix (o cartão só cairia ~32 dias depois)."""
    assert pedir_link(client, aceito["id"], cliente_logado[1], CPF_VALIDO).status_code == 200
    [cobranca] = asaas.feitas("POST", "/payments")
    assert cobranca["billingType"] == "BOLETO"


def test_repasse_espera_o_dinheiro_do_cartao_cair(client, aceito, cliente_logado, prestador_logado, asaas, db):
    """
    Cartão aprovado (CONFIRMED) ainda não é dinheiro na conta. Repassar agora
    usaria o saldo de OUTROS pedidos: o repasse espera, e o pagamento fica guardado.
    """
    _, h_cliente = cliente_logado
    assert pedir_link(client, aceito["id"], h_cliente, CPF_VALIDO).status_code == 200
    numero = next(iter(asaas.cobrancas))
    asaas.cobrancas[numero]["status"] = "CONFIRMED"
    assert webhook(client, "PAYMENT_CONFIRMED", {"id": numero, "value": 120.0, "status": "CONFIRMED"}).status_code == 200
    concluir(client, aceito["id"], prestador_logado[1], h_cliente)
    assert asaas.feitas("POST", "/transfers") == []
    assert pagamento_do(db, aceito["id"]).status == models.StatusPagamento.RETIDO

    asaas.cobrancas[numero]["status"] = "RECEIVED"  # 32 dias depois, o dinheiro caiu
    pagamentos.sincronizar_pagamentos(db)
    assert len(asaas.feitas("POST", "/transfers")) == 1
    assert pagamento_do(db, aceito["id"]).status == models.StatusPagamento.LIBERADO


def test_producao_recusa_forma_de_pagamento_invalida(monkeypatch):
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    monkeypatch.setattr(config, "PROVEDOR_PAGAMENTO", "asaas")
    monkeypatch.setattr(config, "ASAAS_FORMA_DE_PAGAMENTO", "CARTAO")
    assert any("ASAAS_FORMA_DE_PAGAMENTO" in p for p in config.problemas_de_producao())


# ---------- Produção ----------
def test_producao_recusa_asaas_sem_configurar(monkeypatch):
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    monkeypatch.setattr(config, "PROVEDOR_PAGAMENTO", "asaas")
    monkeypatch.setattr(config, "ASAAS_API_KEY", "")
    monkeypatch.setattr(config, "ASAAS_AMBIENTE", "sandbox")
    monkeypatch.setattr(config, "ASAAS_WEBHOOK_TOKEN", "")
    problemas = " ".join(config.problemas_de_producao())
    assert "ASAAS_API_KEY" in problemas and "sandbox" in problemas and "ASAAS_WEBHOOK_TOKEN" in problemas
