"""
Seed = "semente": preenche o banco com dados de TESTE para usar no /docs.

Rode com:   python seed.py
(o banco precisa estar migrado antes:  alembic upgrade head)

Pode rodar quantas vezes quiser: ele só cria o que ainda não existe
(isso se chama ser "idempotente").

Usuários de teste criados (senha de todos: senha12345):
    joao@teste.com   -> prestador
    ana@teste.com    -> cliente
"""
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app import config, models
from app.database import SessionLocal
from app.security import agora_utc, gerar_hash_senha

SENHA_TESTE = "senha12345"

CATEGORIAS_INICIAIS = [
    "Elétrica", "Hidráulica", "Pintura", "Pedreiro", "Limpeza", "Diarista",
    "Jardinagem", "Montagem de móveis", "Marcenaria", "Ar-condicionado",
    "Chaveiro", "Dedetização", "Reparos gerais", "Mudança e frete",
]


def buscar_ou_criar_usuario(db, email, **dados):
    usuario = db.scalar(select(models.Usuario).where(models.Usuario.email == email))
    if usuario:
        print(f"  já existe: {email}")
    else:
        usuario = models.Usuario(
            email=email, senha_hash=gerar_hash_senha(SENHA_TESTE), email_confirmado_em=agora_utc(), **dados,
        )
        db.add(usuario)
        db.flush()  # manda para o banco agora, para o usuário ganhar um id
        print(f"  criado:    {email}")

    # LGPD: todo usuário precisa ter o aceite registrado (inclusive os de teste)
    if not usuario.consentimentos:
        usuario.consentimentos = [
            models.Consentimento(tipo=tipo, versao=config.VERSAO_TERMOS)
            for tipo in models.TipoConsentimento
        ]
        print(f"  aceite dos termos registrado para {email}")
    return usuario


def main():
    with SessionLocal() as db:
        print("Usuários:")
        joao = buscar_ou_criar_usuario(
            db, "joao@teste.com", nome="João Silva",  # oferece serviços (o seed cria os dele abaixo)
            telefone="81999999999", cidade="Recife", uf="PE", bio="Eletricista há 10 anos",
        )
        buscar_ou_criar_usuario(
            db, "ana@teste.com", nome="Ana Souza",  # por enquanto só contrata
            telefone="81988888888", cidade="Recife", uf="PE",
        )

        # As mais comuns já vêm prontas, para o app não começar vazio.
        # Outras, o próprio prestador cria quando cadastra um serviço.
        print("Categorias:")
        criadas = []
        for nome in CATEGORIAS_INICIAIS:
            if not db.scalar(select(models.Categoria).where(models.Categoria.nome == nome)):
                db.add(models.Categoria(nome=nome))
                criadas.append(nome)
        db.flush()
        print(f"  criadas: {', '.join(criadas)}" if criadas else "  todas já existiam")
        eletrica = db.scalar(select(models.Categoria).where(models.Categoria.nome == "Elétrica"))

        print("Serviço:")
        servico = db.scalar(select(models.Servico).where(models.Servico.prestador_id == joao.id))
        if not servico:
            servico = models.Servico(
                titulo="Instalação de chuveiro",
                descricao="Instalação completa com troca de resistência",
                preco=Decimal("120.00"),
                unidade_preco=models.UnidadePreco.POR_SERVICO,
                duracao_minutos=60,  # leva cerca de 1 hora
                prestador_id=joao.id,
                categoria_id=eletrica.id,
            )
            db.add(servico)
            db.flush()
            print("  criado:    Instalação de chuveiro (do João)")
        else:
            print("  o João já tem serviço cadastrado")

        # Sem dias marcados no calendário ninguém consegue contratar o João:
        # abre a agenda dele nos próximos 30 dias (de segunda a sábado, das 8h às 18h)
        print("Agenda:")
        if not db.scalar(select(models.HorarioAtendimento).where(models.HorarioAtendimento.usuario_id == joao.id)):
            db.add(models.HorarioAtendimento(usuario_id=joao.id, inicio_min=8 * 60, fim_min=18 * 60))
            hoje = datetime.now().date()
            for i in range(1, 31):
                dia = hoje + timedelta(days=i)
                if dia.weekday() < 6:  # 6 = domingo
                    db.add(models.DiaAtendimento(usuario_id=joao.id, data=dia, inicio_min=8 * 60, fim_min=18 * 60))
            print("  aberta:    próximos 30 dias, de segunda a sábado, das 8h às 18h")
        else:
            print("  o João já tem agenda")

        print("Pedido concluído e avaliado:")
        ja_avaliado = db.scalar(
            select(models.Avaliacao).join(models.Avaliacao.pedido)
            .where(models.Pedido.prestador_id == joao.id)
        )
        if not ja_avaliado:
            ana = db.scalar(select(models.Usuario).where(models.Usuario.email == "ana@teste.com"))
            pedido = models.Pedido(
                cliente_id=ana.id, prestador_id=joao.id, servico_id=servico.id,
                data_desejada=datetime.now() - timedelta(days=7),
                endereco="Rua das Flores, 123", preco_no_pedido=servico.preco,
                status=models.StatusPedido.CONCLUIDO,
            )
            db.add(pedido)
            db.flush()
            ja_avaliado = models.Avaliacao(pedido_id=pedido.id, nota=5, comentario="Pontual e caprichoso!")
            db.add(ja_avaliado)
            print("  criado:    pedido da Ana para o João, avaliado com 5 estrelas")
        else:
            print("  o João já tem avaliação")

        if not ja_avaliado.pontos_fortes_registros:
            ja_avaliado.pontos_fortes_registros = [
                models.AvaliacaoPontoForte(ponto_forte=models.PontoForte.PONTUALIDADE),
                models.AvaliacaoPontoForte(ponto_forte=models.PontoForte.CAPRICHO),
            ]
            print("  pontos fortes adicionados: pontualidade, capricho")

        db.commit()  # grava tudo de uma vez
    print("Pronto!")


if __name__ == "__main__":
    main()
