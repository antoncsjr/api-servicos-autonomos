"""
Envio de e-mails.

Por enquanto, os e-mails NÃO saem de verdade: aparecem no terminal onde a API
está rodando (EMAIL_MODO = "terminal"). Assim dá para testar o "esqueci minha
senha" sem conta em nenhum serviço de e-mail.

Antes de lançar para o público: criar uma conta num serviço de envio (Resend,
Amazon SES, Brevo...) e acrescentar aqui um modo novo que chame esse serviço.
Quem usa esta função não precisa mudar nada.
"""
import logging

from app import config

log = logging.getLogger("home_in_work.email")


def enviar_email(para: str, assunto: str, texto: str) -> None:
    if config.EMAIL_MODO == "terminal":
        # print (e não só log): aparece no terminal do uvicorn mesmo sem configurar logs
        print(f"\n===== E-MAIL (modo terminal) =====\nPara: {para}\nAssunto: {assunto}\n\n{texto}\n==================================\n")
        return
    log.error("EMAIL_MODO desconhecido: %s. E-mail para %s não enviado.", config.EMAIL_MODO, para)
