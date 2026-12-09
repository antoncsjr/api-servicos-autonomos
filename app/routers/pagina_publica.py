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
from app.database import get_db
from app.routers.prestadores import buscar_prestador_publico, contar_visita

router = APIRouter(tags=["Página pública"])

ESQUEMA_DO_APP = "homeinwork"  # o "scheme" do app.json: homeinwork://prestador/7
MAXIMO_SERVICOS = 6

# Sem scripts, sem iframes, sem formulários: só o estilo da própria página e
# imagens do próprio servidor (a foto de perfil fica em /uploads)
POLITICA = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

UNIDADES = {
    models.UnidadePreco.POR_HORA: "por hora",
    models.UnidadePreco.POR_DIA: "por dia",
    models.UnidadePreco.POR_SERVICO: "por serviço",
    models.UnidadePreco.POR_M2: "por m²",
    models.UnidadePreco.SOB_ORCAMENTO: "sob orçamento",
}

ESTILO = """
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,system-ui,"Segoe UI",Roboto,sans-serif;background:#F4F5F8;color:#1B2230}
header{background:#0F1E3D;color:#fff;padding:14px 20px;font-weight:700;letter-spacing:.3px}
header span{color:#E5A93B}
main{max-width:480px;margin:0 auto;padding:20px}
.cartao{background:#fff;border-radius:18px;padding:22px;box-shadow:0 1px 3px rgba(15,30,61,.08)}
.topo{text-align:center}
.foto{width:96px;height:96px;border-radius:50%;object-fit:cover;background:#1F2F55;color:#E5A93B;
  display:inline-flex;align-items:center;justify-content:center;font-size:34px;font-weight:700}
h1{font-size:24px;margin:12px 0 4px}
.selo{display:inline-block;background:#FBF1DD;color:#8A5A0B;border-radius:999px;padding:4px 10px;font-size:13px;font-weight:600}
.cinza{color:#5C6577;font-size:14px;margin:6px 0}
.nota{font-size:16px;margin:8px 0}.nota b{color:#B7801A}
.bio{line-height:1.5;margin:18px 0 0;white-space:pre-line}
h2{font-size:17px;margin:26px 0 10px}
.servico{border:1px solid #E3E6EC;border-radius:14px;padding:14px;margin-bottom:10px}
.categoria{font-size:12px;font-weight:700;color:#B7801A;text-transform:uppercase;letter-spacing:.5px}
.titulo{font-weight:700;font-size:16px;margin:4px 0}
.preco{font-weight:700}.preco small{font-weight:400;color:#5C6577}
.botao{display:block;text-align:center;text-decoration:none;font-weight:700;font-size:17px;
  border-radius:14px;padding:16px;margin-top:18px;background:#0F1E3D;color:#fff}
.dica{text-align:center;color:#5C6577;font-size:13px;margin:12px 0 0;line-height:1.5}
footer{text-align:center;color:#8A92A3;font-size:12px;padding:24px}
"""


def em_reais(valor: Decimal) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def iniciais(nome: str) -> str:
    partes = nome.split()
    return "".join(p[0] for p in (partes[:1] + partes[-1:] if len(partes) > 1 else partes)).upper()


def pagina(titulo: str, corpo: str, cabeca_extra: str = "", codigo: int = 200) -> HTMLResponse:
    html = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(titulo)}</title>{cabeca_extra}<style>{ESTILO}</style></head>
<body><header>Home <span>In</span> Work</header><main>{corpo}</main>
<footer>Home In Work · profissionais autônomos perto de você</footer></body></html>"""
    return HTMLResponse(html, status_code=codigo, headers={
        "Content-Security-Policy": POLITICA,
        # O perfil muda (nota, serviços): o navegador pode guardar só por 5 minutos
        "Cache-Control": "public, max-age=300",
    })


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
