"""
Relatório mensal de ganhos do profissional (para o MEI e o Carnê-Leão).

- GET /me/ganhos/relatorio?ano=2026&mes=12      -> página (o app transforma em PDF)
- GET /me/ganhos/relatorio.csv?ano=2026&mes=12  -> planilha (abre no Excel e no Google Planilhas)

Quais serviços entram no mês: os CONCLUÍDOS naquele mês (horário de Brasília)
com o dinheiro LIBERADO para o profissional. São os mesmos que têm recibo
(app/recibos.py), e cada linha mostra o número do recibo.

Para cada serviço: o valor pago pelo cliente, a taxa da plataforma e o que foi
para a conta do profissional. Qual desses valores declarar depende do caso de
cada um (MEI, Carnê-Leão...): o relatório mostra os três e recomenda o contador.
"""
import csv
import io
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.marca import cabecalho_do_documento
from app.recibos import BRASILIA, data_br, numero_do_recibo, reais

MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro")

ESTILO_RELATORIO = """
.resumo{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:18px}
.caixa{flex:1;min-width:150px;background:#F4F5F8;border-radius:12px;padding:10px 12px}
.caixa span{display:block;color:#5C6577;font-size:12px}.caixa b{font-size:18px}
.item{border-bottom:1px solid #E3E6EC;padding:12px 0}
.item .topo{display:flex;justify-content:space-between;gap:8px;color:#5C6577;font-size:12px}
.item .servico-nome{font-weight:700;margin:4px 0 2px;overflow-wrap:anywhere}
.item .cliente{color:#5C6577;font-size:13px;overflow-wrap:anywhere}
.valores{display:flex;justify-content:space-between;gap:8px;margin-top:8px;font-size:14px}
.valores div{flex:1;min-width:0}.valores div:last-child{text-align:right}
.valores span{display:block;color:#5C6577;font-size:11px}
.item.total{border-bottom:0;padding-top:14px}.item.total .valores{font-weight:700}
.vazio{color:#5C6577;text-align:center;padding:24px 0}
.pequeno{color:#5C6577;font-size:12px;line-height:1.5;margin-top:18px}
"""


@dataclass
class Relatorio:
    ano: int
    mes: int
    pedidos: list[models.Pedido]

    @property
    def nome_do_mes(self) -> str:
        return f"{MESES[self.mes - 1]} de {self.ano}"

    def total(self, campo: str) -> Decimal:
        return sum((getattr(p.pagamento, campo) for p in self.pedidos), Decimal("0"))


def limites_do_mes_em_utc(ano: int, mes: int) -> tuple[datetime, datetime]:
    """O mês no horário de Brasília, convertido para UTC (como concluido_em é guardado)."""
    inicio = datetime(ano, mes, 1)
    fim = datetime(ano + 1, 1, 1) if mes == 12 else datetime(ano, mes + 1, 1)
    return inicio - BRASILIA, fim - BRASILIA  # 00:00 em Brasília = 03:00 em UTC


def montar(db: Session, prestador_id: int, ano: int, mes: int) -> Relatorio:
    inicio, fim = limites_do_mes_em_utc(ano, mes)
    pedidos = list(db.scalars(
        select(models.Pedido).join(models.Pedido.pagamento)
        .where(
            models.Pedido.prestador_id == prestador_id,
            models.Pedido.status == models.StatusPedido.CONCLUIDO,
            models.Pagamento.status == models.StatusPagamento.LIBERADO,
            models.Pedido.concluido_em >= inicio,
            models.Pedido.concluido_em < fim,
        )
        .order_by(models.Pedido.concluido_em, models.Pedido.id)
    ))
    return Relatorio(ano, mes, pedidos)


def _titulo(pedido: models.Pedido) -> str:
    return pedido.servico.titulo if pedido.servico else "Serviço"


def _concluido(pedido: models.Pedido) -> str:
    return data_br(pedido.concluido_em + BRASILIA if pedido.concluido_em else None)


