"""
A "casca" das páginas públicas (abrem no navegador, sem login): perfil
compartilhado (/p/{id}), Termos, Política de Privacidade e pedido de exclusão
de conta. Todas com o mesmo visual e as mesmas proteções.

Proteções:
- Nenhuma página tem JavaScript, e o cabeçalho Content-Security-Policy proíbe
  scripts de vez: mesmo que um texto digitado por alguém escapasse do escape(),
  nada rodaria no navegador de quem abriu (ataque XSS).
- frame-ancestors 'none': ninguém consegue "embutir" a página num site falso
  para enganar a pessoa a clicar no botão (ataque clickjacking).
"""
from html import escape

from fastapi.responses import HTMLResponse

from app.marca import LOGO_DATA_URI, NOME_HTML

# Sem scripts, sem iframes, sem formulários: só o estilo da própria página e
# imagens do próprio servidor (a foto de perfil fica em /uploads)
POLITICA = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

# A página de exclusão de conta tem formulário: ele pode mandar dados SÓ para
# este mesmo servidor ('self'), nunca para outro site
POLITICA_COM_FORMULARIO = POLITICA.replace("form-action 'none'", "form-action 'self'")

ESTILO = """
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,system-ui,"Segoe UI",Roboto,sans-serif;background:#F4F5F8;color:#1B2230}
/* Três colunas: [logo | nome | vazia]. As duas de fora têm a mesma largura,
   então o NOME fica no centro exato, e a logo encosta nele pela esquerda */
header{background:#0F1E3D;color:#fff;padding:10px 20px;font-weight:700;font-size:18px;letter-spacing:.3px;
  display:grid;grid-template-columns:1fr auto 1fr;align-items:center}
header img{width:36px;height:36px;border-radius:9px;justify-self:end;margin-right:10px}
.in{color:#E5A93B}
.doc-marca{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);align-items:center;text-align:center;
  padding-bottom:14px;margin-bottom:16px;border-bottom:2px solid #E5A93B}
.doc-marca img{border-radius:12px;justify-self:end;margin-right:12px}
.doc-marca .doc-slogan{grid-column:1/-1;margin-top:6px}
.doc-nome{font-size:22px;font-weight:700;color:#0F1E3D;letter-spacing:.3px}
.doc-nome .in{color:#C9932E}
.doc-slogan{color:#5C6577;font-size:12px}
.doc-titulo{font-size:22px;margin:0}
.doc-sub{color:#5C6577;font-size:14px;margin:4px 0 18px}
/* Impressão e PDF: some a barra azul e o rodapé com links; a marca do documento fica */
@media print{header,footer{display:none}body{background:#fff}main{padding:0}.cartao{box-shadow:none}}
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
LEGAL = """
.legal h1{font-size:24px;margin:0 0 14px}.legal h2{margin-top:24px}
.legal ol{padding-left:22px;line-height:1.55}.legal li{margin-bottom:10px}
.legal dt{font-weight:700;margin-top:12px}.legal dd{margin:2px 0 0;line-height:1.5;color:#323A4A}
.legal p{line-height:1.55}
label{display:block;font-weight:600;margin:16px 0 6px}
input[type=email]{width:100%;font-size:17px;padding:14px;border:1px solid #C9CED8;border-radius:12px}
button{width:100%;border:0;cursor:pointer;font-weight:700;font-size:17px;border-radius:14px;padding:16px;
  margin-top:18px;background:#0F1E3D;color:#fff}
button.perigo{background:#B42318}
.aviso{background:#FBF1DD;border-radius:12px;padding:12px 14px;line-height:1.5;color:#5B3B07}
.erro{background:#FDECEA;color:#8C1D18}
footer a{color:#5C6577}
"""

RODAPE = (
    'Home In Work · profissionais autônomos perto de você<br>'
    '<a href="/termos">Termos de Uso</a> · <a href="/politica-de-privacidade">Privacidade</a> · '
    '<a href="/conta/excluir">Excluir conta</a>'
)


def pagina(
    titulo: str, corpo: str, cabeca_extra: str = "", codigo: int = 200,
    politica: str = POLITICA, cache: str = "public, max-age=300",
) -> HTMLResponse:
    html = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(titulo)}</title>{cabeca_extra}<style>{ESTILO}{LEGAL}</style></head>
<body><header><img src="{LOGO_DATA_URI}" alt=""><span>{NOME_HTML}</span><span></span></header><main>{corpo}</main>
<footer>{RODAPE}</footer></body></html>"""
    return HTMLResponse(html, status_code=codigo, headers={
        "Content-Security-Policy": politica,
        "Cache-Control": cache,
        # Não manda o endereço desta página (que pode ter o link secreto de
        # exclusão) para nenhum outro site
        "Referrer-Policy": "no-referrer",
    })
