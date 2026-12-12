"""
Regras do dinheiro do Home In Work.

POR QUE NÃO TEM COMO BURLAR
1. O VALOR é calculado aqui no servidor, a partir do preço congelado no pedido.
   O app nunca manda "quanto custa": se mandasse, alguém poderia mandar R$ 0,01.
2. "PAGO" só quem diz é o intermediador de pagamento, por um aviso (webhook)
   ASSINADO com um segredo que só ele e a API conhecem. O app do cliente não
   tem nenhuma rota para dizer "já paguei".
3. O aviso precisa bater com o valor cobrado. Aviso de R$ 1,00 para uma
   cobrança de R$ 120,00 é recusado.
4. O mesmo aviso chegando duas vezes (acontece de verdade!) não muda nada na
   segunda vez: "idempotente".
5. O dinheiro fica RETIDO. Ninguém aperta "liberar": a API libera sozinha
   quando o pedido é concluído (pelo cliente ou pelo prazo de 48h) e devolve
   sozinha quando o pedido é cancelado.
7. Ao liberar, a parte do profissional vai para a conta de recebimento DELE
   (no Asaas, uma subconta em nome dele). O valor sai do pagamento guardado
   aqui no servidor, nunca de um número que o app mande.
6. O código de início só aparece para o cliente DEPOIS do pagamento: o
   prestador nunca sai de casa para um serviço que não foi pago.

DOIS INTERMEDIADORES
- ProvedorSimulado: de mentira, para estudar e para os testes automáticos.
- ProvedorAsaas: o Asaas de verdade (sandbox ou produção, veja app/config.py).
Os dois têm os mesmos métodos; PROVEDOR_PAGAMENTO escolhe qual vale. O resto do
sistema (pedidos, ganhos) não sabe qual está sendo usado.

ONDE O DINHEIRO FICA
1. O cliente paga a cobrança, criada pela conta do Home In Work no Asaas.
2. Enquanto o serviço não é confirmado, o valor fica RETIDO nessa conta
   (assim dá para devolver ao cliente se o pedido for cancelado ou contestado).
3. Serviço confirmado: a API transfere a parte do profissional (sem a taxa)
   para a conta de recebimento dele no Asaas (transferência entre contas Asaas,
   pelo walletId). É o "repasse". A taxa fica na conta do Home In Work.
4. O profissional vê o saldo e manda para o banco dele pelo próprio Asaas.
   O app não tem carteira, saque nem chave Pix: o dinheiro não fica com a gente.

Por que não o "split" do Asaas na hora do pagamento? O split paga o profissional
assim que o cliente paga, ANTES do serviço. A custódia do Asaas (Conta Escrow)
só segura o dinheiro quando quem emite a cobrança é a própria subconta, e por
no máximo 45 dias. O repasse na conclusão protege o cliente em qualquer prazo.
"""
import hashlib
import hmac
import json
import logging
import secrets
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

import httpx

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, models, notificacoes
from app.security import agora_utc

CENTAVOS = Decimal("0.01")
log = logging.getLogger(__name__)


def taxa_atual(hoje: date | None = None) -> Decimal:
    """
    A porcentagem que vale HOJE: a de lançamento (até config.TAXA_LANCAMENTO_ATE),
    depois a taxa normal.
    """
    if em_lancamento(hoje):
        return config.TAXA_LANCAMENTO_PERCENTUAL
    return config.TAXA_PLATAFORMA_PERCENTUAL


def em_lancamento(hoje: date | None = None) -> bool:
    hoje = hoje or date.today()
    return config.TAXA_LANCAMENTO_ATE is not None and hoje <= config.TAXA_LANCAMENTO_ATE


def calcular_valores(preco: Decimal, percentual: Decimal | None = None) -> tuple[Decimal, Decimal, Decimal]:
    """
    preço -> (percentual, taxa, quanto o prestador recebe)
    Ex.: 120,00 com 5% -> (5, 6,00, 114,00)
    A taxa nunca fica abaixo de config.TAXA_MINIMA (ex.: R$ 40 com 3,5% -> R$ 2,50),
    nem acima do próprio preço.

    Decimal e não float: 0.1 + 0.2 em float dá 0.30000000000000004. Com
    dinheiro, centavo errado é reclamação (e problema com a Receita).
    ROUND_HALF_UP = o arredondamento "da escola": 0,005 vira 0,01.
    """
    if percentual is None:
        percentual = taxa_atual()
    taxa = (preco * percentual / 100).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
    if percentual > 0:
        taxa = min(max(taxa, config.TAXA_MINIMA), preco)
    return percentual, taxa, preco - taxa


