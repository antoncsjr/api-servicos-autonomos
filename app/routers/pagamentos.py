"""
Endpoints de pagamento.

O caminho do dinheiro:
  1. Cliente: POST /pedidos/{id}/pagamento  -> recebe um link para pagar
  2. Cliente paga NO INTERMEDIADOR (nunca no nosso app: não vemos cartão nem Pix)
  3. Intermediador -> POST /pagamentos/webhook/{provedor}, aviso ASSINADO
     (ou, sem webhook, o app pede POST /pedidos/{id}/pagamento/verificar e a
     API pergunta ao intermediador; o app nunca diz "paguei")
  4. API confere tudo e marca como RETIDO; o código de início aparece
  5. Pedido concluído -> repassado à conta de recebimento do prestador;
     cancelado -> devolvido ao cliente

As regras e as conferências ficam em app/pagamentos.py.
"""
import json
from decimal import Decimal
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.pagamentos import (
    AvisoInvalido, ErroProvedor, aplicar_pagamento_aprovado, assinar, em_lancamento, motivo_sem_cartao, processar_aviso,
    provedor_atual, taxa_atual, taxa_do_cartao,
)
from app.regras_pedido import CLIENTE
from app.routers.pedidos import buscar_pedido_do_usuario, exigir_papel, para_resposta

router = APIRouter(tags=["Pagamentos"])


@router.get("/pagamentos/taxa", response_model=schemas.TaxaPlataforma)
def ver_taxa():
    """Taxa atual do Home In Work. O app usa para mostrar ao prestador quanto ele recebe."""
    lancamento = em_lancamento()
    return schemas.TaxaPlataforma(
        percentual=taxa_atual(),
        minimo=config.TAXA_MINIMA,
        descricao="Descontada do valor que o prestador recebe. O cliente paga o preço anunciado.",
        lancamento_ate=config.TAXA_LANCAMENTO_ATE if lancamento else None,
        percentual_depois=config.TAXA_PLATAFORMA_PERCENTUAL if lancamento else None,
    )


@router.get("/pedidos/{pedido_id}/pagamento/opcoes", response_model=list[schemas.OpcaoPagamento])
def opcoes_de_pagamento(
    pedido_id: int,
    cliente: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    As formas de pagar este pedido, com o TOTAL de cada uma, para o cliente escolher
    sabendo quanto vai pagar. No cartão, a taxa do cartão (custo do intermediador)
    é paga pelo cliente; no Pix ou boleto, não há taxa extra. Com o cartão
    desligado (CARTAO_LIGADO=0), só aparece o Pix ou boleto.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, cliente, db)
    exigir_papel(pedido, cliente, CLIENTE)
    preco = pedido.preco_no_pedido
    opcoes = [schemas.OpcaoPagamento(forma="pix_boleto", titulo="Pix ou boleto", total=preco)]
    if not config.CARTAO_LIGADO:
        return opcoes
    taxa_cartao = taxa_do_cartao(preco)
    motivo = motivo_sem_cartao(preco)
    return opcoes + [
        schemas.OpcaoPagamento(
            forma="cartao", titulo="Cartão de crédito ou débito", total=preco + taxa_cartao,
            taxa_cartao=taxa_cartao, disponivel=motivo is None, motivo=motivo,
        ),
    ]


