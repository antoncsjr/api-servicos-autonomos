"""
Contas de teste para a REVISÃO das lojas (App Store e Google Play).

A Apple (diretriz 2.1) e o Google recusam app que eles não conseguem testar.
Quem revisa precisa de uma conta de CLIENTE e uma de PROFISSIONAL, já prontas,
no servidor de verdade. Este comando cria as duas, com:
  - e-mail já confirmado e aceite dos termos registrado;
  - para o profissional: um serviço de demonstração e a agenda aberta por 30 dias;
  - senhas FORTES geradas na hora e mostradas UMA vez só, aqui no terminal.

Rode no servidor (depois de a API estar no ar):
    python -m app.contas_revisao
    python -m app.contas_revisao --cidade Recife --uf PE
Depois da aprovação, tire o serviço de demonstração da busca:
    python -m app.contas_revisao --desligar

As senhas vão no formulário da loja ("Informações de acesso" na Apple,
"Acesso ao app" no Google). Guarde-as num gerenciador de senhas; não mande por
chat nem e-mail. Rodar de novo NÃO troca as senhas (use --trocar-senhas).
"""
import argparse
import secrets
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, models
from app.security import agora_utc, gerar_hash_senha

EMAIL_CLIENTE = "revisao.cliente@homeinwork.com.br"
EMAIL_PROFISSIONAL = "revisao.profissional@homeinwork.com.br"
TITULO_DEMONSTRACAO = "Serviço de demonstração (revisão das lojas)"


def _senha_forte() -> str:
    # 16 caracteres aleatórios (letras, números, - e _): impossível de adivinhar
    return secrets.token_urlsafe(12)


def _conta(db: Session, email: str, nome: str, cidade: str, uf: str, trocar_senha: bool) -> str | None:
    """Cria (ou acha) a conta. Devolve a senha nova, ou None se a senha não mudou."""
    usuario = db.scalar(select(models.Usuario).where(models.Usuario.email == email))
    senha = None
    if usuario is None:
        senha = _senha_forte()
        usuario = models.Usuario(
            email=email, nome=nome, senha_hash=gerar_hash_senha(senha), email_confirmado_em=agora_utc(),
            telefone="11900000000", cidade=cidade, uf=uf,
            consentimentos=[models.Consentimento(tipo=tipo, versao=config.VERSAO_TERMOS)
                            for tipo in models.TipoConsentimento],
        )
        db.add(usuario)
        db.flush()
    elif trocar_senha:
        senha = _senha_forte()
        usuario.senha_hash = gerar_hash_senha(senha)
    return senha


def criar_contas(db: Session, cidade: str, uf: str, trocar_senhas: bool = False,
                 email_cliente: str = EMAIL_CLIENTE, email_profissional: str = EMAIL_PROFISSIONAL) -> dict:
    """Devolve {e-mail: senha nova ou None}. Pode rodar mais de uma vez (não duplica nada)."""
    senhas = {
        email_cliente: _conta(db, email_cliente, "Cliente Revisão", cidade, uf, trocar_senhas),
        email_profissional: _conta(db, email_profissional, "Profissional Revisão", cidade, uf, trocar_senhas),
    }
    profissional = db.scalar(select(models.Usuario).where(models.Usuario.email == email_profissional))

    if not db.scalar(select(models.Servico).where(models.Servico.prestador_id == profissional.id)):
        categoria = db.scalar(select(models.Categoria).where(models.Categoria.nome == "Reparos gerais"))
        if categoria is None:
            categoria = models.Categoria(nome="Reparos gerais")
            db.add(categoria)
            db.flush()
        db.add(models.Servico(
            titulo=TITULO_DEMONSTRACAO,
            descricao="Conta usada só pela equipe de revisão da App Store e da Google Play. Não contrate.",
            preco=Decimal("50.00"), unidade_preco=models.UnidadePreco.POR_SERVICO, duracao_minutos=60,
            prestador_id=profissional.id, categoria_id=categoria.id,
        ))

    # Agenda aberta nos próximos 30 dias, todos os dias, das 8h às 20h (quem revisa pode estar em outro fuso)
    if not db.scalar(select(models.HorarioAtendimento).where(models.HorarioAtendimento.usuario_id == profissional.id)):
        db.add(models.HorarioAtendimento(usuario_id=profissional.id, inicio_min=8 * 60, fim_min=20 * 60))
    hoje = datetime.now().date()
    ja_abertos = set(db.scalars(select(models.DiaAtendimento.data)
                                .where(models.DiaAtendimento.usuario_id == profissional.id)))
    for i in range(1, 31):
        dia = hoje + timedelta(days=i)
        if dia not in ja_abertos:
            db.add(models.DiaAtendimento(usuario_id=profissional.id, data=dia, inicio_min=8 * 60, fim_min=20 * 60))
    db.commit()
    return senhas


def desligar(db: Session, email_profissional: str = EMAIL_PROFISSIONAL) -> int:
    """Tira os serviços da conta de revisão da busca. Devolve quantos foram desligados."""
    profissional = db.scalar(select(models.Usuario).where(models.Usuario.email == email_profissional))
    if profissional is None:
        return 0
    servicos = db.scalars(select(models.Servico).where(models.Servico.prestador_id == profissional.id,
                                                       models.Servico.ativo.is_(True))).all()
    for servico in servicos:
        servico.ativo = False
    db.commit()
    return len(servicos)


def main(argumentos: list[str] | None = None) -> None:
    from app.database import SessionLocal

    leitor = argparse.ArgumentParser(description="Contas de teste para a revisão das lojas")
    leitor.add_argument("--cidade", default="Recife")
    leitor.add_argument("--uf", default="PE")
    leitor.add_argument("--trocar-senhas", action="store_true", help="gera senhas novas para as duas contas")
    leitor.add_argument("--desligar", action="store_true", help="tira o serviço de demonstração da busca")
    opcoes = leitor.parse_args(argumentos)

    with SessionLocal() as db:
        if opcoes.desligar:
            print(f"Serviços de demonstração desligados: {desligar(db)}")
            return
        senhas = criar_contas(db, opcoes.cidade, opcoes.uf.upper(), opcoes.trocar_senhas)

    print("Contas para a revisão das lojas:")
    for email, senha in senhas.items():
        print(f"  {email}  senha: {senha}" if senha else f"  {email}  (já existia; a senha não mudou)")
    if any(senhas.values()):
        print("\nGuarde as senhas num gerenciador de senhas AGORA: elas não aparecem de novo.")
    if config.PROVEDOR_PAGAMENTO == "asaas":
        print("Atenção: com o Asaas ligado, o profissional só aceita pedidos depois de abrir a conta de\n"
              "recebimento (no app: Perfil > Recebimentos). Explique isso nas notas para a revisão.")


if __name__ == "__main__":
    main()
