"""
Dados de DEMONSTRAÇÃO: para mostrar o app a profissionais sem usar dados de ninguém.

Cria, num banco SEPARADO (nunca no banco de verdade):
  - 5 profissionais FICTÍCIOS em Recife, cada um com serviço, foto, agenda aberta
    e avaliações de clientes fictícios;
  - 1 conta de cliente e 1 de profissional para você entrar na hora de mostrar.

Por que contas prontas? Para a pessoa ver o app "vivo" (busca, pedido, chat,
pagamento simulado) sem cadastrar CPF, endereço e telefone num ambiente de teste.

Quem roda é o "Demonstração Home In Work.bat" (pasta do app). Na mão:
    (na pasta demonstracao/ da API, com DATABASE_URL apontando para o banco dela)
    python -m app.demonstracao

A senha das duas contas de entrar é gerada uma vez e guardada em
senhas-da-demonstracao.txt, na pasta da demonstração (fora do Git).
"""
import io
import secrets
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import arquivos, config, models
from app.security import agora_utc, gerar_hash_senha

EMAIL_CLIENTE = "demo.cliente@homeinwork.com.br"
EMAIL_PROFISSIONAL = "demo.profissional@homeinwork.com.br"
ARQUIVO_SENHA = Path("senhas-da-demonstracao.txt")
CIDADE, UF = "Recife", "PE"

# Pessoas fictícias. (nome, categoria, título, descrição, preço, unidade, bairros, bio, cor, posição)
PROFISSIONAIS = [
    ("Carlos Menezes", "Elétrica", "Instalação de chuveiro e tomadas",
     "Troca de resistência, instalação de chuveiro, tomadas e disjuntores. Levo o material básico.",
     "120.00", "POR_SERVICO", "Boa Viagem, Pina, Imbiribeira", "Eletricista há 12 anos. Trabalho limpo e com garantia.",
     (232, 168, 56), (-8.12, -34.90)),
    ("Juliana Costa", "Limpeza", "Faxina completa",
     "Limpeza de casa ou apartamento: cozinha, banheiros, quartos e área de serviço.",
     "180.00", "POR_DIA", "Casa Forte, Graças, Espinheiro", "Diarista de confiança, com referências. Produtos por minha conta.",
     (79, 160, 140), (-8.03, -34.91)),
    ("Roberto Lima", "Hidráulica", "Conserto de vazamentos",
     "Vazamento em pia, descarga, registro e caixa d'água. Orçamento na hora.",
     "90.00", "POR_SERVICO", "Madalena, Torre, Cordeiro", "Encanador. Atendo no mesmo dia quando possível.",
     (66, 120, 200), (-8.05, -34.92)),
    ("Fernanda Alves", "Pintura", "Pintura de apartamento",
     "Pintura interna com massa corrida e acabamento. Protejo móveis e piso.",
     "25.00", "POR_M2", "Boa Vista, Derby, Aflitos", "Pintora há 8 anos, acabamento caprichado.",
     (190, 90, 120), (-8.06, -34.89)),
    ("Marcos Silva", "Montagem de móveis", "Montagem de guarda-roupa e cozinha",
     "Montagem e desmontagem de móveis de qualquer loja. Levo as ferramentas.",
     "150.00", "POR_SERVICO", "Várzea, Iputinga, Caxangá", "Montador com experiência em lojas de móveis.",
     (110, 110, 110), (-8.04, -34.95)),
]

CATEGORIAS = [
    "Elétrica", "Hidráulica", "Pintura", "Pedreiro", "Limpeza", "Diarista", "Jardinagem", "Montagem de móveis",
    "Marcenaria", "Ar-condicionado", "Chaveiro", "Dedetização", "Reparos gerais", "Mudança e frete",
]
CLIENTES_FICTICIOS = ["Patrícia Souza", "André Gomes", "Luciana Ramos"]
AVALIACOES = [
    (5, "Chegou no horário e resolveu tudo. Recomendo!", ["PONTUALIDADE", "CAPRICHO"]),
    (5, "Muito educado e caprichoso.", ["EDUCACAO", "CAPRICHO"]),
    (4, "Bom serviço, preço justo.", ["PRECO_JUSTO"]),
]


def _senha() -> str:
    """A senha das contas de entrar: gerada uma vez e guardada fora do Git."""
    if ARQUIVO_SENHA.exists():
        return ARQUIVO_SENHA.read_text(encoding="utf-8").split("senha: ", 1)[1].split()[0]
    senha = secrets.token_urlsafe(9)
    ARQUIVO_SENHA.write_text(
        "Contas da DEMONSTRAÇÃO do Home In Work (dados fictícios, pagamento simulado)\n"
        f"Cliente:      {EMAIL_CLIENTE}\nProfissional: {EMAIL_PROFISSIONAL}\nsenha: {senha}\n",
        encoding="utf-8",
    )
    return senha


