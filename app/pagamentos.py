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
6. O código de início só aparece para o cliente DEPOIS do pagamento: o
   prestador nunca sai de casa para um serviço que não foi pago.

DOIS INTERMEDIADORES
- ProvedorSimulado: de mentira, para estudar e para os testes automáticos.
- ProvedorAsaas: o Asaas de verdade (sandbox ou produção, veja app/config.py).
Os dois têm os mesmos métodos; PROVEDOR_PAGAMENTO escolhe qual vale. O resto do
sistema (pedidos, carteira) não sabe qual está sendo usado.

ONDE O DINHEIRO FICA (fase atual)
O cliente paga na conta do Home In Work no Asaas, e os saques saem dela por Pix.
Antes do lançamento, o plano é passar para subcontas + split + custódia do Asaas
(o dinheiro do profissional fica guardado no Asaas, não na conta do app).
"""
import hashlib
import hmac
import json
import logging
import secrets
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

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
    tipo: "pagamento" ou "saque"
    evento: pagamento -> "aprovado" | "outro"; saque -> "pago" | "falhou" | "outro"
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

    def consultar_saque(self, saque: models.Saque) -> Aviso | None:
        return None

    def cancelar(self, pagamento: models.Pagamento) -> None:
        """De verdade: apaga a cobrança ainda não paga (o link antigo para de funcionar)."""

    def liberar(self, pagamento: models.Pagamento) -> None:
        """
        De verdade: avisa o intermediador que este dinheiro já é do prestador.
        Ele fica na CARTEIRA do prestador até ele pedir o saque (veja transferir).
        """

    def transferir(self, saque: models.Saque) -> tuple[str, bool]:
        """
        Manda o Pix do saque para a chave do prestador. Devolve (número da
        transferência lá no intermediador, já caiu?). Nos de verdade o Pix pode
        levar alguns segundos: aí volta False e a confirmação chega depois por
        aviso (webhook), como no pagamento. O simulado confirma na hora.
        """
        return f"sim_saque_{secrets.token_urlsafe(16)}", True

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

    # Tipo da chave Pix aqui no app -> nome que o Asaas usa
    TIPOS_CHAVE = {"cpf": "CPF", "cnpj": "CNPJ", "email": "EMAIL", "telefone": "PHONE", "aleatoria": "EVP"}
    # CONFIRMED = aprovado (cartão: o dinheiro entra na conta depois); RECEIVED = já entrou
    STATUS_PAGO = {"CONFIRMED", "RECEIVED", "RECEIVED_IN_CASH"}
    EVENTOS_PAGO = {"PAYMENT_CONFIRMED", "PAYMENT_RECEIVED"}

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
            "billingType": "UNDEFINED",  # a pessoa escolhe Pix, cartão ou boleto na página do Asaas
            "value": float(pagamento.valor),
            "dueDate": (date.today() + timedelta(days=config.ASAAS_DIAS_PARA_PAGAR)).isoformat(),
            "description": f"Home In Work - pedido nº {pedido.id}",
            "externalReference": f"pedido-{pedido.id}",
        })
        pagamento.url_pagamento = cobranca["invoiceUrl"]
        return cobranca["id"]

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
                return Aviso(
                    "pagamento", str(cobranca["id"]),
                    "aprovado" if evento in self.EVENTOS_PAGO else "outro",
                    Decimal(str(cobranca["value"])),
                )
            if evento.startswith("TRANSFER_"):
                return self._aviso_de_transferencia(dados["transfer"])
        except (ValueError, KeyError, TypeError, ArithmeticError, AttributeError):
            raise AvisoInvalido("Aviso mal formado")
        return Aviso("outro", "", "outro")

    def _aviso_de_transferencia(self, transferencia: dict) -> Aviso:
        situacao = transferencia["status"]
        evento = {"DONE": "pago", "FAILED": "falhou", "CANCELLED": "falhou"}.get(situacao, "outro")
        return Aviso("saque", str(transferencia["id"]), evento, motivo=transferencia.get("failReason"))

    def consultar(self, pagamento: models.Pagamento) -> Aviso | None:
        """
        Pergunta ao Asaas como está a cobrança. Serve quando o aviso (webhook) não
        chega: no seu computador, sem endereço público, o Asaas não tem como avisar.
        """
        cobranca = self._chamar("GET", f"/payments/{pagamento.id_externo}")
        evento = "aprovado" if cobranca.get("status") in self.STATUS_PAGO else "outro"
        return Aviso("pagamento", pagamento.id_externo, evento, Decimal(str(cobranca["value"])))

    def consultar_saque(self, saque: models.Saque) -> Aviso | None:
        return self._aviso_de_transferencia(self._chamar("GET", f"/transfers/{saque.id_externo}"))

    def cancelar(self, pagamento: models.Pagamento) -> None:
        self._chamar("DELETE", f"/payments/{pagamento.id_externo}")

    def liberar(self, pagamento: models.Pagamento) -> None:
        """
        Nesta fase o dinheiro já está na conta do Home In Work no Asaas: liberar é
        só a carteira do prestador passar a contar com ele (nada a pedir ao Asaas).
        """

    def transferir(self, saque: models.Saque) -> tuple[str, bool]:
        transferencia = self._chamar("POST", "/transfers", {
            "value": float(saque.valor),
            "operationType": "PIX",
            "pixAddressKey": saque.pix_chave,
            "pixAddressKeyType": self.TIPOS_CHAVE[saque.pix_tipo],
            "description": "Saque Home In Work",
            "externalReference": f"saque-{saque.id}",
        })
        situacao = transferencia.get("status")
        if situacao in ("FAILED", "CANCELLED"):
            raise ErroProvedor(transferencia.get("failReason") or "O Asaas recusou a transferência")
        return transferencia["id"], situacao == "DONE"

    def devolver(self, pagamento: models.Pagamento) -> None:
        self._chamar("POST", f"/payments/{pagamento.id_externo}/refund")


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
    elif aviso.tipo == "saque":
        saque = db.scalar(select(models.Saque).where(models.Saque.id_externo == aviso.id_externo))
        if saque is None:
            raise AvisoInvalido("Transferência desconhecida")
        aplicar_resultado_do_saque(db, saque, aviso)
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


def aplicar_resultado_do_saque(db: Session, saque: models.Saque, aviso: Aviso) -> None:
    """O Pix do saque caiu (PAGO) ou voltou (FALHOU: o valor volta para a carteira)."""
    if saque.status != models.StatusSaque.SOLICITADO:
        return  # idempotência
    if aviso.evento == "pago":
        saque.status = models.StatusSaque.PAGO
        saque.pago_em = agora_utc()
    elif aviso.evento == "falhou":
        saque.status = models.StatusSaque.FALHOU
        saque.motivo_falha = (aviso.motivo or "O banco recusou a transferência.")[:200]
    db.commit()


def atualizar_saques_pendentes(db: Session, usuario_id: int) -> None:
    """
    Pergunta ao intermediador como estão os saques ainda "enviando" desta pessoa.
    (Sem webhook, é assim que a carteira descobre que o Pix caiu.)
    """
    pendentes = db.scalars(select(models.Saque).where(
        models.Saque.usuario_id == usuario_id,
        models.Saque.status == models.StatusSaque.SOLICITADO,
        models.Saque.id_externo.is_not(None),
    )).all()
    provedor = provedor_atual()
    for saque in pendentes:
        if saque.provedor != provedor.nome:
            continue
        try:
            aviso = provedor.consultar_saque(saque)
        except ErroProvedor:
            log.warning("Não deu para consultar o saque %s agora", saque.id)
            continue
        if aviso is not None:
            aplicar_resultado_do_saque(db, saque, aviso)


# ---------------------------------------------------------------------------
# O dinheiro SEGUE o status do pedido
# ---------------------------------------------------------------------------
def sincronizar_pagamentos(db: Session) -> None:
    """
    Concluído + dinheiro retido   -> libera para o prestador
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
            | ((P.status == models.StatusPedido.CANCELADO)
               & Pg.status.in_([models.StatusPagamento.RETIDO, models.StatusPagamento.AGUARDANDO]))
        )
    ).all()
    if not pendentes:
        return

    provedor = provedor_atual()
    agora = agora_utc()
    for pagamento in pendentes:
        try:
            if pagamento.pedido.status == models.StatusPedido.CONCLUIDO:
                provedor.liberar(pagamento)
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
