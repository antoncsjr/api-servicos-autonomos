"""
Recibo de um serviço concluído e pago (para o Imposto de Renda do autônomo).

O app pede GET /pedidos/{id}/recibo, recebe esta página e transforma em PDF
no próprio celular (para salvar ou mandar pelo WhatsApp).

Quem vê: só o cliente e o profissional daquele pedido. Quando: só depois que
o serviço foi CONCLUÍDO e o dinheiro foi LIBERADO para o profissional (antes
disso o serviço ainda pode ser contestado e o dinheiro devolvido).

O que NÃO entra:
- CPF/CNPJ: o app não guarda (vão só para o Asaas, LGPD: guardar o mínimo).
- Endereço e telefone: o recibo pode ser repassado ao contador; não precisa deles.

Cada lado recebe a sua cópia. A do profissional tem, a mais, um quadro "para o
seu controle" com a taxa da plataforma e quanto caiu na conta. A do cliente não
tem: a taxa é um acerto entre o profissional e a plataforma.
"""
from datetime import datetime, timedelta
from decimal import Decimal
from html import escape

from app import models
from app.marca import cabecalho_do_documento

# O Brasil não tem mais horário de verão (desde 2019): Brasília é sempre UTC-3
BRASILIA = timedelta(hours=-3)

ESTILO_RECIBO = """
.linha{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-bottom:1px solid #E3E6EC}
.linha span{color:#5C6577}.linha b{text-align:right}
.total{display:flex;justify-content:space-between;font-size:20px;font-weight:700;padding:16px 0 4px}
.declaracao{line-height:1.55;margin:18px 0 0}
.controle{background:#F4F5F8;border-radius:14px;padding:4px 14px 10px;margin-top:22px}
.controle h2{font-size:15px;margin:12px 0 4px}
.pequeno{color:#5C6577;font-size:12px;line-height:1.5;margin-top:18px}
"""


def numero_do_recibo(pedido: models.Pedido) -> str:
    """Ex.: HIW-2026-000123 (o ano em que o dinheiro foi liberado, e o número do pedido)."""
    ano = (pedido.pagamento.liberado_em or pedido.concluido_em or pedido.criado_em).year
    return f"HIW-{ano}-{pedido.id:06d}"


def recibo_disponivel(pedido: models.Pedido) -> bool:
    return (
        pedido.status == models.StatusPedido.CONCLUIDO
        and pedido.pagamento is not None
        and pedido.pagamento.status == models.StatusPagamento.LIBERADO
    )


def reais(valor: Decimal) -> str:
    """Decimal('1234.5') -> 'R$ 1.234,50'"""
    texto = f"{valor:,.2f}"  # 1,234.50
    return "R$ " + texto.replace(",", "X").replace(".", ",").replace("X", ".")


def porcentagem(valor: Decimal) -> str:
    """Decimal('5.00') -> '5%'; Decimal('7.50') -> '7,5%'"""
    return f"{valor.normalize():f}".replace(".", ",") + "%"


def data_br(quando: datetime | None) -> str:
    return quando.strftime("%d/%m/%Y") if quando else "-"


def utc_para_brasilia(quando: datetime | None) -> datetime | None:
    return quando + BRASILIA if quando else None


def _linha(rotulo: str, valor: str) -> str:
    return f'<div class="linha"><span>{escape(rotulo)}</span><b>{escape(valor)}</b></div>'


def _onde(usuario: models.Usuario) -> str:
    if usuario.cidade and usuario.uf:
        return f"{usuario.cidade}/{usuario.uf}"
    return usuario.cidade or ""


def montar_html(pedido: models.Pedido, para_o_prestador: bool) -> str:
    """O miolo do recibo (vai dentro da "casca" das páginas, html_publico.pagina)."""
    pagamento = pedido.pagamento
    prestador, cliente = pedido.prestador, pedido.cliente
    titulo = pedido.servico.titulo if pedido.servico else "Serviço"
    categoria = pedido.servico.categoria.nome if pedido.servico and pedido.servico.categoria else ""
    pago_em = utc_para_brasilia(pagamento.pago_em)

    linhas = [
        _linha("Profissional", prestador.nome),
    ]
    if _onde(prestador):
        linhas.append(_linha("Cidade do profissional", _onde(prestador)))
    linhas += [
        _linha("Cliente", cliente.nome),
        _linha("Serviço", titulo),
    ]
    if categoria:
        linhas.append(_linha("Categoria", categoria))
    linhas += [
        _linha("Data do serviço", data_br(pedido.data_desejada)),
        _linha("Pago em", data_br(pago_em)),
        _linha("Forma de pagamento", "Cartão, pelo app Home In Work" if pagamento.forma == "cartao"
               else "Pix ou boleto, pelo app Home In Work"),
        _linha("Pedido nº", str(pedido.id)),
    ]

    controle = ""
    if not para_o_prestador and pagamento.valor_taxa_cartao:
        # Só o cliente vê: a taxa do cartão foi para o intermediador, não para o profissional
        controle = f"""<div class="controle"><h2>Pagamento no cartão</h2>
{_linha("Valor do serviço", reais(pagamento.valor_servico))}
{_linha("Taxa do cartão (intermediador de pagamento)", reais(pagamento.valor_taxa_cartao))}
{_linha("Total pago no cartão", reais(pagamento.valor))}
</div>"""
    if para_o_prestador:
        controle = f"""<div class="controle"><h2>Para o seu controle (só você vê esta parte)</h2>
{_linha("Valor do serviço", reais(pagamento.valor_servico))}
{_linha(f"Taxa da plataforma ({porcentagem(pedido.taxa_percentual)})", "- " + reais(pagamento.valor_taxa))}
{_linha("Valor que foi para a sua conta", reais(pagamento.valor_prestador))}
</div>"""

    declaracao = (
        f"Recebi de <b>{escape(cliente.nome)}</b> a quantia de <b>{escape(reais(pagamento.valor_servico))}</b> "
        f"pelo serviço <b>{escape(titulo)}</b>, realizado em {escape(data_br(pedido.data_desejada))} "
        f"e pago pelo aplicativo Home In Work."
    )
    topo = cabecalho_do_documento("Recibo de serviço", f"Nº {escape(numero_do_recibo(pedido))}")
    return f"""<div class="cartao recibo">
{topo}
{''.join(linhas)}
<div class="total"><span>Valor</span><span>{escape(reais(pagamento.valor_servico))}</span></div>
<p class="declaracao">{declaracao}</p>
<p class="declaracao"><b>{escape(prestador.nome)}</b><br>Profissional autônomo</p>
{controle}
<p class="pequeno">Este recibo comprova o serviço e o pagamento feitos pelo aplicativo. Ele não substitui
a nota fiscal quando ela for obrigatória (por exemplo, quando o cliente é uma empresa). Em caso de dúvida
sobre a sua declaração, consulte um contador.</p>
</div>"""