@router.post("/pedidos/{pedido_id}/pagamento", response_model=schemas.CobrancaResposta)
def pagar_pedido(
    pedido_id: int,
    request: Request,
    dados: schemas.PagamentoCriar | None = None,
    cliente: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O cliente quer pagar: criamos a cobrança no intermediador e devolvemos o link.
    Repare que o app NÃO manda valor nenhum: o valor sai do pedido, aqui no servidor.
    Chamar de novo devolve a MESMA cobrança (nunca cobra duas vezes).
    """
    pedido = buscar_pedido_do_usuario(pedido_id, cliente, db)
    exigir_papel(pedido, cliente, CLIENTE)  # quem paga é quem contratou
    if pedido.status != models.StatusPedido.ACEITO:
        raise HTTPException(status.HTTP_409_CONFLICT, "O pagamento é feito depois que o profissional aceita o pedido")

    forma = dados.forma if dados else "pix_boleto"
    if forma == "cartao" and (motivo := motivo_sem_cartao(pedido.preco_no_pedido)):
        raise HTTPException(status.HTTP_409_CONFLICT, motivo)

    provedor = provedor_atual()
    pagamento = pedido.pagamento
    if pagamento is not None and pagamento.status != models.StatusPagamento.AGUARDANDO:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este pedido já foi pago")
    if pagamento is not None and pagamento.forma != forma:
        # Mudou de ideia (ex.: ia pagar no Pix e quer o cartão): APAGA a cobrança antiga
        # antes de criar a nova. Se não der para apagar, não cria outra: dois links
        # valendo ao mesmo tempo poderiam ser pagos os dois.
        try:
            provedor.cancelar(pagamento)
        except ErroProvedor as erro:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Não foi possível trocar a forma de pagamento: {erro}")
        db.delete(pagamento)
        db.commit()
        db.refresh(pedido)
        pagamento = None
    # Pedido aceito antes de ligar o Asaas: o dinheiro não teria para onde ir
    if pagamento is None and provedor.exige_conta_recebimento and not pedido.prestador.asaas_wallet_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "O profissional ainda está ativando a conta para receber. Tente de novo mais tarde.",
        )

    if pagamento is None:
        cpf = dados.cpf if dados else None
        if provedor.precisa_cpf(cliente) and not cpf:
            # 428 = "falta uma coisa antes": o app entende e pede o CPF à pessoa
            raise HTTPException(
                status.HTTP_428_PRECONDITION_REQUIRED,
                "Para pagar, informe seu CPF. Ele vai só para o intermediador de pagamento.",
            )
        try:
            provedor.preparar_cliente(cliente, cpf)
            db.commit()  # o número de cliente fica salvo mesmo se a cobrança falhar
        except ErroProvedor as erro:
            db.rollback()
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"O intermediador recusou: {erro}")

        # No cartão, o cliente paga também a taxa do cartão. A taxa do Home In Work
        # (valor_taxa) e o que o profissional recebe NÃO mudam: são sobre o preço.
        taxa_cartao = taxa_do_cartao(pedido.preco_no_pedido) if forma == "cartao" else Decimal("0")
        pagamento = models.Pagamento(
            pedido=pedido,
            provedor=provedor.nome,
            forma=forma,
            valor_taxa_cartao=taxa_cartao,
            valor=pedido.preco_no_pedido + taxa_cartao,
            valor_taxa=pedido.valor_taxa,
            valor_prestador=pedido.valor_prestador,
            status=models.StatusPagamento.AGUARDANDO,
        )
        try:
            pagamento.id_externo = provedor.criar_cobranca(pagamento)
        except ErroProvedor as erro:
            db.rollback()
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Não foi possível criar a cobrança: {erro}")
        db.add(pagamento)
        db.commit()
        db.refresh(pedido)

    # Endereço público FIXO quando configurado: o request.base_url vem do cabeçalho
    # "Host", que quem chama pode inventar (e o link apontaria para outro site)
    link = provedor.link_pagamento(pagamento, config.URL_PUBLICA_API or str(request.base_url))
    return schemas.CobrancaResposta(link_pagamento=link, pedido=para_resposta(pedido, cliente))


@router.post("/pedidos/{pedido_id}/pagamento/verificar", response_model=schemas.PedidoResposta)
def verificar_pagamento(
    pedido_id: int,
    cliente: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O cliente voltou da página de pagamento: a API PERGUNTA ao intermediador
    (com a chave secreta dela) se a cobrança foi paga. O app não diz "paguei":
    quem responde é o intermediador. Útil quando o webhook não chega (ex.: a
    API rodando no seu computador, sem endereço público).
    """
    pedido = buscar_pedido_do_usuario(pedido_id, cliente, db)
    exigir_papel(pedido, cliente, CLIENTE)
    pagamento = pedido.pagamento
    provedor = provedor_atual()
    if (pagamento is not None and pagamento.status == models.StatusPagamento.AGUARDANDO
            and pagamento.provedor == provedor.nome):
        try:
            aviso = provedor.consultar(pagamento)
        except ErroProvedor as erro:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Não foi possível consultar o pagamento: {erro}")
        if aviso is not None and aviso.evento == "aprovado":
            try:
                aplicar_pagamento_aprovado(db, pagamento, aviso.valor)
            except AvisoInvalido as erro:
                raise HTTPException(status.HTTP_409_CONFLICT, str(erro))
        db.refresh(pedido)
    return para_resposta(pedido, cliente)


@router.post("/pagamentos/webhook/{provedor}", include_in_schema=False)
async def receber_aviso(
    provedor: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Rota que SÓ o intermediador chama. Não tem login (quem chama é um servidor,
    não uma pessoa): a segurança é conferida pelo intermediador escolhido
    (simulado: assinatura no cabeçalho X-Assinatura; Asaas: o token no
    cabeçalho asaas-access-token).
    """
    if provedor != config.PROVEDOR_PAGAMENTO:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    corpo = await request.body()  # o texto EXATO, byte a byte: é ele que foi assinado
    try:
        aviso = provedor_atual().ler_aviso(request.headers, corpo)
        processar_aviso(db, aviso)
    except AvisoInvalido as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro))
    return {"recebido": True}


# ---------------------------------------------------------------------------
# Tela de pagamento do intermediador SIMULADO
# (faz o papel da página do Mercado Pago/Asaas; some quando o provedor for outro)
# ---------------------------------------------------------------------------
def buscar_cobranca_simulada(id_externo: str, db: Session) -> models.Pagamento:
    if config.PROVEDOR_PAGAMENTO != "simulado":
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    pagamento = db.scalar(select(models.Pagamento).where(models.Pagamento.id_externo == id_externo))
    if pagamento is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cobrança não encontrada")
    return pagamento


def pagina(titulo: str, corpo: str) -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(titulo)}</title>
<style>body{{font-family:-apple-system,system-ui,sans-serif;max-width:420px;margin:40px auto;padding:0 20px;color:#222}}
.caixa{{border:1px solid #ddd;border-radius:16px;padding:20px}}.valor{{font-size:36px;font-weight:700;margin:8px 0}}
button{{width:100%;padding:16px;font-size:17px;font-weight:600;border:0;border-radius:12px;background:#11705A;color:#fff}}
.aviso{{background:#FAEEDA;color:#854F0B;border-radius:10px;padding:10px;font-size:14px;margin-bottom:16px}}</style>
</head><body><div class="aviso">Pagamento SIMULADO, para testes. Nenhum dinheiro de verdade é cobrado.</div>
<div class="caixa">{corpo}</div></body></html>""")


def em_reais(valor: Decimal) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


@router.get("/pagamentos/simulado/{id_externo}", include_in_schema=False)
def tela_pagamento_simulado(id_externo: str, db: Session = Depends(get_db)):
    pagamento = buscar_cobranca_simulada(id_externo, db)
    if pagamento.status != models.StatusPagamento.AGUARDANDO:
        return pagina("Pagamento", "<h2>Esta cobrança já foi paga ou cancelada.</h2><p>Pode voltar ao app.</p>")
    servico = escape(pagamento.pedido.servico.titulo)
    return pagina("Pagar", f"""<p>Home In Work · pedido nº {pagamento.pedido_id}</p><p>{servico}</p>
<div class="valor">{em_reais(pagamento.valor)}</div><p>{"Cartão de crédito ou débito" if pagamento.forma == "cartao" else "Pix"} (simulado)</p>
<form method="post"><button type="submit">Pagar agora</button></form>""")


@router.post("/pagamentos/simulado/{id_externo}", include_in_schema=False)
def confirmar_pagamento_simulado(id_externo: str, db: Session = Depends(get_db)):
    """
    O "banco de mentira" aprovou: montamos o aviso EXATAMENTE como um
    intermediador de verdade mandaria (assinado) e passamos pela mesma porta
    de entrada (processar_aviso), com todas as conferências.
    """
    pagamento = buscar_cobranca_simulada(id_externo, db)
    aviso = json.dumps({"id_externo": id_externo, "evento": "pagamento_aprovado", "valor": str(pagamento.valor)})
    corpo = aviso.encode()
    try:
        provedor = provedor_atual()
        processar_aviso(db, provedor.ler_aviso({"x-assinatura": assinar(corpo)}, corpo))
    except AvisoInvalido as erro:
        return pagina("Pagamento", f"<h2>Não deu certo</h2><p>{escape(str(erro))}</p>")
    return pagina("Pago", "<h2>Pagamento aprovado ✅</h2><p>O valor fica guardado com segurança até o "
                          "serviço ser concluído. Pode voltar ao app.</p>")