# ---------------------------------------------------------------------------
# Avisos (webhooks) e erros, iguais para todos os intermediadores
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Cartão: a taxa do cartão é paga pelo cliente
# ---------------------------------------------------------------------------
def taxa_do_cartao(preco: Decimal) -> Decimal:
    """
    Quanto o cliente paga A MAIS no cartão, para cobrir o custo do intermediador.

    O Asaas cobra a porcentagem do cartão (+ a da antecipação) sobre o TOTAL
    cobrado, mais um valor fixo. Então o total T precisa ser tal que
        T - (T x porcentagens + fixo) = preço
    ou seja: T = (preço + fixo) / (1 - porcentagens). Arredondamos PARA CIMA
    (nunca falta um centavo). Ex.: R$ 80 -> total R$ 84,05 -> taxa R$ 4,05.
    O 3,5% do Home In Work NÃO entra aqui: ele é só sobre o preço do serviço.
    """
    porcentagens = (config.CARTAO_PERCENTUAL + config.CARTAO_ANTECIPACAO_PERCENTUAL) / 100
    total = ((preco + config.CARTAO_TAXA_FIXA) / (1 - porcentagens)).quantize(CENTAVOS, rounding=ROUND_CEILING)
    return total - preco


def motivo_sem_cartao(preco: Decimal) -> str | None:
    """Por que o cartão NÃO pode ser usado neste pedido (None = pode)."""
    if not config.CARTAO_LIGADO:
        return "O pagamento no cartão ainda não está disponível."
    if preco > config.CARTAO_LIMITE_POR_PEDIDO:
        limite = f"{config.CARTAO_LIMITE_POR_PEDIDO:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"No cartão, por enquanto, o limite é de R$ {limite} por pedido. Use Pix ou boleto."
    return None


# Chargeback (o cliente contestou a compra no banco do cartão)
CHARGEBACK_ABERTO = ("aberto", "em_disputa")  # enquanto isso, o dinheiro não anda


class AvisoInvalido(Exception):
    """Aviso de pagamento que não vamos aceitar (assinatura errada, valor diferente...)."""


class ErroProvedor(Exception):
    """
    O intermediador recusou ou não respondeu (internet, chave errada, dado inválido).
    incerto=True: o pedido SAIU daqui, mas a resposta não voltou (ex.: demorou demais).
    Pode ter dado certo lá! Num saque, isso importa: marcar como "falhou" e
    liberar o saldo de novo poderia pagar a mesma pessoa duas vezes.
    """

    def __init__(self, mensagem: str, incerto: bool = False):
        super().__init__(mensagem)
        self.incerto = incerto


@dataclass
class Aviso:
    """
    Um aviso do intermediador já "traduzido" para a nossa língua. Cada
    intermediador escreve do seu jeito; daqui para a frente o resto do
    sistema só conhece este formato.
    tipo: "pagamento", "repasse" ou "conta" (a conta de recebimento do profissional)
    evento: pagamento -> "aprovado" | "chargeback_aberto" | "chargeback_em_disputa" |
                         "chargeback_revertido" | "outro";
            repasse -> "feito" | "falhou" | "outro";
            conta -> "aprovada" | "recusada" | "em_analise" | "outro"
    """
    tipo: str
    id_externo: str
    evento: str
    valor: Decimal | None = None
    motivo: str | None = None