def _imagem(texto: str, cor: tuple, tamanho=(400, 400)) -> str:
    """Uma imagem simples (cor + letras) gravada como foto pública. Devolve "/uploads/<nome>"."""
    figura = Image.new("RGB", tamanho, cor)
    desenho = ImageDraw.Draw(figura)
    fonte = ImageFont.load_default(size=min(tamanho) // 4)
    caixa = desenho.textbbox((0, 0), texto, font=fonte)
    posicao = ((tamanho[0] - (caixa[2] - caixa[0])) / 2, (tamanho[1] - (caixa[3] - caixa[1])) / 2 - caixa[1])
    desenho.text(posicao, texto, fill="white", font=fonte)
    saida = io.BytesIO()
    figura.save(saida, "PNG")
    return f"/uploads/{arquivos._gravar('publico', saida.getvalue(), '.png')}"


def _usuario(db: Session, email: str, nome: str, senha: str, **extra) -> models.Usuario:
    usuario = models.Usuario(
        email=email, nome=nome, senha_hash=gerar_hash_senha(senha), email_confirmado_em=agora_utc(),
        telefone="81900000000", cidade=CIDADE, uf=UF,
        consentimentos=[models.Consentimento(tipo=t, versao=config.VERSAO_TERMOS) for t in models.TipoConsentimento],
        **extra,
    )
    db.add(usuario)
    db.flush()
    return usuario


def _agenda(db: Session, usuario: models.Usuario) -> None:
    db.add(models.HorarioAtendimento(usuario_id=usuario.id, inicio_min=8 * 60, fim_min=18 * 60))
    hoje = datetime.now().date()
    for i in range(1, 61):
        dia = hoje + timedelta(days=i)
        if dia.weekday() < 6:
            db.add(models.DiaAtendimento(usuario_id=usuario.id, data=dia, inicio_min=8 * 60, fim_min=18 * 60))


def _categoria(db: Session, nome: str) -> models.Categoria:
    categoria = db.scalar(select(models.Categoria).where(models.Categoria.nome == nome))
    if categoria is None:
        categoria = models.Categoria(nome=nome)
        db.add(categoria)
        db.flush()
    return categoria


def montar(db: Session) -> str | None:
    """Cria tudo, uma vez só. Devolve a senha das contas de entrar (None se já existia)."""
    if db.scalar(select(models.Usuario).where(models.Usuario.email == EMAIL_CLIENTE)):
        return None
    senha = _senha()
    agora = agora_utc()
    for nome in CATEGORIAS:  # as mesmas do seed, para a busca não começar vazia
        _categoria(db, nome)
    clientes = [_usuario(db, f"cliente{i}.ficticio@homeinwork.com.br", nome, secrets.token_urlsafe(16))
                for i, nome in enumerate(CLIENTES_FICTICIOS, 1)]

    for i, (nome, cat, titulo, descricao, preco, unidade, bairros, bio, cor, (lat, lon)) in enumerate(PROFISSIONAIS):
        iniciais = "".join(parte[0] for parte in nome.split()[:2])
        profissional = _usuario(
            db, f"profissional{i + 1}.ficticio@homeinwork.com.br", nome, secrets.token_urlsafe(16),
            bio=bio, bairros_atendidos=bairros, foto_perfil=_imagem(iniciais, cor),
            latitude=lat, longitude=lon, localizacao_em=agora,
        )
        servico = models.Servico(
            titulo=titulo, descricao=descricao, preco=Decimal(preco), unidade_preco=models.UnidadePreco[unidade],
            duracao_minutos=120, prestador_id=profissional.id, categoria_id=_categoria(db, cat).id,
        )
        db.add(servico)
        db.flush()
        db.add(models.FotoTrabalho(caminho=_imagem(cat, cor, (640, 480)), legenda=titulo, servico_id=servico.id))
        _agenda(db, profissional)
        # Trabalhos já feitos e avaliados (2 ou 3 por profissional)
        for j, cliente in enumerate(clientes[: 2 + i % 2]):
            pedido = models.Pedido(
                cliente_id=cliente.id, prestador_id=profissional.id, servico_id=servico.id,
                data_desejada=datetime.now() - timedelta(days=7 * (j + 1)), endereco="Rua fictícia, 100",
                preco_no_pedido=servico.preco, status=models.StatusPedido.CONCLUIDO,
            )
            db.add(pedido)
            db.flush()
            nota, comentario, pontos = AVALIACOES[(i + j) % len(AVALIACOES)]
            db.add(models.Avaliacao(
                pedido_id=pedido.id, nota=nota, comentario=comentario,
                pontos_fortes_registros=[models.AvaliacaoPontoForte(ponto_forte=models.PontoForte[p]) for p in pontos],
            ))

    # As duas contas para você entrar e mostrar
    _usuario(db, EMAIL_CLIENTE, "Cliente Demonstração", senha)
    demo = _usuario(db, EMAIL_PROFISSIONAL, "Profissional Demonstração", senha,
                    bio="Conta de demonstração: veja como o profissional recebe e responde pedidos.",
                    bairros_atendidos="Boa Viagem, Pina", foto_perfil=_imagem("PD", (15, 30, 61)),
                    latitude=-8.11, longitude=-34.89, localizacao_em=agora)
    db.add(models.Servico(
        titulo="Pequenos reparos em casa", descricao="Conta de demonstração do Home In Work.",
        preco=Decimal("80.00"), unidade_preco=models.UnidadePreco.POR_HORA, duracao_minutos=60,
        prestador_id=demo.id, categoria_id=_categoria(db, "Reparos gerais").id,
    ))
    _agenda(db, demo)
    db.commit()
    return senha


def main() -> None:
    from app.database import SessionLocal

    with SessionLocal() as db:
        senha = montar(db)
    if senha is None:
        print("Os dados de demonstração já existem.")
    else:
        print(f"Dados de demonstração criados. Contas e senha em {ARQUIVO_SENHA.resolve()}")


if __name__ == "__main__":
    main()
