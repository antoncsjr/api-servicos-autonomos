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

COMO TROCAR O SIMULADO POR UM DE VERDADE
Escreva uma classe com os mesmos métodos de ProvedorSimulado (criar_cobranca,
link_pagamento, liberar, devolver, transferir) chamando a API do Mercado Pago ou do Asaas, e registre em
PROVEDORES. O resto do sistema não muda.
"""
import hashlib
import hmac
import json
import secrets
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, models, notificacoes
from app.security import agora_utc

CENTAVOS = Decimal("0.01")


def taxa_atual(hoje: date | None = None) -> Decimal:
    """
    A taxa que vale HOJE: zero durante o lançamento (até config.TAXA_LANCAMENTO_ATE),
    depois a taxa normal.
    """
    hoje = hoje or date.today()
    if config.TAXA_LANCAMENTO_ATE is not None and hoje <= config.TAXA_LANCAMENTO_ATE:
        return Decimal("0")
    return config.TAXA_PLATAFORMA_PERCENTUAL


def calcular_valores(preco: Decimal, percentual: Decimal | None = None) -> tuple[Decimal, Decimal, Decimal]:
    """
    preço -> (percentual, taxa, quanto o prestador recebe)
    Ex.: 120,00 com 5% -> (5, 6,00, 114,00)

    Decimal e não float: 0.1 + 0.2 em float dá 0.30000000000000004. Com
    dinheiro, centavo errado é reclamação (e problema com a Receita).
    ROUND_HALF_UP = o arredondamento "da escola": 0,005 vira 0,01.
    """
    if percentual is None:
        percentual = taxa_atual()
    taxa = (preco * percentual / 100).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
    return percentual, taxa, preco - taxa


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

    def criar_cobranca(self, pagamento: models.Pagamento) -> str:
        """Cria a cobrança no intermediador e devolve o número dela lá."""
        # token_urlsafe: impossível de adivinhar, então ninguém "chuta" o link de outra pessoa
        return f"sim_{secrets.token_urlsafe(16)}"

    def link_pagamento(self, pagamento: models.Pagamento, url_base: str) -> str:
        """Endereço da página onde o cliente paga."""
        return f"{url_base}pagamentos/simulado/{pagamento.id_externo}"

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


PROVEDORES = {"simulado": ProvedorSimulado()}


def provedor_atual():
    return PROVEDORES[config.PROVEDOR_PAGAMENTO]


# ---------------------------------------------------------------------------
# Assinatura dos avisos (webhook)
# ---------------------------------------------------------------------------
def assinar(corpo: bytes) -> str:
    """
    HMAC-SHA256: uma "assinatura" do texto do aviso feita com o segredo.
    Mudou uma vírgula do aviso (ex.: o valor), a assinatura não confere mais.
    Sem o segredo, é impossível calcular a assinatura certa.
    """
    return hmac.new(config.PAGAMENTO_WEBHOOK_SEGREDO.encode(), corpo, hashlib.sha256).hexdigest()


class AvisoInvalido(Exception):
    """Aviso de pagamento que não vamos aceitar (assinatura errada, valor diferente...)."""


def processar_aviso(db: Session, corpo: bytes, assinatura: str) -> models.Pagamento:
    """
    Recebe o aviso do intermediador: "a cobrança X foi paga, valor Y".
    Só depois de TODAS as conferências o pagamento vira RETIDO.
    """
    # 1. A assinatura confere? (compare_digest: comparação que não vaza pelo tempo)
    if not hmac.compare_digest(assinar(corpo), assinatura or ""):
        raise AvisoInvalido("Assinatura inválida")

    try:
        aviso = json.loads(corpo)
        id_externo = str(aviso["id_externo"])
        evento = aviso["evento"]
        valor_pago = Decimal(str(aviso["valor"]))
    except (ValueError, KeyError, TypeError, ArithmeticError):
        raise AvisoInvalido("Aviso mal formado")

    # 2. A cobrança existe?
    pagamento = db.scalar(select(models.Pagamento).where(models.Pagamento.id_externo == id_externo))
    if pagamento is None:
        raise AvisoInvalido("Cobrança desconhecida")
    if evento != "pagamento_aprovado":
        return pagamento  # outros eventos: só registramos que chegaram (por enquanto, nada a fazer)

    # 3. Idempotência: aviso repetido não muda nada
    if pagamento.status not in (models.StatusPagamento.AGUARDANDO, models.StatusPagamento.CANCELADO):
        return pagamento

    # 4. Pagou o valor certo?
    if valor_pago != pagamento.valor:
        raise AvisoInvalido("Valor pago diferente do valor cobrado")

    pagamento.pago_em = agora_utc()
    if pagamento.status == models.StatusPagamento.CANCELADO:
        # O cliente pagou um link antigo DEPOIS de o pedido ser cancelado:
        # o dinheiro não pode ficar com ninguém, devolvemos na hora.
        provedor_atual().devolver(pagamento)
        pagamento.status = models.StatusPagamento.DEVOLVIDO
        pagamento.devolvido_em = agora_utc()
        db.commit()
        return pagamento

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
    return pagamento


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
        if pagamento.pedido.status == models.StatusPedido.CONCLUIDO:
            provedor.liberar(pagamento)
            pagamento.status = models.StatusPagamento.LIBERADO
            pagamento.liberado_em = agora
        elif pagamento.status == models.StatusPagamento.RETIDO:
            provedor.devolver(pagamento)
            pagamento.status = models.StatusPagamento.DEVOLVIDO
            pagamento.devolvido_em = agora
        else:
            pagamento.status = models.StatusPagamento.CANCELADO
    db.commit()


def esta_pago(pedido: models.Pedido) -> bool:
    """Pago = dinheiro já entrou (retido ou até já liberado)."""
    return pedido.pagamento is not None and pedido.pagamento.status in (
        models.StatusPagamento.RETIDO, models.StatusPagamento.LIBERADO,
    )