def assinar(corpo: bytes) -> str:
    """
    HMAC-SHA256: uma "assinatura" do texto do aviso feita com o segredo.
    Mudou uma vírgula do aviso (ex.: o valor), a assinatura não confere mais.
    Sem o segredo, é impossível calcular a assinatura certa.
    """
    return hmac.new(config.PAGAMENTO_WEBHOOK_SEGREDO.encode(), corpo, hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# Intermediadores de pagamento
# ---------------------------------------------------------------------------
class ProvedorSimulado:
    """
    Intermediador DE MENTIRA, para estudar e testar sem criar conta em lugar nenhum.
    Ele se comporta como os de verdade: cria uma cobrança com um link de
    pagamento, e quando a pessoa "paga" nesse link, manda um aviso assinado
    para a API (veja app/routers/pagamentos.py).
    """
    nome = "simulado"

    def precisa_cpf(self, cliente: models.Usuario) -> bool:
        return False

    def preparar_cliente(self, cliente: models.Usuario, cpf: str | None) -> None:
        """Os de verdade cadastram a pessoa como cliente lá (o simulado não precisa)."""

    def criar_cobranca(self, pagamento: models.Pagamento) -> str:
        """Cria a cobrança no intermediador e devolve o número dela lá."""
        # token_urlsafe: impossível de adivinhar, então ninguém "chuta" o link de outra pessoa
        return f"sim_{secrets.token_urlsafe(16)}"

    def link_pagamento(self, pagamento: models.Pagamento, url_base: str) -> str:
        """Endereço da página onde o cliente paga."""
        return f"{url_base}pagamentos/simulado/{pagamento.id_externo}"

    def ler_aviso(self, cabecalhos, corpo: bytes) -> Aviso:
        """Confere a assinatura (X-Assinatura) e traduz o aviso."""
        # compare_digest: comparação que não vaza pelo tempo
        if not hmac.compare_digest(assinar(corpo), cabecalhos.get("x-assinatura", "")):
            raise AvisoInvalido("Assinatura inválida")
        try:
            dados = json.loads(corpo)
            id_externo = str(dados["id_externo"])
            evento = dados["evento"]
            valor = Decimal(str(dados["valor"]))
        except (ValueError, KeyError, TypeError, ArithmeticError):
            raise AvisoInvalido("Aviso mal formado")
        return Aviso("pagamento", id_externo, "aprovado" if evento == "pagamento_aprovado" else "outro", valor)

    def consultar(self, pagamento: models.Pagamento) -> Aviso | None:
        """Pergunta ao intermediador como está a cobrança. O simulado só avisa pelo webhook."""
        return None

    def cancelar(self, pagamento: models.Pagamento) -> None:
        """De verdade: apaga a cobrança ainda não paga (o link antigo para de funcionar)."""

    # ----- Conta de recebimento e repasse -----
    # O simulado não EXIGE conta de recebimento: dá para estudar o app inteiro
    # sem cadastrar nada. Se a pessoa cadastrar, ela já sai "aprovada".
    exige_conta_recebimento = False

    def criar_conta_recebimento(self, usuario: models.Usuario, dados) -> None:
        """De verdade: abre a subconta do profissional no intermediador."""
        usuario.asaas_conta_id = f"sim_conta_{secrets.token_urlsafe(8)}"
        usuario.asaas_wallet_id = f"sim_wallet_{secrets.token_urlsafe(8)}"
        usuario.recebimento_situacao = "aprovada"

    def repassar(self, pagamento: models.Pagamento) -> tuple[str, bool]:
        """
        Manda a parte do profissional para a conta de recebimento dele.
        Devolve (número da transferência lá, já caiu?). Nos de verdade pode
        levar uns segundos: volta False e a confirmação chega depois por aviso
        (webhook) ou consulta. O simulado confirma na hora.
        """
        return f"sim_repasse_{secrets.token_urlsafe(16)}", True

    def consultar_repasse(self, pagamento: models.Pagamento) -> Aviso | None:
        return None

    def devolver(self, pagamento: models.Pagamento) -> None:
        """De verdade: pede ao intermediador o estorno (Pix devolvido / cartão estornado)."""


class ProvedorAsaas:
    """
    O Asaas (asaas.com), intermediador brasileiro: o cliente paga por Pix, cartão
    ou boleto NA PÁGINA DO ASAAS (o app nunca vê o número do cartão).
    Documentação: https://docs.asaas.com

    O que mandamos para o Asaas é o mínimo (LGPD): nome e CPF do cliente (o
    Asaas exige para cobrar), e uma descrição sem dados pessoais ("pedido nº 12").
    """
    nome = "asaas"

    # CONFIRMED = aprovado (cartão: o dinheiro entra na conta depois); RECEIVED = já entrou
    STATUS_PAGO = {"CONFIRMED", "RECEIVED", "RECEIVED_IN_CASH"}
    # O dinheiro já está DISPONÍVEL na conta (dá para repassar)
    STATUS_DINHEIRO_NA_CONTA = {"RECEIVED", "RECEIVED_IN_CASH"}
    EVENTOS_PAGO = {"PAYMENT_CONFIRMED", "PAYMENT_RECEIVED"}
    # O cliente contestou no banco do cartão (chargeback) e o andamento disso
    EVENTOS_CHARGEBACK = {
        "PAYMENT_CHARGEBACK_REQUESTED": "chargeback_aberto",
        "PAYMENT_CHARGEBACK_DISPUTE": "chargeback_em_disputa",
        "PAYMENT_AWAITING_CHARGEBACK_REVERSAL": "chargeback_revertido",  # ganhamos a disputa
    }

    def __init__(self, transporte: httpx.BaseTransport | None = None):
        # Os testes passam um "transporte de mentira" (httpx.MockTransport): nenhum
        # teste fala com o Asaas de verdade
        self.transporte = transporte

    def _chamar(self, metodo: str, caminho: str, dados: dict | None = None) -> dict:
        if not config.ASAAS_API_KEY:
            raise ErroProvedor("A chave do Asaas (ASAAS_API_KEY) não está configurada no .env")
        try:
            with httpx.Client(
                base_url=config.ASAAS_URL, timeout=15, transport=self.transporte,
                headers={"access_token": config.ASAAS_API_KEY, "User-Agent": "HomeInWork/1.0"},
            ) as cliente_http:
                resposta = cliente_http.request(metodo, caminho, json=dados)
        except (httpx.ConnectError, httpx.ConnectTimeout) as erro:
            # Nem conectou: com certeza nada foi feito lá
            raise ErroProvedor("Não foi possível falar com o Asaas") from erro
        except httpx.HTTPError as erro:
            raise ErroProvedor("O Asaas não respondeu a tempo", incerto=True) from erro
        if resposta.status_code >= 400:
            # O Asaas explica o erro assim: {"errors": [{"code": "...", "description": "..."}]}
            try:
                motivo = "; ".join(e.get("description", "") for e in resposta.json().get("errors", []))
            except ValueError:
                motivo = ""
            log.warning("Asaas recusou %s %s: %s %s", metodo, caminho, resposta.status_code, motivo)
            raise ErroProvedor(motivo or f"O Asaas respondeu com o código {resposta.status_code}")
        return resposta.json() if resposta.content else {}

    def precisa_cpf(self, cliente: models.Usuario) -> bool:
        return not cliente.asaas_cliente_id

    def preparar_cliente(self, cliente: models.Usuario, cpf: str | None) -> None:
        """Cadastra a pessoa como cliente no Asaas (uma vez só). O CPF fica lá, não aqui."""
        if cliente.asaas_cliente_id:
            return
        if not cpf:
            raise ErroProvedor("CPF necessário")
        novo = self._chamar("POST", "/customers", {
            "name": cliente.nome,
            "cpfCnpj": cpf,
            # Quem avisa a pessoa é o app; sem isto o Asaas mandaria e-mails e SMS dele
            "notificationDisabled": True,
            "externalReference": f"usuario-{cliente.id}",
        })
        cliente.asaas_cliente_id = novo["id"]

    def criar_cobranca(self, pagamento: models.Pagamento) -> str:
        pedido = pagamento.pedido
        cobranca = self._chamar("POST", "/payments", {
            "customer": pedido.cliente.asaas_cliente_id,
            # Cartão: a página do Asaas mostra crédito e débito, pelo MESMO valor (com a
            # taxa do cartão). Pix ou boleto: boleto com QR Code Pix (padrão) ou só Pix.
            "billingType": self._forma_no_asaas(pagamento),
            "value": float(pagamento.valor),
            "dueDate": (date.today() + timedelta(days=config.ASAAS_DIAS_PARA_PAGAR)).isoformat(),
            "description": f"Home In Work - pedido nº {pedido.id}",
            "externalReference": f"pedido-{pedido.id}",
        })
        pagamento.url_pagamento = cobranca["invoiceUrl"]
        return cobranca["id"]

    @staticmethod
    def _forma_no_asaas(pagamento: models.Pagamento) -> str:
        if pagamento.forma == "cartao":
            return "CREDIT_CARD"
        # Nunca "UNDEFINED" aqui: deixaria pagar no cartão pelo preço do Pix
        return config.ASAAS_FORMA_DE_PAGAMENTO if config.ASAAS_FORMA_DE_PAGAMENTO in ("BOLETO", "PIX") else "BOLETO"

    def link_pagamento(self, pagamento: models.Pagamento, url_base: str) -> str:
        return pagamento.url_pagamento

    def ler_aviso(self, cabecalhos, corpo: bytes) -> Aviso:
        """
        O Asaas manda, em cada aviso, o token que cadastramos no painel dele
        (cabeçalho asaas-access-token). Sem o token certo, o aviso é falso.
        """
        token = cabecalhos.get("asaas-access-token", "")
        if not config.ASAAS_WEBHOOK_TOKEN or not hmac.compare_digest(token, config.ASAAS_WEBHOOK_TOKEN):
            raise AvisoInvalido("Token do aviso inválido")
        try:
            dados = json.loads(corpo)
            evento = dados["event"]
            if evento.startswith("PAYMENT_"):
                cobranca = dados["payment"]
                if evento in self.EVENTOS_PAGO:
                    traduzido = "aprovado"
                else:
                    traduzido = self.EVENTOS_CHARGEBACK.get(evento, "outro")
                return Aviso("pagamento", str(cobranca["id"]), traduzido, Decimal(str(cobranca["value"])))
            if evento.startswith("TRANSFER_"):
                return self._aviso_de_transferencia(dados["transfer"])
            if evento.startswith("ACCOUNT_STATUS_GENERAL_APPROVAL_"):
                # A análise GERAL da subconta (documentos + dados) terminou ou mudou
                situacao = evento.removeprefix("ACCOUNT_STATUS_GENERAL_APPROVAL_")
                traducao = {"APPROVED": "aprovada", "REJECTED": "recusada",
                            "AWAITING_APPROVAL": "em_analise", "PENDING": "em_analise"}
                return Aviso("conta", str(dados["account"]["id"]), traducao.get(situacao, "outro"))
        except (ValueError, KeyError, TypeError, ArithmeticError, AttributeError):
            raise AvisoInvalido("Aviso mal formado")
        return Aviso("outro", "", "outro")

    def _aviso_de_transferencia(self, transferencia: dict) -> Aviso:
        situacao = transferencia["status"]
        evento = {"DONE": "feito", "FAILED": "falhou", "CANCELLED": "falhou"}.get(situacao, "outro")
        return Aviso("repasse", str(transferencia["id"]), evento, motivo=transferencia.get("failReason"))

    def consultar(self, pagamento: models.Pagamento) -> Aviso | None:
        """
        Pergunta ao Asaas como está a cobrança. Serve quando o aviso (webhook) não
        chega: no seu computador, sem endereço público, o Asaas não tem como avisar.
        """
        cobranca = self._chamar("GET", f"/payments/{pagamento.id_externo}")
        evento = "aprovado" if cobranca.get("status") in self.STATUS_PAGO else "outro"
        return Aviso("pagamento", pagamento.id_externo, evento, Decimal(str(cobranca["value"])))

    def cancelar(self, pagamento: models.Pagamento) -> None:
        self._chamar("DELETE", f"/payments/{pagamento.id_externo}")

    # ----- Conta de recebimento (subconta) e repasse -----
    # Com o Asaas, o profissional PRECISA da conta: é para lá que o dinheiro vai
    exige_conta_recebimento = True

    def criar_conta_recebimento(self, usuario: models.Usuario, dados) -> None:
        """
        Abre a subconta do profissional no Asaas (POST /accounts). O Asaas manda
        um e-mail para ele criar a senha e enviar os documentos; é lá (site ou
        app do Asaas) que ele vê o saldo e transfere para o banco.

        A resposta traz também uma chave de API da subconta: ela NÃO é guardada
        nem registrada no log. A API não precisa dela (as transferências saem da
        conta principal) e uma chave guardada é uma chave que pode vazar.
        """
        corpo = {
            "name": usuario.nome,
            "email": usuario.email,
            "cpfCnpj": dados.cpf_cnpj,
            "mobilePhone": usuario.telefone,
            "incomeValue": float(dados.renda_mensal),
            "address": dados.endereco,
            "addressNumber": dados.numero,
            "province": dados.bairro,
            "postalCode": dados.cep,
        }
        if dados.complemento:
            corpo["complement"] = dados.complemento
        if dados.data_nascimento:
            corpo["birthDate"] = dados.data_nascimento.isoformat()
        if dados.tipo_empresa:
            corpo["companyType"] = dados.tipo_empresa
        conta = self._chamar("POST", "/accounts", corpo)
        usuario.asaas_conta_id = conta["id"]
        usuario.asaas_wallet_id = conta["walletId"]
        usuario.recebimento_situacao = "em_analise"

    def repassar(self, pagamento: models.Pagamento) -> tuple[str, bool]:
        prestador = pagamento.pedido.prestador
        if not prestador.asaas_wallet_id:
            # Fica RETIDO; a próxima sincronização tenta de novo (depois que ele cadastrar)
            raise ErroProvedor("O profissional ainda não tem conta de recebimento")
        # TRAVA: só repassa se o dinheiro DESTE pedido já caiu na conta. Sem isso, um
        # pagamento de cartão ainda "a receber" (o Asaas libera ~32 dias depois) seria
        # pago com o saldo de OUTROS pedidos, e faltaria dinheiro para devolver a eles.
        # Recusar aqui deixa o pagamento RETIDO: a próxima sincronização tenta de novo.
        # Cartão com ANTECIPAÇÃO: o status continua CONFIRMED, mas "anticipated" diz
        # que o Asaas já adiantou o dinheiro para a nossa conta (dá para repassar).
        cobranca = self._chamar("GET", f"/payments/{pagamento.id_externo}")
        antecipado = cobranca.get("status") == "CONFIRMED" and cobranca.get("anticipated") is True
        if cobranca.get("status") not in self.STATUS_DINHEIRO_NA_CONTA and not antecipado:
            raise ErroProvedor("O dinheiro deste pagamento ainda não caiu na conta")
        transferencia = self._chamar("POST", "/transfers", {
            "value": float(valor_do_repasse(pagamento)),
            "walletId": prestador.asaas_wallet_id,  # transferência entre contas Asaas
            "externalReference": f"repasse-pedido-{pagamento.pedido_id}",
        })
        situacao = transferencia.get("status")
        if situacao in ("FAILED", "CANCELLED"):
            raise ErroProvedor(transferencia.get("failReason") or "O Asaas recusou a transferência")
        return transferencia["id"], situacao == "DONE"

    def consultar_repasse(self, pagamento: models.Pagamento) -> Aviso | None:
        return self._aviso_de_transferencia(self._chamar("GET", f"/transfers/{pagamento.repasse_id_externo}"))

    def devolver(self, pagamento: models.Pagamento) -> None:
        self._chamar("POST", f"/payments/{pagamento.id_externo}/refund")

    def ligar_antecipacao(self, ligar: bool = True) -> dict:
        """Liga (ou desliga) a antecipação AUTOMÁTICA do cartão de crédito na conta."""
        return self._chamar("PUT", "/anticipations/configurations", {"creditCardAutomaticEnabled": ligar})


PROVEDORES = {"simulado": ProvedorSimulado(), "asaas": ProvedorAsaas()}


def provedor_atual():
    return PROVEDORES[config.PROVEDOR_PAGAMENTO]


# ---------------------------------------------------------------------------
# O que fazer com cada aviso
# ---------------------------------------------------------------------------
def processar_aviso(db: Session, aviso: Aviso) -> None:
    """
    Recebe um aviso já conferido (pelo webhook ou por uma consulta nossa ao
    intermediador) e aplica no banco.
    """
    if aviso.tipo == "pagamento":
        pagamento = db.scalar(select(models.Pagamento).where(models.Pagamento.id_externo == aviso.id_externo))
        if pagamento is None:
            raise AvisoInvalido("Cobrança desconhecida")
        if aviso.evento == "aprovado":
            aplicar_pagamento_aprovado(db, pagamento, aviso.valor)
        elif aviso.evento.startswith("chargeback_"):
            aplicar_chargeback(db, pagamento, aviso.evento.removeprefix("chargeback_"))
    elif aviso.tipo == "repasse":
        pagamento = db.scalar(select(models.Pagamento).where(models.Pagamento.repasse_id_externo == aviso.id_externo))
        if pagamento is None:
            raise AvisoInvalido("Transferência desconhecida")
        aplicar_resultado_do_repasse(db, pagamento, aviso)
    elif aviso.tipo == "conta" and aviso.evento != "outro":
        usuario = db.scalar(select(models.Usuario).where(models.Usuario.asaas_conta_id == aviso.id_externo))
        if usuario is not None:
            aplicar_situacao_da_conta(db, usuario, aviso.evento)
    # Outros avisos (cobrança criada, vencida...): só respondemos "recebido"


def aplicar_pagamento_aprovado(db: Session, pagamento: models.Pagamento, valor_pago: Decimal | None) -> None:
    """Só depois de TODAS as conferências o pagamento vira RETIDO."""
    # Idempotência: aviso repetido não muda nada
    if pagamento.status not in (models.StatusPagamento.AGUARDANDO, models.StatusPagamento.CANCELADO):
        return

    # Pagou o valor certo?
    if valor_pago != pagamento.valor:
        raise AvisoInvalido("Valor pago diferente do valor cobrado")

    pagamento.pago_em = agora_utc()
    if pagamento.status == models.StatusPagamento.CANCELADO:
        # O cliente pagou um link antigo DEPOIS de o pedido ser cancelado:
        # o dinheiro não pode ficar com ninguém, devolvemos na hora.
        try:
            provedor_atual().devolver(pagamento)
        except ErroProvedor:
            # Fica RETIDO num pedido cancelado: o sincronizar_pagamentos tenta devolver de novo
            log.exception("Não deu para devolver o pagamento %s agora", pagamento.id)
            pagamento.status = models.StatusPagamento.RETIDO
            db.commit()
            return
        pagamento.status = models.StatusPagamento.DEVOLVIDO
        pagamento.devolvido_em = agora_utc()
        db.commit()
        return

    pagamento.status = models.StatusPagamento.RETIDO
    db.commit()
    # Agora sim o prestador pode ir até o cliente
    pedido = pagamento.pedido
    notificacoes.avisar(
        db, pedido.prestador, "pagamento_confirmado", "Pagamento confirmado!",
        f"{notificacoes.primeiro_nome(pedido.cliente)} pagou \"{pedido.servico.titulo}\". "
        "Combine o horário e, ao chegar, peça o código de início.",
        pedido,
    )


def aplicar_chargeback(db: Session, pagamento: models.Pagamento, situacao: str) -> None:
    """
    O cliente contestou a compra no banco do cartão (chargeback), ou o caso andou.
    situacao: "aberto" | "em_disputa" | "revertido" | "perdido"

    Aberto/em disputa: o dinheiro PARA (nem repasse, nem devolução), e o caso aparece
    para a equipe mandar as provas ao Asaas (código de início, confirmação, chat, fotos).
    Revertido: ganhamos; o dinheiro volta a seguir o pedido normalmente.
    Perdido: o banco devolveu o dinheiro ao cliente.
      - Ainda não repassado: ninguém recebe (o pagamento vira DEVOLVIDO).
      - Já repassado: o valor que o profissional recebeu vira um DÉBITO dele, descontado
        dos próximos repasses (regra dos termos de uso).
    """
    if pagamento.chargeback_status == situacao or pagamento.chargeback_status == "perdido":
        return  # aviso repetido, ou caso já encerrado
    if pagamento.chargeback_status is None:
        pagamento.chargeback_em = agora_utc()
        log.warning("Chargeback no pagamento %s (pedido %s)", pagamento.id, pagamento.pedido_id)
    pagamento.chargeback_status = situacao
    if situacao == "perdido":
        if pagamento.status == models.StatusPagamento.LIBERADO:
            prestador = pagamento.pedido.prestador
            prestador.debito_chargeback = (prestador.debito_chargeback or Decimal("0")) + pagamento.valor_prestador
        elif pagamento.status == models.StatusPagamento.RETIDO:
            pagamento.status = models.StatusPagamento.DEVOLVIDO
            pagamento.devolvido_em = agora_utc()
    db.commit()


def valor_do_repasse(pagamento: models.Pagamento) -> Decimal:
    """A parte do profissional, menos o que pagou um chargeback perdido antes."""
    return pagamento.valor_prestador - (pagamento.repasse_desconto or Decimal("0"))


def aplicar_resultado_do_repasse(db: Session, pagamento: models.Pagamento, aviso: Aviso) -> None:
    """
    A transferência para a conta do profissional caiu (FEITO) ou voltou (FALHOU:
    a próxima sincronização manda de novo, sozinha).
    """
    if pagamento.repasse_status not in (models.StatusRepasse.ENVIANDO, models.StatusRepasse.VERIFICAR):
        return  # idempotência: aviso repetido não muda nada
    if aviso.evento == "feito":
        pagamento.repasse_status = models.StatusRepasse.FEITO
        pagamento.repassado_em = agora_utc()
        pagamento.repasse_motivo = None
    elif aviso.evento == "falhou":
        pagamento.repasse_status = models.StatusRepasse.FALHOU
        pagamento.repasse_motivo = (aviso.motivo or "O intermediador recusou a transferência.")[:200]
    else:
        return
    db.commit()


def aplicar_situacao_da_conta(db: Session, usuario: models.Usuario, situacao: str) -> None:
    """O Asaas terminou (ou mudou) a análise da conta de recebimento."""
    if usuario.recebimento_situacao == situacao:
        return  # aviso repetido
    usuario.recebimento_situacao = situacao
    db.commit()
    # O aviso não leva dado sensível nenhum: só "olhe no app"
    if situacao == "aprovada":
        notificacoes.avisar(db, usuario, "conta_recebimento", "Conta de recebimento aprovada",
                            "Tudo certo! O dinheiro dos seus serviços já pode cair na sua conta.")
    elif situacao == "recusada":
        notificacoes.avisar(db, usuario, "conta_recebimento", "Conta de recebimento com pendência",
                            "O intermediador de pagamento pediu ajustes. Veja na aba Ganhos.")


def atualizar_repasses_pendentes(db: Session, prestador_id: int) -> None:
    """
    Pergunta ao intermediador como estão as transferências ainda "enviando" deste
    profissional. (Sem webhook, é assim que a aba Ganhos descobre que caiu.)
    """
    pendentes = db.scalars(
        select(models.Pagamento).join(models.Pagamento.pedido).where(
            models.Pedido.prestador_id == prestador_id,
            models.Pagamento.repasse_status == models.StatusRepasse.ENVIANDO,
            models.Pagamento.repasse_id_externo.is_not(None),
        )
    ).all()
    provedor = provedor_atual()
    for pagamento in pendentes:
        if pagamento.provedor != provedor.nome:
            continue
        try:
            aviso = provedor.consultar_repasse(pagamento)
        except ErroProvedor:
            log.warning("Não deu para consultar o repasse do pagamento %s agora", pagamento.id)
            continue
        if aviso is not None:
            aplicar_resultado_do_repasse(db, pagamento, aviso)


def repassar_ao_prestador(provedor, pagamento: models.Pagamento) -> None:
    """
    Manda a parte do profissional para a conta de recebimento dele e anota o
    resultado no pagamento. Quem chama faz o commit.

    Se o intermediador RECUSOU (erro certo), a exceção sobe: nada foi enviado e
    a próxima sincronização tenta de novo. Se a resposta NÃO VOLTOU (incerto),
    não dá para saber se o dinheiro saiu: marcamos VERIFICAR e NÃO tentamos de
    novo sozinhos (tentar poderia pagar duas vezes). A equipe confere no Asaas.
    """
    # Desconto de chargeback perdido: calculado UMA vez por pagamento (numa nova
    # tentativa depois de falhar, vale o mesmo desconto, sem descontar duas vezes)
    prestador = pagamento.pedido.prestador
    if pagamento.repasse_desconto is None:
        desconto = min(prestador.debito_chargeback or Decimal("0"), pagamento.valor_prestador)
        pagamento.repasse_desconto = desconto
        prestador.debito_chargeback = (prestador.debito_chargeback or Decimal("0")) - desconto
    if valor_do_repasse(pagamento) <= 0:
        # O repasse inteiro foi para o débito: não há o que transferir
        pagamento.repasse_status = models.StatusRepasse.FEITO
        pagamento.repassado_em = agora_utc()
        pagamento.repasse_motivo = "Descontado de um chargeback anterior."
        return
    try:
        id_externo, ja_caiu = provedor.repassar(pagamento)
    except ErroProvedor as erro:
        if not erro.incerto:
            raise
        log.error("Repasse do pagamento %s sem resposta: conferir no intermediador", pagamento.id)
        pagamento.repasse_status = models.StatusRepasse.VERIFICAR
        pagamento.repasse_motivo = "Sem resposta do intermediador. Conferindo."
        return
    pagamento.repasse_id_externo = id_externo
    pagamento.repasse_motivo = None
    if ja_caiu:
        pagamento.repasse_status = models.StatusRepasse.FEITO
        pagamento.repassado_em = agora_utc()
    else:
        pagamento.repasse_status = models.StatusRepasse.ENVIANDO


# ---------------------------------------------------------------------------
# O dinheiro SEGUE o status do pedido
# ---------------------------------------------------------------------------
def sincronizar_pagamentos(db: Session) -> None:
    """
    Concluído + dinheiro retido   -> libera e repassa à conta do prestador
    Liberado + repasse que falhou -> tenta o repasse de novo
    Cancelado + dinheiro retido   -> devolve para o cliente
    Cancelado + ainda não pago    -> anula a cobrança

    Fica num lugar só (em vez de espalhado por cada botão) para que NENHUM
    caminho esqueça do dinheiro: nem o cliente confirmando, nem o prazo de 48h
    vencendo, nem o prestador devolvendo numa disputa.
    """
    P, Pg = models.Pedido, models.Pagamento
    pendentes = db.scalars(
        select(Pg).join(P, P.id == Pg.pedido_id).where(
            ((P.status == models.StatusPedido.CONCLUIDO) & (Pg.status == models.StatusPagamento.RETIDO))
            | ((Pg.status == models.StatusPagamento.LIBERADO) & (Pg.repasse_status == models.StatusRepasse.FALHOU))
            | ((P.status == models.StatusPedido.CANCELADO)
               & Pg.status.in_([models.StatusPagamento.RETIDO, models.StatusPagamento.AGUARDANDO]))
        )
        # Chargeback aberto: o dinheiro está com o banco do cartão; nada anda até resolver
        .where(Pg.chargeback_status.is_(None) | Pg.chargeback_status.not_in(CHARGEBACK_ABERTO))
    ).all()
    if not pendentes:
        return

    provedor = provedor_atual()
    agora = agora_utc()
    for pagamento in pendentes:
        try:
            if pagamento.status == models.StatusPagamento.LIBERADO:
                repassar_ao_prestador(provedor, pagamento)  # nova tentativa
            elif pagamento.pedido.status == models.StatusPedido.CONCLUIDO:
                # Só vira LIBERADO depois que o repasse foi pedido (ou ficou "a conferir"):
                # se o intermediador recusar, continua RETIDO e tenta de novo depois
                repassar_ao_prestador(provedor, pagamento)
                pagamento.status = models.StatusPagamento.LIBERADO
                pagamento.liberado_em = agora
            elif pagamento.status == models.StatusPagamento.RETIDO:
                provedor.devolver(pagamento)
                pagamento.status = models.StatusPagamento.DEVOLVIDO
                pagamento.devolvido_em = agora
            else:
                # Cobrança ainda não paga: apaga lá também, para o link antigo parar de funcionar.
                # Se não der, tudo bem: pagar um link de pedido cancelado é devolvido sozinho.
                try:
                    provedor.cancelar(pagamento)
                except ErroProvedor:
                    log.warning("Não deu para apagar a cobrança %s no intermediador", pagamento.id)
                pagamento.status = models.StatusPagamento.CANCELADO
        except ErroProvedor:
            # O intermediador não respondeu: o status fica como está e a próxima
            # sincronização tenta de novo (nenhum dinheiro some no caminho)
            log.exception("Intermediador falhou no pagamento %s; tento de novo depois", pagamento.id)
    db.commit()


def esta_pago(pedido: models.Pedido) -> bool:
    """Pago = dinheiro já entrou (retido ou até já liberado)."""
    return pedido.pagamento is not None and pedido.pagamento.status in (
        models.StatusPagamento.RETIDO, models.StatusPagamento.LIBERADO,
    )
