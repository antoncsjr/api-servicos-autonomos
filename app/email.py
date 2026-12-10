"""
Envio de e-mails.

Dois modos (config.EMAIL_MODO, no .env):
- "terminal" (padrão): o e-mail NÃO sai; aparece no terminal onde a API está
  rodando. Dá para testar o "esqueci minha senha" sem conta em nenhum serviço.
- "smtp": sai de verdade, por um serviço de envio (Brevo, Amazon SES, Resend,
  Gmail...). Todos falam SMTP, o "idioma" padrão do e-mail, e o Python já sabe
  falar SMTP (smtplib): não precisamos instalar nada.

O envio roda numa "thread" separada: falar com o servidor de e-mail pode levar
alguns segundos, e a pessoa não deve ficar esperando a tela do app. Se falhar,
fica registrado no log (sem a senha do SMTP, nunca).

Quem usa enviar_email(para, assunto, texto) não precisa saber qual modo está ligado.
"""
import logging
import smtplib
import ssl
import threading
from email.message import EmailMessage
from html import escape

from app import config, marca

log = logging.getLogger("home_in_work.email")


def enviar_email(para: str, assunto: str, texto: str) -> None:
    if config.EMAIL_MODO == "terminal":
        # print (e não só log): aparece no terminal do uvicorn mesmo sem configurar logs
        print(f"\n===== E-MAIL (modo terminal) =====\nPara: {para}\nAssunto: {assunto}\n\n{texto}\n==================================\n")
        return
    if config.EMAIL_MODO == "smtp":
        mensagem = montar_mensagem(para, assunto, texto)
        despachar(mensagem)
        return
    log.error("EMAIL_MODO desconhecido: %s. E-mail para %s não enviado.", config.EMAIL_MODO, para)


def montar_mensagem(para: str, assunto: str, texto: str) -> EmailMessage:
    mensagem = EmailMessage()
    mensagem["From"] = f"Home In Work <{config.EMAIL_REMETENTE}>"
    mensagem["To"] = para
    mensagem["Subject"] = assunto
    mensagem.set_content(texto)  # texto simples (UTF-8): acentos chegam certos
    # Versão "bonita", com a logo: o programa de e-mail mostra esta e, se não
    # souber mostrar HTML, fica com o texto acima. A logo vai ANEXADA à mensagem
    # (cid:logo), e não como link: aparece mesmo sem a pessoa liberar imagens
    # da internet, e não denuncia a ninguém quando o e-mail foi aberto.
    mensagem.add_alternative(versao_html(texto), subtype="html")
    mensagem.get_payload()[1].add_related(marca.LOGO_PNG, "image", "png", cid="<logo>")
    return mensagem


def versao_html(texto: str) -> str:
    """O mesmo texto, com a logo e o nome em cima. escape(): nada do texto vira código."""
    corpo = escape(texto).replace("\n", "<br>")
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"></head><body style="margin:0;background:#F4F5F8;
font-family:-apple-system,'Segoe UI',Roboto,Arial,sans-serif;color:#1B2230">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:#fff;border-radius:16px">
<tr><td style="background:#0F1E3D;border-radius:16px 16px 0 0;padding:12px 8px">
<!-- Três células: [logo | nome | vazia]. As de fora têm a mesma largura: o NOME fica no centro -->
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="table-layout:fixed"><tr>
<td width="28%" align="right" style="padding-right:10px"><img src="cid:logo" width="40" height="40" alt=""
style="display:block;border-radius:10px"></td>
<td align="center" style="color:#fff;font-size:20px;font-weight:700;white-space:nowrap">home
<span style="color:#E5A93B">in</span> work</td>
<td width="28%" style="padding-left:10px"></td></tr></table></td></tr>
<tr><td style="padding:22px 24px;font-size:16px;line-height:1.55">{corpo}</td></tr>
<tr><td style="padding:0 24px 20px;color:#8A92A3;font-size:12px">Home In Work · {marca.SLOGAN}</td></tr>
</table></td></tr></table></body></html>"""


def despachar(mensagem: EmailMessage) -> None:
    """Envia em segundo plano. (Nos testes, esta função é trocada ou chamada direto.)"""
    threading.Thread(target=enviar_por_smtp, args=(mensagem,), name="email", daemon=True).start()


def enviar_por_smtp(mensagem: EmailMessage) -> bool:
    """Conecta, liga a criptografia, faz login e manda. Devolve se deu certo."""
    try:
        contexto = ssl.create_default_context()  # confere o certificado do servidor
        if config.SMTP_PORTA == 465:
            # Porta 465: a conexão já nasce criptografada
            servidor = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORTA, context=contexto, timeout=20)
        else:
            # Porta 587 (a mais comum): começa aberta e o STARTTLS liga a criptografia
            # ANTES do login. Sem isso, a senha do SMTP viajaria aberta pela internet.
            servidor = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORTA, timeout=20)
            servidor.starttls(context=contexto)
        with servidor:
            servidor.login(config.SMTP_USUARIO, config.SMTP_SENHA)
            servidor.send_message(mensagem)
        return True
    except (smtplib.SMTPException, OSError) as erro:
        # Só o tipo do erro e o destinatário: a mensagem pode ter código de
        # recuperação de senha, e o log não é lugar para isso
        log.error("Falha ao enviar e-mail para %s: %s", mensagem["To"], type(erro).__name__)
        return False
