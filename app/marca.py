"""
A marca Home In Work (a logo e o nome) nos documentos que a API monta:
páginas públicas, recibo, relatório do mês e e-mails.

A logo é a mesma do ícone do app (a casa com as ferramentas), reduzida para
192x192 em app/dados/logo.png (gerada de assets/icon.png do app).

Por que a logo vai "dentro" da página (data:...) e não como um link para um
arquivo? O recibo e o relatório viram PDF no celular, a partir do texto da
página: um link para "/logo.png" não teria de onde carregar. Embutida, ela
aparece sempre, no navegador, no PDF e impressa.
"""
import base64
from pathlib import Path

LOGO_PNG = (Path(__file__).parent / "dados" / "logo.png").read_bytes()
LOGO_DATA_URI = "data:image/png;base64," + base64.b64encode(LOGO_PNG).decode("ascii")

# O nome como no app: tudo minúsculo, com o "in" dourado
NOME_HTML = 'home <span class="in">in</span> work'
SLOGAN = "profissionais autônomos perto de você"


def cabecalho_do_documento(titulo: str, subtitulo: str = "") -> str:
    """
    O topo do recibo e do relatório: logo, nome e o título do documento.
    É a parte que fica no PDF (a barra azul da página some na impressão).
    O nome fica no centro; a logo, encostada à esquerda (o <span> vazio do fim
    equilibra a coluna da logo: veja .doc-marca em html_publico.py).
    """
    sub = f'<p class="doc-sub">{subtitulo}</p>' if subtitulo else ""
    return f"""<div class="doc-marca">
<img src="{LOGO_DATA_URI}" alt="Home In Work" width="48" height="48">
<div class="doc-nome">{NOME_HTML}</div><span></span>
<div class="doc-slogan">{SLOGAN}</div>
</div>
<h1 class="doc-titulo">{titulo}</h1>{sub}"""
