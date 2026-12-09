"""
Páginas públicas que as lojas de aplicativos exigem (abrem no navegador, sem login):

- GET  /termos                    -> Termos de Uso
- GET  /politica-de-privacidade   -> Política de Privacidade (o que coletamos e para quê)
- GET  /conta/excluir             -> pedir a exclusão da conta SEM o app (Google Play exige)
- POST /conta/excluir             -> manda um link de confirmação para o e-mail da conta
- GET  /conta/excluir/confirmar   -> abre o link: mostra o aviso e o botão "Excluir"
- POST /conta/excluir/confirmar   -> exclui (a mesma anonimização do app)

Por que a exclusão pela web não pede a senha? Página da web que pede senha é
exatamente o que golpistas imitam, e a pessoa pode nem lembrar a senha (é por
isso que ela não usa mais o app). A prova de que a conta é dela é o link no
e-mail da conta: quem manda no e-mail já conseguiria trocar a senha pelo
"esqueci a senha", então a segurança é a mesma do resto do app.

Por que abrir o link NÃO exclui na hora (precisa apertar o botão)? Porque alguns
programas de e-mail e antivírus "abrem" os links sozinhos para conferir se são
perigosos. Se o GET excluísse, a conta sumiria sem a pessoa decidir.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta
from html import escape

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import config, limite, models, textos_legais
from app.database import get_db
from app.email import enviar_email
from app.html_publico import POLITICA_COM_FORMULARIO, pagina
from app.routers.privacidade import anonimizar_conta
from app.schemas import normalizar_email
from app.security import agora_utc

router = APIRouter(tags=["Páginas públicas"])

SEM_CACHE = "no-store"  # páginas com formulário ou link secreto: o navegador não guarda cópia
VALIDAR_EMAIL = TypeAdapter(EmailStr)


def nome_do_dado(chave: str) -> str:
    """'endereco_do_pedido' -> 'Endereco do pedido' (igual ao app)."""
    texto = chave.replace("_", " ")
    return texto[:1].upper() + texto[1:]


@router.get("/termos", include_in_schema=False)
def termos_de_uso():
    itens = "".join(f"<li>{escape(regra)}</li>" for regra in textos_legais.REGRAS_DE_USO)
    corpo = f"""<div class="cartao legal"><h1>Termos de Uso</h1><ol>{itens}</ol>
<p class="cinza">Versão {escape(config.VERSAO_TERMOS)}. Se estes termos mudarem, avisaremos no app antes de valerem.</p>
<p>Veja também a <a href="/politica-de-privacidade">Política de Privacidade</a>.</p></div>"""
    return pagina("Termos de Uso · Home In Work", corpo)


@router.get("/politica-de-privacidade", include_in_schema=False)
def politica_de_privacidade():
    dados = "".join(
        f"<dt>{escape(nome_do_dado(chave))}</dt><dd>{escape(finalidade)}</dd>"
        for chave, finalidade in textos_legais.DADOS_COLETADOS.items()
    )
    direitos = "".join(
        f"<dt>{escape(direito)}</dt><dd>{escape(onde)}</dd>" for direito, onde in textos_legais.DIREITOS
    )
    corpo = f"""<div class="cartao legal"><h1>Política de Privacidade</h1>
<p>Coletamos só o necessário para o app funcionar. Seu e-mail e telefone nunca aparecem no perfil público.</p>
<h2>O que coletamos e para quê</h2><dl>{dados}</dl>
<h2>Seus direitos (LGPD, art. 18)</h2><dl>{direitos}</dl>
<p>Dúvidas sobre seus dados: fale com o encarregado de dados em {escape(config.CONTATO_ENCARREGADO)}.</p>
<p class="cinza">Versão {escape(config.VERSAO_TERMOS)}.</p></div>"""
    return pagina("Política de Privacidade · Home In Work", corpo)


# ---------- Excluir a conta sem o app ----------
def _hash_do_link(token: str) -> str:
    # Guardamos só o hash: quem lesse o banco não conseguiria montar o link
    return hmac.new(config.SECRET_KEY.encode(), f"exclusao:{token}".encode(), hashlib.sha256).hexdigest()


def _pagina_excluir(mensagem: str = "", erro: bool = False, codigo: int = 200):
    aviso = f'<p class="aviso{" erro" if erro else ""}">{escape(mensagem)}</p>' if mensagem else ""
    corpo = f"""<div class="cartao legal"><h1>Excluir minha conta</h1>
