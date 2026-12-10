"""
E-mail pelo modo "smtp". Nada sai de verdade: trocamos o smtplib por um
servidor "de mentira" que só anota o que aconteceu.
- liga a criptografia (STARTTLS) ANTES do login: a senha nunca viaja aberta;
- na porta 465 a conexão já nasce criptografada (SMTP_SSL);
- se o servidor falhar, nada quebra e o log não leva o conteúdo do e-mail;
- em produção, faltar algum dado do SMTP aparece na lista de problemas.
"""
import smtplib

import pytest

from app import config
from app import email as modulo_email


class ServidorFalso:
    instancias = []

    def __init__(self, host, porta, timeout=None, context=None):
        self.host, self.porta, self.passos, self.enviadas = host, porta, [], []
        ServidorFalso.instancias.append(self)

    def starttls(self, context=None):
        self.passos.append("starttls")

    def login(self, usuario, senha):
        self.passos.append("login")

    def send_message(self, mensagem):
        self.passos.append("enviar")
        self.enviadas.append(mensagem)

    def __enter__(self):
        return self

    def __exit__(self, *erro):
        self.passos.append("sair")


@pytest.fixture
def smtp(monkeypatch):
    ServidorFalso.instancias = []
    monkeypatch.setattr(smtplib, "SMTP", ServidorFalso)
    monkeypatch.setattr(smtplib, "SMTP_SSL", ServidorFalso)
    monkeypatch.setattr(config, "EMAIL_MODO", "smtp")
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.exemplo.com")
    monkeypatch.setattr(config, "SMTP_PORTA", 587)
    monkeypatch.setattr(config, "SMTP_USUARIO", "usuario")
    monkeypatch.setattr(config, "SMTP_SENHA", "senha-de-teste")
    monkeypatch.setattr(config, "EMAIL_REMETENTE", "nao-responda@exemplo.com")
    # Sem thread nos testes: envia na hora, para dar para conferir
    monkeypatch.setattr(modulo_email, "despachar", modulo_email.enviar_por_smtp)
    return ServidorFalso


def test_envia_com_criptografia_antes_do_login(smtp):
    modulo_email.enviar_email("ana@teste.com", "Seu código", "Código: 123456. Coração com acento.")
    servidor = smtp.instancias[0]
    assert (servidor.host, servidor.porta) == ("smtp.exemplo.com", 587)
    assert servidor.passos == ["starttls", "login", "enviar", "sair"]
    mensagem = servidor.enviadas[0]
    assert mensagem["To"] == "ana@teste.com"
    assert mensagem["Subject"] == "Seu código"
    assert mensagem["From"] == "Home In Work <nao-responda@exemplo.com>"
    assert "Coração" in mensagem.get_body(preferencelist=("plain",)).get_content()


def test_email_tem_versao_com_a_logo_anexada():
    mensagem = modulo_email.montar_mensagem("ana@teste.com", "Código", "Seu código: 123456\n<b>oi</b>")
    texto = mensagem.get_body(preferencelist=("plain",)).get_content()
    html = mensagem.get_body(preferencelist=("html",)).get_content()
    assert "123456" in texto and "123456" in html
    assert 'src="cid:logo"' in html and "home" in html
    assert "<b>oi</b>" not in html and "&lt;b&gt;oi&lt;/b&gt;" in html  # o texto nunca vira código
    [logo] = [parte for parte in mensagem.walk() if parte.get_content_type() == "image/png"]
    assert logo["Content-ID"] == "<logo>"
    assert logo.get_content()[1:4] == b"PNG"  # todo PNG começa assim


def test_porta_465_ja_nasce_criptografada(smtp, monkeypatch):
    monkeypatch.setattr(config, "SMTP_PORTA", 465)
    modulo_email.enviar_email("ana@teste.com", "Oi", "Texto")
    assert smtp.instancias[0].passos == ["login", "enviar", "sair"]  # sem STARTTLS: não precisa


def test_falha_no_servidor_nao_quebra_nem_vaza_o_conteudo(smtp, monkeypatch, caplog):
    def recusa(self, usuario, senha):
        raise smtplib.SMTPAuthenticationError(535, b"senha errada")
    monkeypatch.setattr(ServidorFalso, "login", recusa)
    assert modulo_email.enviar_por_smtp(modulo_email.montar_mensagem("ana@teste.com", "Código", "123456")) is False
    assert "SMTPAuthenticationError" in caplog.text
    assert "123456" not in caplog.text and "senha-de-teste" not in caplog.text


def test_producao_avisa_o_que_falta(monkeypatch):
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    monkeypatch.setattr(config, "EMAIL_MODO", "smtp")
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.exemplo.com")
    monkeypatch.setattr(config, "SMTP_USUARIO", "")
    monkeypatch.setattr(config, "SMTP_SENHA", "")
    monkeypatch.setattr(config, "EMAIL_REMETENTE", "nao-responda@exemplo.com")
    problema = next(p for p in config.problemas_de_producao() if "SMTP" in p)
    assert "SMTP_USUARIO" in problema and "SMTP_SENHA" in problema and "SMTP_HOST" not in problema


def test_modo_terminal_continua_igual(capsys, monkeypatch):
    monkeypatch.setattr(config, "EMAIL_MODO", "terminal")
    modulo_email.enviar_email("ana@teste.com", "Oi", "Texto do e-mail")
    assert "Texto do e-mail" in capsys.readouterr().out
