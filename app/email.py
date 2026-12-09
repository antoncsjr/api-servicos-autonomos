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

from app import config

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
    return mensagem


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