<p>Pelo app: <b>Perfil › Privacidade e dados › Excluir conta</b>.</p>
<p>Sem o app: digite o e-mail da sua conta. Mandamos um link para ele, e a conta só é excluída
depois que você abrir o link e confirmar.</p>{aviso}
<form method="post" action="/conta/excluir">
<label for="email">E-mail da conta</label>
<input id="email" name="email" type="email" required maxlength="255" autocomplete="email">
<button type="submit">Mandar o link de confirmação</button></form>
<h2>O que acontece</h2>
<p>Apagamos seu nome, e-mail, telefone, cidade, fotos, endereços dos pedidos e o texto das suas mensagens.
Ficam, sem o seu nome, só os registros que a lei manda guardar (pagamentos) e as denúncias,
para a segurança de outras pessoas.</p>
<p class="cinza">Se você tiver um pedido em andamento, ou dinheiro de serviço a caminho, a exclusão espera ele terminar.</p>
</div>"""
    return pagina("Excluir conta · Home In Work", corpo, codigo=codigo,
                  politica=POLITICA_COM_FORMULARIO, cache=SEM_CACHE)


@router.get("/conta/excluir", include_in_schema=False)
def pagina_excluir_conta():
    return _pagina_excluir()


@router.post("/conta/excluir", include_in_schema=False)
def pedir_exclusao(request: Request, email: str = Form(""), db: Session = Depends(get_db)):
    try:
        email = str(VALIDAR_EMAIL.validate_python(normalizar_email(email)))
    except ValidationError:
        return _pagina_excluir("Digite um e-mail válido.", erro=True, codigo=422)
    try:
        limite.consumir("exclusao-web-ip", limite.ip_de(request), limite.EXCLUSAO_WEB_POR_IP)
        limite.consumir("exclusao-web-email", email, limite.EXCLUSAO_WEB_POR_EMAIL)
    except HTTPException as e:
        return _pagina_excluir(e.detail, erro=True, codigo=e.status_code)

    usuario = db.scalar(
        select(models.Usuario).where(models.Usuario.email == email, models.Usuario.anonimizado_em.is_(None))
    )
    if usuario is not None:
        # Um link novo cancela os anteriores: só o último e-mail vale
        db.execute(
            update(models.PedidoExclusaoConta)
            .where(models.PedidoExclusaoConta.usuario_id == usuario.id,
                   models.PedidoExclusaoConta.usado_em.is_(None))
            .values(usado_em=agora_utc())
        )
        token = secrets.token_urlsafe(32)
        db.add(models.PedidoExclusaoConta(
            usuario_id=usuario.id,
            token_hash=_hash_do_link(token),
            expira_em=agora_utc() + timedelta(minutes=config.MINUTOS_VALIDADE_LINK_EXCLUSAO),
        ))
        db.commit()
        base = (config.URL_PUBLICA_API or str(request.base_url)).rstrip("/")
        enviar_email(
            usuario.email,
            "Confirme a exclusão da sua conta no Home In Work",
            "Recebemos um pedido para excluir a sua conta do Home In Work.\n\n"
            f"Para confirmar, abra o link abaixo (ele vale {config.MINUTOS_VALIDADE_LINK_EXCLUSAO} minutos):\n"
            f"{base}/conta/excluir/confirmar?t={token}\n\n"
            "Se não foi você, ignore este e-mail: sem abrir o link e confirmar, nada acontece.",
        )
    # A MESMA resposta exista a conta ou não: a página não pode virar um jeito de
    # descobrir quais e-mails têm conta no Home In Work
    return _pagina_excluir(
        "Se existe uma conta com esse e-mail, mandamos um link para ele. "
        "Abra o link em até 30 minutos para confirmar. Confira também o spam."
    )


def _pedido_valido(db: Session, token: str) -> models.PedidoExclusaoConta | None:
    if not token or len(token) > 100:
        return None
    pedido = db.scalar(
        select(models.PedidoExclusaoConta).where(models.PedidoExclusaoConta.token_hash == _hash_do_link(token))
    )
    if pedido is None or pedido.usado_em is not None or pedido.expira_em < agora_utc():
        return None
    usuario = db.get(models.Usuario, pedido.usuario_id)
    if usuario is None or usuario.anonimizado_em is not None:
        return None
    return pedido


def _link_invalido():
    corpo = """<div class="cartao legal"><h1>Link inválido ou expirado</h1>
<p>Este link já foi usado, passou dos 30 minutos ou foi trocado por um mais novo.</p>
<a class="botao" href="/conta/excluir">Pedir um link novo</a></div>"""
    return pagina("Link inválido · Home In Work", corpo, codigo=400, cache=SEM_CACHE)


@router.get("/conta/excluir/confirmar", include_in_schema=False)
def ver_confirmacao(t: str = "", db: Session = Depends(get_db)):
    if _pedido_valido(db, t) is None:
        return _link_invalido()
    corpo = f"""<div class="cartao legal"><h1>Excluir sua conta?</h1>
<p class="aviso erro">Seus dados pessoais serão apagados e <b>isso não pode ser desfeito</b>.
Você sai de todos os aparelhos.</p>
<form method="post" action="/conta/excluir/confirmar">
<input type="hidden" name="t" value="{escape(t)}">
<button class="perigo" type="submit">Excluir minha conta</button></form>
<p class="dica">Mudou de ideia? É só fechar esta página.</p></div>"""
    return pagina("Confirmar exclusão · Home In Work", corpo,
                  politica=POLITICA_COM_FORMULARIO, cache=SEM_CACHE)


@router.post("/conta/excluir/confirmar", include_in_schema=False)
def confirmar_exclusao(t: str = Form(""), db: Session = Depends(get_db)):
    pedido = _pedido_valido(db, t)
    if pedido is None:
        return _link_invalido()
    usuario = db.get(models.Usuario, pedido.usuario_id)
    pedido.usado_em = agora_utc()  # vai junto no mesmo commit da exclusão
    try:
        anonimizar_conta(db, usuario)
    except HTTPException as e:
        db.rollback()  # o link continua valendo: a pessoa resolve o pedido e tenta de novo
        corpo = f"""<div class="cartao legal"><h1>Ainda não dá para excluir</h1>
<p class="aviso erro">{escape(e.detail)}</p>
<p>Abra o app para terminar o que está em andamento, ou fale com a gente pelo app em
<b>Perfil › Ajuda e contato</b>.</p></div>"""
        return pagina("Ainda não dá para excluir · Home In Work", corpo, codigo=e.status_code, cache=SEM_CACHE)
    corpo = """<div class="cartao legal"><h1>Conta excluída</h1>
<p>Seus dados pessoais foram apagados do Home In Work. Se quiser voltar um dia, é só criar uma conta nova.</p></div>"""
    return pagina("Conta excluída · Home In Work", corpo, cache=SEM_CACHE)
