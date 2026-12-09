"""
Página pública do perfil do profissional: GET /p/{id}

É o que abre quando alguém toca no link compartilhado pelo app (WhatsApp,
Instagram...). Quem tem o app toca em "Abrir no app"; quem não tem vê o perfil
mesmo assim e fica sabendo onde baixar. Sem login.

Cuidados:
- Mostra SÓ o que o perfil público do app já mostra (nome, cidade, nota,
  serviços). Nunca telefone, e-mail ou endereço.
- Tudo o que a pessoa digitou (nome, bio, título do serviço) passa por
  escape(): um nome como "<script>..." vira texto na tela, e não código que
  rodaria no navegador de quem abriu o link (ataque XSS).
- A página não tem NENHUM JavaScript, e o cabeçalho Content-Security-Policy
  proíbe scripts de vez: mesmo que um escape fosse esquecido, nada rodaria.
- As tags "og:" fazem o WhatsApp mostrar a prévia (foto, nome e nota) do link.
"""
from decimal import Decimal
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, models
from app.html_publico import pagina
from app.database import get_db
from app.routers.prestadores import buscar_prestador_publico, contar_visita

router = APIRouter(tags=["Página pública"])

ESQUEMA_DO_APP = "homeinwork"  # o "scheme" do app.json: homeinwork://prestador/7
MAXIMO_SERVICOS = 6

UNIDADES = {
    models.UnidadePreco.POR_HORA: "por hora",
    models.UnidadePreco.POR_DIA: "por dia",
    models.UnidadePreco.POR_SERVICO: "por serviço",
    models.UnidadePreco.POR_M2: "por m²",
    models.UnidadePreco.SOB_ORCAMENTO: "sob orçamento",
}

def em_reais(valor: Decimal) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def iniciais(nome: str) -> str:
    partes = nome.split()
    return "".join(p[0] for p in (partes[:1] + partes[-1:] if len(partes) > 1 else partes)).upper()


@router.get("/p/{prestador_id}", response_class=HTMLResponse, include_in_schema=False)
def perfil_publico(prestador_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        prestador = buscar_prestador_publico(prestador_id, db)
    except HTTPException:
        return pagina("Perfil não encontrado", """<div class="cartao topo">
<h1>Perfil não encontrado</h1><p class="cinza">Este profissional não está mais disponível no Home In Work.</p>
</div>""", codigo=404)

    contar_visita(db, prestador.id)  # quem abriu o link também é uma visita ao perfil
    servicos = db.scalars(
        select(models.Servico)
        .where(models.Servico.prestador_id == prestador.id, models.Servico.ativo.is_(True))
        .order_by(models.Servico.criado_em.desc(), models.Servico.id.desc())
        .limit(MAXIMO_SERVICOS)
    ).all()

    nome = escape(prestador.nome)
    base = (config.URL_PUBLICA_API or str(request.base_url)).rstrip("/")
    local = f"{prestador.cidade} - {prestador.uf}" if prestador.cidade and prestador.uf else (prestador.cidade or "")
    if prestador.total_avaliacoes:
        media = f"{prestador.media_avaliacoes:.1f}".replace(".", ",")
        plural = "avaliação" if prestador.total_avaliacoes == 1 else "avaliações"
        nota_texto = f"★ {media} ({prestador.total_avaliacoes} {plural})"
    else:
        nota_texto = "Novo no Home In Work"
    concluidos = prestador.servicos_concluidos
    concluidos_texto = f"{concluidos} serviço{'s' if concluidos != 1 else ''} concluído{'s' if concluidos != 1 else ''}"
    categorias = list(dict.fromkeys(s.categoria.nome for s in servicos))[:2]
    resumo = " e ".join(categorias)

    if prestador.foto_perfil:
        foto = f'<img class="foto" src="{escape(prestador.foto_perfil)}" alt="Foto de {nome}">'
        imagem_og = f'<meta property="og:image" content="{escape(base + prestador.foto_perfil)}">'
    else:
        foto = f'<div class="foto" aria-hidden="true">{escape(iniciais(prestador.nome))}</div>'
        imagem_og = ""

    lista = "".join(f"""<div class="servico"><div class="categoria">{escape(s.categoria.nome)}</div>
<div class="titulo">{escape(s.titulo)}</div>
<div class="preco">{"a partir de " if s.unidade_preco == models.UnidadePreco.SOB_ORCAMENTO else ""}{em_reais(s.preco)}
<small>{UNIDADES[s.unidade_preco] if s.unidade_preco != models.UnidadePreco.SOB_ORCAMENTO else "(sob orçamento)"}</small></div></div>"""
                    for s in servicos)

    descricao = f"{resumo + ' · ' if resumo else ''}{local + ' · ' if local else ''}{nota_texto}"
    cabeca = f"""
<meta name="description" content="{escape(descricao)}">
<meta property="og:title" content="{nome} no Home In Work">
<meta property="og:description" content="{escape(descricao)}">
<meta property="og:type" content="profile">{imagem_og}"""

    corpo = f"""<div class="cartao"><div class="topo">{foto}
<h1>{nome}</h1>{'<span class="selo">✓ Perfil verificado</span>' if prestador.verificado else ''}
{f'<p class="cinza">{escape(local)}</p>' if local else ''}
<p class="nota"><b>{escape(nota_texto)}</b></p>
<p class="cinza">{concluidos_texto}</p></div>
{f'<p class="bio">{escape(prestador.bio)}</p>' if prestador.bio else ''}
{f'<h2>Serviços</h2>{lista}' if lista else ''}
<a class="botao" href="{ESQUEMA_DO_APP}://prestador/{prestador.id}">Abrir no app Home In Work</a>
<p class="dica">Para pedir um serviço, use o app Home In Work.<br>Em breve na App Store e no Google Play.</p>
</div>"""
    return pagina(f"{prestador.nome} no Home In Work", corpo, cabeca)