def montar_html(relatorio: Relatorio, prestador: models.Usuario) -> str:
    def valores(valor, taxa, liquido) -> str:
        return (
            f'<div class="valores"><div><span>Pago pelo cliente</span>{escape(reais(valor))}</div>'
            f'<div><span>Taxa</span>- {escape(reais(taxa))}</div>'
            f'<div><span>Para você</span>{escape(reais(liquido))}</div></div>'
        )

    # Um bloco por serviço (e não uma tabela larga): cabe na tela do celular e no PDF
    itens = "".join(
        f'<div class="item"><div class="topo"><span>Concluído em {escape(_concluido(p))}</span>'
        f'<span>Recibo {escape(numero_do_recibo(p))}</span></div>'
        f'<div class="servico-nome">{escape(_titulo(p))}</div>'
        f'<div class="cliente">Cliente: {escape(p.cliente.nome)}</div>'
        f'{valores(p.pagamento.valor_servico, p.pagamento.valor_taxa, p.pagamento.valor_prestador)}</div>'
        for p in relatorio.pedidos
    )
    quantos = f"{len(relatorio.pedidos)} serviço" + ("" if len(relatorio.pedidos) == 1 else "s")
    if relatorio.pedidos:
        tabela = (
            f'{itens}<div class="item total"><div class="servico-nome">Total ({quantos})</div>'
            f'{valores(relatorio.total("valor_servico"), relatorio.total("valor_taxa"), relatorio.total("valor_prestador"))}</div>'
        )
    else:
        tabela = '<p class="vazio">Nenhum serviço concluído e pago neste mês.</p>'

    topo = cabecalho_do_documento(
        f"Relatório de ganhos: {escape(relatorio.nome_do_mes)}",
        f"{escape(prestador.nome)} · profissional autônomo · gerado em {escape(data_br(datetime.now()))}",
    )
    return f"""<div class="cartao relatorio">
{topo}
<div class="resumo">
<div class="caixa"><span>Pago pelos clientes</span><b>{escape(reais(relatorio.total("valor")))}</b></div>
<div class="caixa"><span>Taxa da plataforma</span><b>{escape(reais(relatorio.total("valor_taxa")))}</b></div>
<div class="caixa"><span>Foi para a sua conta</span><b>{escape(reais(relatorio.total("valor_prestador")))}</b></div>
</div>
{tabela}
<p class="pequeno">Entram os serviços concluídos neste mês (horário de Brasília) com o pagamento liberado
para você. Cada um tem o seu recibo no app, com o mesmo número. Este relatório organiza os seus ganhos pelo
Home In Work, mas não substitui a nota fiscal quando ela for obrigatória. Em caso de dúvida sobre qual valor
declarar (MEI, Carnê-Leão), consulte um contador.</p>
</div>"""


def _numero_br(valor: Decimal) -> str:
    """Planilha brasileira: 1234,50 (sem 'R$', para o Excel somar)."""
    return f"{valor:.2f}".replace(".", ",")


def _sem_formula(texto: str) -> str:
    """
    Um nome começando com =, +, - ou @ vira FÓRMULA no Excel (ataque de
    "injeção de CSV"). Um apóstrofo na frente faz o Excel tratar como texto.
    """
    return "'" + texto if texto[:1] in ("=", "+", "-", "@", "\t", "\r") else texto


def montar_csv(relatorio: Relatorio) -> str:
    """
    Separado por ponto e vírgula e com vírgula nos centavos: é o que o Excel em
    português entende ao abrir com dois cliques. O BOM no começo faz ele ler os
    acentos certo.
    """
    saida = io.StringIO()
    planilha = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    planilha.writerow(["Concluído em", "Recibo", "Pedido", "Serviço", "Cliente",
                       "Pago pelo cliente", "Taxa da plataforma", "Para você"])
    for p in relatorio.pedidos:
        planilha.writerow([
            _concluido(p), numero_do_recibo(p), p.id, _sem_formula(_titulo(p)), _sem_formula(p.cliente.nome),
            _numero_br(p.pagamento.valor_servico), _numero_br(p.pagamento.valor_taxa), _numero_br(p.pagamento.valor_prestador),
        ])
    planilha.writerow(["Total", "", "", "", "", _numero_br(relatorio.total("valor")),
                       _numero_br(relatorio.total("valor_taxa")), _numero_br(relatorio.total("valor_prestador"))])
    return "﻿" + saida.getvalue()
