"""
Models = as TABELAS do banco, escritas como classes Python.

Relacionamentos:
    Usuario (prestador) 1 ── N Servico     (um prestador oferece vários serviços)
    Categoria           1 ── N Servico     (uma categoria agrupa vários serviços)
    Servico             1 ── N FotoTrabalho (um serviço tem várias fotos de trabalhos feitos)
    Usuario (cliente)   1 ── N Pedido      (um cliente faz vários pedidos)
    Servico             1 ── N Pedido      (um serviço recebe vários pedidos)
    Pedido              1 ── 1 Avaliacao   (cada pedido concluído pode ter UMA avaliação)
    Avaliacao           1 ── N AvaliacaoPontoForte (pontos fortes marcados pelo cliente)
    Pedido              1 ── N Mensagem    (o chat entre cliente e prestador do pedido)
    Pedido              1 ── 1 Pagamento   (o dinheiro do pedido: retido, liberado ou devolvido)
"""
import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint, Date, DateTime, Enum, Float, ForeignKey, Numeric, String, Text, UniqueConstraint,
    false, func, select, true,
)
from sqlalchemy.orm import Mapped, column_property, mapped_column, relationship

from app.database import Base


class UnidadePreco(str, enum.Enum):
    """Como o prestador cobra. Ex.: R$ 50 'por_hora' ou R$ 200 'por_servico'."""
    POR_HORA = "por_hora"
    POR_DIA = "por_dia"
    POR_SERVICO = "por_servico"
    POR_M2 = "por_m2"
    # O preço depende do que o cliente precisa (ex.: pintar um apartamento).
    # O valor do anúncio é só uma REFERÊNCIA ("a partir de"); o preço de verdade
    # vem do orçamento que o profissional manda e o cliente aceita.
    SOB_ORCAMENTO = "sob_orcamento"


class Usuario(Base):
    """
    UMA conta por pessoa. Não existe "conta de cliente" e "conta de prestador":
    qualquer pessoa pode contratar e também oferecer serviços (um eletricista
    também contrata uma diarista). Quem é cliente ou prestador é decidido em
    CADA PEDIDO: quem pediu é o cliente dele; o dono do serviço é o prestador.
    """
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    # NUNCA guardamos a senha em texto puro, só o "hash" dela (veja security.py)
    senha_hash: Mapped[str] = mapped_column(String(255))
    telefone: Mapped[str | None] = mapped_column(String(20))
    cidade: Mapped[str | None] = mapped_column(String(100))
    # Sigla do estado (UF), ex.: "PE". Junto com a cidade: "Recife - PE".
    # Há cidades com o mesmo nome em estados diferentes (ex.: Bom Jesus existe em 5 estados).
    uf: Mapped[str | None] = mapped_column(String(2))
    bio: Mapped[str | None] = mapped_column(Text)  # "sobre mim", aparece no perfil de quem oferece serviços
    # Caminho da foto de rosto (ex.: "/uploads/abc.jpg"). Vazio = o app mostra as iniciais.
    foto_perfil: Mapped[str | None] = mapped_column(String(255))
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # LGPD: preenchido quando a pessoa exclui a conta. Os dados pessoais são
    # apagados, mas a linha continua existindo para não quebrar o histórico
    # (pedidos e avaliações de OUTRAS pessoas apontam para ela).
    anonimizado_em: Mapped[datetime | None] = mapped_column(DateTime)
    # Equipe do Home In Work (ex.: quem julga as disputas). NUNCA dá para virar
    # administrador pela API: só por um comando rodado no servidor
    # (python -m app.equipe promover <email>). Assim ninguém se "autopromove".
    eh_admin: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Selo de PERFIL VERIFICADO: a equipe conferiu a identidade do profissional
    # (documento com foto, por fora do app). Quando e quem verificou ficam
    # registrados; vazio = não verificado. Só a equipe marca (rota /admin).
    verificado_em: Mapped[datetime | None] = mapped_column(DateTime)
    verificado_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    # Onde o profissional atende, em texto livre e curto. Ex.: "Zona Norte e Centro".
    # As CIDADES ficam na tabela areas_atendimento (padronizadas, para a busca achar).
    bairros_atendidos: Mapped[str | None] = mapped_column(String(200))
    # Localização APROXIMADA (arredondada a ~1 km, veja app/distancia.py) para aparecer
    # na busca "perto de mim". Só existe se a própria pessoa ativou; nunca aparece em
    # nenhuma rota pública (o cliente vê só "a 3 km").
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    localizacao_em: Mapped[datetime | None] = mapped_column(DateTime)
    # Quando a pessoa provou que o e-mail é dela (digitou o código que mandamos).
    # Vazio = ainda não confirmou. Contas antigas foram marcadas como confirmadas.
    email_confirmado_em: Mapped[datetime | None] = mapped_column(DateTime)
    # Sobe a cada troca de senha: tokens com o número antigo param de valer (security.py)
    sessao_versao: Mapped[int] = mapped_column(default=0, server_default="0")
    # O número desta pessoa como CLIENTE no Asaas (ex.: cus_000005...). O Asaas exige
    # o CPF para cobrar; ele fica guardado LÁ, e aqui só o número (minimização, LGPD).
    asaas_cliente_id: Mapped[str | None] = mapped_column(String(40))
    # CONTA DE RECEBIMENTO do profissional: uma subconta dele no Asaas. Quando o
    # serviço é concluído, a parte dele vai direto para lá (veja app/pagamentos.py).
    # O app não guarda saldo nem chave Pix: o dinheiro é dele, numa conta dele.
    # CPF, nascimento, renda e endereço vão só para o Asaas; aqui ficam os números.
    asaas_conta_id: Mapped[str | None] = mapped_column(String(60))
    # Quais avisos opcionais vão para o CELULAR (push). Todos continuam no sininho
    # do app; isto só decide o que faz o celular tocar. Avisos de pedido,
    # pagamento e segurança da conta não entram aqui: chegam sempre.
    push_mensagens: Mapped[bool] = mapped_column(default=True, server_default=true())
    push_lembretes: Mapped[bool] = mapped_column(default=True, server_default=true())
    push_avaliacoes: Mapped[bool] = mapped_column(default=True, server_default=true())
    # walletId: o "endereço" da conta para receber transferências (diferente do id)
    asaas_wallet_id: Mapped[str | None] = mapped_column(String(60))
    # A análise de documentos do Asaas: em_analise | aprovada | recusada
    recebimento_situacao: Mapped[str | None] = mapped_column(String(20))
    # CHARGEBACK perdido (o cliente pediu o dinheiro de volta ao banco do cartão e o
    # banco deu razão a ele) depois que o dinheiro já tinha sido repassado: o valor
    # que o profissional recebeu é descontado dos PRÓXIMOS repasses (regra dos termos).
    debito_chargeback: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"), server_default="0")
    areas_atendimento: Mapped[list["AreaAtendimento"]] = relationship(
        order_by="AreaAtendimento.cidade", cascade="all, delete-orphan",
    )

    @property
    def verificado(self) -> bool:
        """True = mostra o selo. Os schemas leem isto como se fosse um campo."""
        return self.verificado_em is not None

    # Lista de serviços desse usuário (só faz sentido para prestadores)
    servicos: Mapped[list["Servico"]] = relationship(
        back_populates="prestador", cascade="all, delete-orphan"
    )
    consentimentos: Mapped[list["Consentimento"]] = relationship(back_populates="usuario")

    @property
    def email_confirmado(self) -> bool:
        return self.email_confirmado_em is not None

    @property
    def cadastro_completo(self) -> bool:
        """
        Tem cidade, estado e telefone? Obrigatórios para usar o app de verdade:
        - quem oferece serviços é ENCONTRADO pela cidade;
        - quem contrata mostra ao prestador de ONDE vem o pedido.
        Contas antigas (de antes dessa regra) ficam False até a pessoa completar.
        """
        return bool(self.cidade and self.uf and self.telefone)


class RegistroAcesso(Base):
    """
    Marco Civil da Internet (Lei nº 12.965/2014), art. 15: apps como o nosso
    devem guardar os "registros de acesso" por 6 meses, em sigilo.
    Pelo art. 5º, VIII, isso é: data e hora + endereço IP. Guardamos também a
    porta de origem (hoje vários clientes dividem o mesmo IP, e a Justiça
    pede a porta para identificar quem foi).

    LGPD (minimização): guardamos SÓ isso. Nada de qual rota foi acessada,
    conteúdo enviado etc. Esses registros nunca aparecem em nenhuma rota da
    API: só podem ser entregues por ordem judicial.
    """
    __tablename__ = "registros_acesso"

    id: Mapped[int] = mapped_column(primary_key=True)
    data_hora: Mapped[datetime] = mapped_column(DateTime, index=True)  # em UTC
    ip: Mapped[str] = mapped_column(String(45))  # 45 caracteres cabe um IPv6
    porta: Mapped[int | None]
    # Vazio quando a requisição não tem usuário logado (ex.: tela inicial)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)


class TipoConsentimento(str, enum.Enum):
    TERMOS_E_PRIVACIDADE = "termos_e_privacidade"
    DECLARACAO_MAIORIDADE = "declaracao_maioridade"


class Consentimento(Base):
    """
    LGPD art. 8º: quem coleta o dado precisa conseguir PROVAR que a pessoa aceitou.
    Guardamos o quê, qual versão do documento e quando. Se os termos mudarem
    (nova versão), dá pra saber quem aceitou qual versão.
    """
    __tablename__ = "consentimentos"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[TipoConsentimento] = mapped_column(Enum(TipoConsentimento))
    versao: Mapped[str] = mapped_column(String(20))
    aceito_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    usuario: Mapped[Usuario] = relationship(back_populates="consentimentos")


class RefreshToken(Base):
    """
    Cada linha = uma "sessão" de um usuário em um aparelho.
    Se a pessoa entrar pelo celular e pelo tablet, são duas linhas.
    """
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Guardamos só o HASH: se alguém roubar o banco, não consegue usar os tokens
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expira_em: Mapped[datetime] = mapped_column(DateTime)
    revogado_em: Mapped[datetime | None] = mapped_column(DateTime)  # preenchido no logout/troca
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    usuario: Mapped[Usuario] = relationship()


class RecuperacaoSenha(Base):
    """
    "Esqueci minha senha": um código de 6 dígitos que a pessoa recebe por e-mail.
    Guardamos só o HASH do código (como nas senhas), ele vale por pouco tempo,
    aceita poucos chutes e só pode ser usado UMA vez.
    """
    __tablename__ = "recuperacoes_senha"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    codigo_hash: Mapped[str] = mapped_column(String(64))
    expira_em: Mapped[datetime] = mapped_column(DateTime)
    tentativas: Mapped[int] = mapped_column(default=0, server_default="0")
    usado_em: Mapped[datetime | None] = mapped_column(DateTime)
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CodigoEmail(Base):
    """
    Código de 6 dígitos mandado para um e-mail, para provar que ele é da pessoa:
    - confirmar o e-mail do cadastro (email = o e-mail atual da conta);
    - trocar de e-mail (email = o NOVO e-mail; só vira o e-mail da conta depois do código).
    Mesmas regras do "esqueci a senha": só o hash, vale pouco tempo, poucos chutes, uso único.
    """
    __tablename__ = "codigos_email"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    email: Mapped[str] = mapped_column(String(255))
    codigo_hash: Mapped[str] = mapped_column(String(64))
    expira_em: Mapped[datetime] = mapped_column(DateTime)
    tentativas: Mapped[int] = mapped_column(default=0, server_default="0")
    usado_em: Mapped[datetime | None] = mapped_column(DateTime)
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PedidoExclusaoConta(Base):
    """
    Pedido de exclusão feito pela página da web (/conta/excluir), sem o app.

    A Google Play exige que dê para pedir a exclusão sem instalar o app. Como a
    página não tem login, a prova de que a conta é da pessoa é um LINK mandado
    para o e-mail da conta (quem manda no e-mail já poderia trocar a senha pelo
    "esqueci a senha", então a segurança é a mesma). Guardamos só o hash do link,
    ele vale pouco tempo e serve uma vez só.
    """
    __tablename__ = "pedidos_exclusao_conta"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expira_em: Mapped[datetime] = mapped_column(DateTime)
    usado_em: Mapped[datetime | None] = mapped_column(DateTime)
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Categoria(Base):
    __tablename__ = "categorias"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(80), unique=True)

    servicos: Mapped[list["Servico"]] = relationship(back_populates="categoria")


class Servico(Base):
    __tablename__ = "servicos"

    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(String(120))
    descricao: Mapped[str | None] = mapped_column(Text)
    # Numeric (e não float) para dinheiro: float tem erros de arredondamento!
    preco: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    unidade_preco: Mapped[UnidadePreco] = mapped_column(Enum(UnidadePreco))
    # "Desativar" em vez de apagar: pedidos antigos apontam para este serviço,
    # então ele não pode sumir do banco. Desativado = some da busca e do perfil
    # e não recebe pedidos novos, mas o histórico continua inteiro.
    # server_default: os serviços que JÁ existem no banco ganham "ativo" na migration.
    ativo: Mapped[bool] = mapped_column(default=True, server_default=true())
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # "Excluir anúncio": se o serviço já teve pedidos, ele não pode sumir do banco
    # (os pedidos apontam para ele). Então marcamos a data e ele some de TUDO
    # (busca, perfil, "Meus anúncios"); só o título continua nos pedidos antigos.
    # Sem nenhum pedido, o anúncio é apagado de verdade.
    excluido_em: Mapped[datetime | None] = mapped_column(DateTime)
    # Quanto tempo o serviço costuma levar, em minutos (60 = 1h, 240 = meio
    # período, 480 = dia inteiro). None = "a combinar": o tempo certo é
    # combinado com o cliente no pedido. A agenda usa isto para não marcar
    # dois clientes no mesmo horário quando o trabalho é longo.
    duracao_minutos: Mapped[int | None] = mapped_column()

    # Chaves estrangeiras: ligam o serviço a um prestador e a uma categoria
    prestador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    categoria_id: Mapped[int] = mapped_column(ForeignKey("categorias.id"))

    prestador: Mapped[Usuario] = relationship(back_populates="servicos")
    categoria: Mapped[Categoria] = relationship(back_populates="servicos")
    fotos: Mapped[list["FotoTrabalho"]] = relationship(
        back_populates="servico", cascade="all, delete-orphan", order_by="FotoTrabalho.id"
    )


class FotoTrabalho(Base):
    """Foto de um trabalho já feito (o portfólio do prestador)."""
    __tablename__ = "fotos_trabalho"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Guardamos só o CAMINHO do arquivo; a imagem fica na pasta uploads/
    caminho: Mapped[str] = mapped_column(String(255))
    legenda: Mapped[str | None] = mapped_column(String(200))
    enviada_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    servico_id: Mapped[int] = mapped_column(ForeignKey("servicos.id"))
    servico: Mapped[Servico] = relationship(back_populates="fotos")


class StatusPedido(str, enum.Enum):
    """
    O ciclo de vida de um pedido. As mudanças permitidas entre eles
    ficam em app/regras_pedido.py (a "máquina de estados").
    """
    PENDENTE = "pendente"          # cliente pediu, prestador ainda não respondeu
    ACEITO = "aceito"              # prestador topou
    RECUSADO = "recusado"          # prestador não pode atender
    EM_ANDAMENTO = "em_andamento"  # o prestador chegou e digitou o código do cliente
    AGUARDANDO_CONFIRMACAO = "aguardando_confirmacao"  # prestador disse "terminei"; falta o cliente
    EM_DISPUTA = "em_disputa"      # cliente contestou: pagamento retido até resolver
    CONCLUIDO = "concluido"        # terminou (cliente confirmou, ou o prazo passou)
    CANCELADO = "cancelado"        # cliente desistiu


class Pedido(Base):
    __tablename__ = "pedidos"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[StatusPedido] = mapped_column(Enum(StatusPedido), default=StatusPedido.PENDENTE)
    data_desejada: Mapped[datetime] = mapped_column(DateTime)  # quando o cliente quer o serviço
    # Quanto tempo o pedido "segura" da agenda do profissional. Vem da duração
    # do anúncio (congelada, como o preço) e muda quando os dois combinam outro
    # horário ou quando o profissional avisa que vai levar mais tempo.
    # None = "a combinar" (segura 1 hora até os dois combinarem).
    duracao_minutos: Mapped[int | None] = mapped_column()
    # Quando os lembretes de horário foram mandados (véspera e 1 hora antes).
    # Vazio = ainda não. Servem para nunca lembrar duas vezes, e voltam a ficar
    # vazios se os dois combinarem outro horário (veja app/lembretes.py).
    lembrete_vespera_em: Mapped[datetime | None] = mapped_column(DateTime)
    lembrete_uma_hora_em: Mapped[datetime | None] = mapped_column(DateTime)
    endereco: Mapped[str] = mapped_column(String(255))
    observacoes: Mapped[str | None] = mapped_column(Text)
    # Recusado ou cancelado: quem foi ("cliente" ou "prestador") e o porquê.
    # O motivo aparece para a outra pessoa NO PEDIDO (nunca no push: é texto livre)
    cancelado_por: Mapped[str | None] = mapped_column(String(10))
    motivo_cancelamento: Mapped[str | None] = mapped_column(String(200))
    # "Foto" do preço no momento do pedido. Se o prestador mudar o preço do serviço
    # amanhã, os pedidos antigos continuam com o valor que foi combinado.
    preco_no_pedido: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # ----- Taxa do Home In Work, também "congelada" na hora do pedido -----
    # Se a taxa mudar no futuro, o pedido continua com a que o prestador viu ao aceitar.
    # O cliente paga preco_no_pedido; o prestador recebe valor_prestador.
    taxa_percentual: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default="0")
    valor_taxa: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default="0")
    valor_prestador: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default="0")

    # ----- Orçamento (enquanto o pedido está pendente) -----
    # O profissional propõe um valor e explica o que inclui. O cliente aceita
    # (o pedido vira "aceito" com ESTE preço) ou recusa (dá para mandar outro).
    orcamento_valor: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    orcamento_descricao: Mapped[str | None] = mapped_column(Text)
    orcamento_enviado_em: Mapped[datetime | None] = mapped_column(DateTime)
    # None = o cliente ainda não respondeu | True = aceitou | False = recusou
    orcamento_aceito: Mapped[bool | None] = mapped_column()
    orcamento_respondido_em: Mapped[datetime | None] = mapped_column(DateTime)

    # ----- Combinar o horário -----
    # O profissional propõe outro dia/hora e quanto tempo o trabalho leva.
    # O cliente aceita (o pedido passa a valer com ESTE horário) ou recusa.
    # Nada muda na agenda sem os dois concordarem.
    horario_proposto: Mapped[datetime | None] = mapped_column(DateTime)
    duracao_proposta: Mapped[int | None] = mapped_column()
    horario_proposto_em: Mapped[datetime | None] = mapped_column(DateTime)
    # None = o cliente ainda não respondeu | True = aceitou | False = recusou
    horario_aceito: Mapped[bool | None] = mapped_column()
    horario_respondido_em: Mapped[datetime | None] = mapped_column(DateTime)

    # ----- Início com código (prova de que o prestador esteve no local) -----
    # 4 números que SÓ o cliente vê. O prestador pede ao chegar e digita no app dele.
    codigo_inicio: Mapped[str | None] = mapped_column(String(4))
    tentativas_codigo: Mapped[int] = mapped_column(default=0, server_default="0")

    # ----- Linha do tempo: cada passo registrado com data e hora (em UTC) -----
    # Se houver discordância, estes horários são PROVAS para os dois lados.
    iniciado_em: Mapped[datetime | None] = mapped_column(DateTime)  # código digitado
    finalizado_em: Mapped[datetime | None] = mapped_column(DateTime)  # prestador: "terminei"
    prazo_confirmacao: Mapped[datetime | None] = mapped_column(DateTime)  # até quando o cliente responde
    contestado_em: Mapped[datetime | None] = mapped_column(DateTime)
    motivo_contestacao: Mapped[str | None] = mapped_column(Text)
    # O outro lado: a resposta (defesa) do prestador à contestação, com data e hora
    resposta_contestacao: Mapped[str | None] = mapped_column(Text)
    respondido_em: Mapped[datetime | None] = mapped_column(DateTime)
    # Sem acordo, a EQUIPE decide a disputa: "liberar" (o pagamento vai para o
    # prestador) ou "devolver" (volta para o cliente). Sempre com justificativa,
    # e fica registrado quem decidiu e quando: a decisão precisa ser explicável.
    decisao_disputa: Mapped[str | None] = mapped_column(String(10))
    justificativa_decisao: Mapped[str | None] = mapped_column(Text)
    decidido_em: Mapped[datetime | None] = mapped_column(DateTime)
    decidido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    concluido_em: Mapped[datetime | None] = mapped_column(DateTime)
    # True = concluído porque o cliente não respondeu no prazo
    concluido_automaticamente: Mapped[bool] = mapped_column(default=False, server_default=false())
    # A nota que o PROFISSIONAL deu ao cliente (1 a 5), depois de concluído.
    # Só a nota (sem comentário): serve para outros profissionais saberem com
    # quem vão lidar antes de entrar na casa, sem virar exposição do cliente.
    nota_cliente: Mapped[int | None] = mapped_column()
    cliente_avaliado_em: Mapped[datetime | None] = mapped_column(DateTime)
    # Quando o cliente foi lembrado de avaliar (1 dia depois de concluir, uma vez só)
    lembrete_avaliar_em: Mapped[datetime | None] = mapped_column(DateTime)
    # "Tirar da lista" (Histórico): cada lado decide por si. O cliente tirar
    # da lista dele não mexe na lista do prestador, e vice-versa.
    arquivado_cliente_em: Mapped[datetime | None] = mapped_column(DateTime)
    arquivado_prestador_em: Mapped[datetime | None] = mapped_column(DateTime)
    # "Excluir" no Histórico (sem esperar os 14 dias): some do app só para quem
    # excluiu. O registro fica no servidor: é prova para os dois lados.
    excluido_cliente_em: Mapped[datetime | None] = mapped_column(DateTime)
    excluido_prestador_em: Mapped[datetime | None] = mapped_column(DateTime)

    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    cliente_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    servico_id: Mapped[int] = mapped_column(ForeignKey("servicos.id"))
    # O prestador daria para descobrir pelo serviço, mas guardar aqui também deixa
    # as consultas mais simples ("todos os pedidos do prestador X").
    prestador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))

    # Duas chaves para a MESMA tabela (usuarios): por isso precisamos dizer
    # ao SQLAlchemy qual coluna é usada em cada relacionamento (foreign_keys).
    cliente: Mapped[Usuario] = relationship(foreign_keys=[cliente_id])
    prestador: Mapped[Usuario] = relationship(foreign_keys=[prestador_id])
    servico: Mapped[Servico] = relationship()
    avaliacao: Mapped["Avaliacao | None"] = relationship(back_populates="pedido")
    pagamento: Mapped["Pagamento | None"] = relationship(back_populates="pedido")
    # Provas da contestação (o cliente manda de 1 a 5 fotos do problema)
    fotos_contestacao: Mapped[list["FotoContestacao"]] = relationship(
        back_populates="pedido", order_by="FotoContestacao.id",
    )
    # Fotos do que precisa ser feito, mandadas pelo cliente (até 3)
    fotos: Mapped[list["FotoPedido"]] = relationship(back_populates="pedido", order_by="FotoPedido.id")


class FotoContestacao(Base):
    """
    Foto-prova de uma contestação. Dois lados:
    - "cliente": mostra o problema (parede mal pintada, vazamento que continua...);
    - "prestador": a defesa (o serviço pronto, o antes e depois...).
    É PRIVADA: fica fora da pasta pública e só o cliente e o prestador daquele
    pedido conseguem ver (com login).
    """
    __tablename__ = "fotos_contestacao"

    id: Mapped[int] = mapped_column(primary_key=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"), index=True)
    # Quem mandou: "cliente" (contestação) ou "prestador" (resposta)
    lado: Mapped[str] = mapped_column(String(10), default="cliente", server_default="cliente")
    # Só o NOME do arquivo na pasta privado/ (nunca um endereço público)
    arquivo: Mapped[str] = mapped_column(String(100))
    enviada_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    pedido: Mapped[Pedido] = relationship(back_populates="fotos_contestacao")

    @property
    def url(self) -> str:
        """Endereço da rota protegida (exige login) que entrega esta foto."""
        return f"/pedidos/{self.pedido_id}/contestacao/fotos/{self.id}"


class FotoPedido(Base):
    """
    Foto do que precisa ser feito (o vazamento, a parede, o chuveiro), mandada
    pelo cliente junto do pedido. Ajuda o profissional a entender o trabalho e
    a mandar um orçamento certo. PRIVADA como as da contestação: mostra o
    interior da casa, então só os dois do pedido veem (com login).
    """
    __tablename__ = "fotos_pedido"

    id: Mapped[int] = mapped_column(primary_key=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"), index=True)
    arquivo: Mapped[str] = mapped_column(String(100))  # nome na pasta privado/
    enviada_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    pedido: Mapped[Pedido] = relationship(back_populates="fotos")

    @property
    def url(self) -> str:
        """Rota protegida (exige login) que entrega esta foto."""
        return f"/pedidos/{self.pedido_id}/fotos/{self.id}"


class StatusPagamento(str, enum.Enum):
    """Onde está o dinheiro do pedido."""
    AGUARDANDO = "aguardando"  # cobrança criada, o cliente ainda não pagou
    RETIDO = "retido"          # pago; o dinheiro fica GUARDADO, nem com o cliente nem com o prestador
    LIBERADO = "liberado"      # pedido concluído: a parte do prestador (sem a taxa) vai para a conta dele
    DEVOLVIDO = "devolvido"    # pedido cancelado depois de pago: voltou para o cliente
    CANCELADO = "cancelado"    # pedido cancelado antes de pagar: a cobrança foi anulada


class StatusRepasse(str, enum.Enum):
    """A transferência da parte do profissional para a conta de recebimento dele."""
    ENVIANDO = "enviando"      # pedida ao intermediador, esperando a confirmação
    FEITO = "feito"            # caiu na conta de recebimento do profissional
    FALHOU = "falhou"          # o intermediador recusou: a API tenta de novo sozinha
    # Pedimos, mas a resposta não voltou (internet caiu no meio). Pode ter dado
    # certo! Tentar de novo poderia pagar duas vezes: a equipe confere no Asaas.
    VERIFICAR = "verificar"


class Pagamento(Base):
    """
    O pagamento de um pedido. Quem MUDA o status dele:
    - AGUARDANDO -> RETIDO: SÓ o intermediador de pagamento, por um aviso
      assinado (webhook). O app do cliente nunca consegue dizer "paguei".
    - RETIDO -> LIBERADO / DEVOLVIDO: a própria API, seguindo o status do pedido
      (concluído libera; cancelado devolve). Ninguém aperta um botão de "liberar".
    """
    __tablename__ = "pagamentos"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Qual intermediador (por enquanto "simulado"; depois "mercadopago", "asaas"...)
    provedor: Mapped[str] = mapped_column(String(30))
    # O número da cobrança LÁ no intermediador. unique: um aviso nunca cai em dois pagamentos.
    id_externo: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    status: Mapped[StatusPagamento] = mapped_column(Enum(StatusPagamento), default=StatusPagamento.AGUARDANDO)
    # Cópia dos valores do pedido: o aviso do intermediador precisa bater com "valor"
    valor: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    valor_taxa: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    valor_prestador: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # A página de pagamento do intermediador (no Asaas, a "invoiceUrl")
    url_pagamento: Mapped[str | None] = mapped_column(String(300))
    # Como o cliente escolheu pagar: "pix_boleto" ou "cartao" (crédito ou débito)
    forma: Mapped[str] = mapped_column(String(20), default="pix_boleto", server_default="pix_boleto")
    # TAXA DO CARTÃO, paga pelo cliente para cobrir o custo do intermediador. Já está
    # dentro de "valor" (valor = preço do serviço + taxa do cartão). Não muda
    # valor_taxa (3,5% só sobre o preço) nem valor_prestador.
    valor_taxa_cartao: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"), server_default="0")
    # CHARGEBACK: "aberto" (o cliente contestou no banco do cartão), "em_disputa"
    # (mandamos as provas), "revertido" (ganhamos) ou "perdido" (o banco devolveu
    # ao cliente). Enquanto aberto, o repasse ao profissional fica parado.
    chargeback_status: Mapped[str | None] = mapped_column(String(20))
    chargeback_em: Mapped[datetime | None] = mapped_column(DateTime)
    # Quanto foi descontado DESTE repasse para pagar um chargeback perdido antes
    repasse_desconto: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    pago_em: Mapped[datetime | None] = mapped_column(DateTime)
    liberado_em: Mapped[datetime | None] = mapped_column(DateTime)
    devolvido_em: Mapped[datetime | None] = mapped_column(DateTime)
    # REPASSE: a transferência da parte do profissional para a conta de
    # recebimento dele, feita quando o pagamento é LIBERADO
    repasse_status: Mapped["StatusRepasse | None"] = mapped_column(Enum(StatusRepasse))
    # unique: um aviso de transferência nunca cai em dois pagamentos
    repasse_id_externo: Mapped[str | None] = mapped_column(String(100), unique=True)
    repasse_motivo: Mapped[str | None] = mapped_column(String(200))
    repassado_em: Mapped[datetime | None] = mapped_column(DateTime)

    # unique: cada pedido tem no máximo UM pagamento (impossível cobrar duas vezes)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"), unique=True)
    pedido: Mapped[Pedido] = relationship(back_populates="pagamento")

    @property
    def valor_servico(self) -> Decimal:
        """O preço do SERVIÇO (sem a taxa do cartão): é o que vale no recibo e nos ganhos."""
        return self.valor - (self.valor_taxa_cartao or Decimal("0"))


class Avaliacao(Base):
    """Nota de 1 a 5 que o cliente dá depois que o pedido é concluído."""
    __tablename__ = "avaliacoes"
    # Regra garantida pelo PRÓPRIO BANCO: mesmo que alguém esqueça a validação
    # na API, o banco se recusa a gravar uma nota fora de 1 a 5.
    __table_args__ = (CheckConstraint("nota BETWEEN 1 AND 5", name="nota_entre_1_e_5"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    nota: Mapped[int]
    comentario: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # unique=True: o banco não aceita duas avaliações para o mesmo pedido
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"), unique=True)
    pedido: Mapped[Pedido] = relationship(back_populates="avaliacao")
    # A resposta PÚBLICA do profissional (uma só, como no Google e no iFood).
    # Dá a ele o direito de explicar o lado dele para os próximos clientes.
    resposta: Mapped[str | None] = mapped_column(Text)
    respondida_em: Mapped[datetime | None] = mapped_column(DateTime)

    # Uma avaliação pode ter VÁRIOS pontos fortes -> relação 1:N com outra tabela.
    # cascade: se a avaliação for apagada, os pontos fortes dela vão junto.
    # order_by: sem isso o banco devolve em qualquer ordem; pelo id, sai na
    # mesma ordem em que o cliente marcou.
    pontos_fortes_registros: Mapped[list["AvaliacaoPontoForte"]] = relationship(
        back_populates="avaliacao",
        cascade="all, delete-orphan",
        order_by="AvaliacaoPontoForte.id",
    )

    @property
    def autor(self) -> Usuario:
        """Quem avaliou é sempre o cliente do pedido (não precisa de outra coluna)."""
        return self.pedido.cliente

    @property
    def pontos_fortes(self) -> list["PontoForte"]:
        """Atalho: só a lista de pontos fortes, sem os detalhes da tabela."""
        return [registro.ponto_forte for registro in self.pontos_fortes_registros]


class PontoForte(str, enum.Enum):
    """
    Lista FECHADA de pontos fortes (como os "elogios" do Uber).
    Por que não deixar o cliente escrever? Porque com opções fixas dá para
    CONTAR: "12 clientes elogiaram a pontualidade do João". Texto livre já
    existe no comentário.
    """
    PONTUALIDADE = "pontualidade"
    CAPRICHO = "capricho"
    EDUCACAO = "educacao"
    PRECO_JUSTO = "preco_justo"
    LIMPEZA = "limpeza"
    COMUNICACAO = "comunicacao"
    RAPIDEZ = "rapidez"


class AvaliacaoPontoForte(Base):
    """Cada linha = um ponto forte marcado em uma avaliação."""
    __tablename__ = "avaliacao_pontos_fortes"
    # A mesma avaliação não pode marcar o mesmo ponto forte duas vezes
    __table_args__ = (UniqueConstraint("avaliacao_id", "ponto_forte", name="ponto_forte_unico"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    avaliacao_id: Mapped[int] = mapped_column(ForeignKey("avaliacoes.id"))
    ponto_forte: Mapped[PontoForte] = mapped_column(Enum(PontoForte))

    avaliacao: Mapped[Avaliacao] = relationship(back_populates="pontos_fortes_registros")


class Mensagem(Base):
    """
    Uma mensagem do chat de um pedido. A conversa fica PRESA ao pedido: só o
    cliente e o prestador daquele pedido leem e escrevem nela.

    Por que dentro do app e não no WhatsApp? O combinado fica registrado junto
    do pedido (se der problema, dá para ver o que foi acertado) e ninguém
    precisa expor o número de telefone antes de fechar negócio.
    """
    __tablename__ = "mensagens"

    id: Mapped[int] = mapped_column(primary_key=True)
    texto: Mapped[str] = mapped_column(Text)  # pode ser "" quando a mensagem é só a foto
    # Foto PRIVADA (pasta privado/): mostra a casa de alguém, então só sai por
    # uma rota que exige login e confere se a pessoa participa do pedido
    foto: Mapped[str | None] = mapped_column(String(64))
    enviada_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # Vazio = a outra pessoa ainda não viu. Preenchido quando ela abre a conversa.
    lida_em: Mapped[datetime | None] = mapped_column(DateTime)

    # index=True: o app busca "as mensagens do pedido X" o tempo todo; o índice
    # é como o índice de um livro, acha sem ler a tabela inteira
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"), index=True)
    autor_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))

    pedido: Mapped[Pedido] = relationship()
    autor: Mapped[Usuario] = relationship()


class Notificacao(Base):
    """
    Um AVISO para alguém: "Novo pedido", "Ana aceitou", "Nova mensagem"...

    Fica guardado aqui (e não só enviado ao celular) por dois motivos:
    - o app mostra a lista de avisos (o "sininho"), mesmo que o push não chegue;
    - sem push (ex.: no Expo Go), o app pergunta à API se há avisos novos.

    Privacidade: o texto é curto e NUNCA leva endereço, telefone ou o conteúdo
    do chat, porque o push passa pelos servidores da Expo e da Apple/Google.
    """
    __tablename__ = "notificacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)  # quem RECEBE
    # Que tipo de aviso (ex.: "novo_pedido", "mensagem"): o app usa para escolher o ícone
    tipo: Mapped[str] = mapped_column(String(30))
    titulo: Mapped[str] = mapped_column(String(80))
    texto: Mapped[str] = mapped_column(String(200))
    # Tocar no aviso abre este pedido no app
    pedido_id: Mapped[int | None] = mapped_column(ForeignKey("pedidos.id"))
    criada_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    lida_em: Mapped[datetime | None] = mapped_column(DateTime)


class AparelhoPush(Base):
    """
    O "endereço" de push de um celular (Expo push token), para enviar avisos
    mesmo com o app fechado. Um usuário pode ter vários aparelhos.
    Sair da conta naquele celular apaga o endereço: ele para de receber.
    """
    __tablename__ = "aparelhos_push"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    # unique: o mesmo celular nunca fica ligado a duas contas ao mesmo tempo
    token: Mapped[str] = mapped_column(String(200), unique=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class MotivoDenuncia(str, enum.Enum):
    """Lista FECHADA (como os pontos fortes): a equipe consegue contar e priorizar."""
    GOLPE = "golpe"                                    # cobrou por fora, sumiu com o dinheiro...
    ASSEDIO = "assedio"                                # mensagens ou atitudes de assédio
    COMPORTAMENTO_PERIGOSO = "comportamento_perigoso"  # ameaça, violência
    DISCRIMINACAO = "discriminacao"
    PERFIL_FALSO = "perfil_falso"
    OUTRO = "outro"


class Denuncia(Base):
    """
    Alguém avisa a equipe sobre outra pessoa. Num app que manda gente para a
    casa dos outros, isso é questão de SEGURANÇA.

    Sigilo: o denunciado NUNCA fica sabendo quem denunciou (nem que foi
    denunciado): isso protege quem denuncia de retaliação.
    """
    __tablename__ = "denuncias"

    id: Mapped[int] = mapped_column(primary_key=True)
    autor_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    denunciado_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    # Opcional: o pedido em que aconteceu (ajuda a equipe a achar as provas)
    pedido_id: Mapped[int | None] = mapped_column(ForeignKey("pedidos.id"))
    motivo: Mapped[MotivoDenuncia] = mapped_column(Enum(MotivoDenuncia))
    descricao: Mapped[str] = mapped_column(Text)
    criada_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # Preenchidos quando a equipe analisa
    analisada_em: Mapped[datetime | None] = mapped_column(DateTime)
    analisada_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    observacao_equipe: Mapped[str | None] = mapped_column(Text)

    autor: Mapped[Usuario] = relationship(foreign_keys=[autor_id])
    denunciado: Mapped[Usuario] = relationship(foreign_keys=[denunciado_id])


class AssuntoChamado(str, enum.Enum):
    """Do que se trata a mensagem para a equipe (lista fechada: dá para priorizar)."""
    CONTA = "conta"            # não consigo entrar, acho que invadiram minha conta
    PAGAMENTO = "pagamento"
    PEDIDO = "pedido"
    SUGESTAO = "sugestao"
    OUTRO = "outro"


class TentativaLimite(Base):
    """
    Uma tentativa contada pelo limite contra abuso (app/limite.py): login errado,
    cadastro, denúncia... A chave diz a ação e de quem (ex.: "login-email:ana@x.com"
    ou "cadastro-ip:200.1.2.3"). Fica no banco para todos os processos da API
    contarem juntos. O relógio apaga as de mais de 1 dia: não guardamos à toa.
    """
    __tablename__ = "tentativas_limite"

    id: Mapped[int] = mapped_column(primary_key=True)
    chave: Mapped[str] = mapped_column(String(200), index=True)
    momento: Mapped[datetime] = mapped_column(DateTime, index=True)


class Chamado(Base):
    """
    "Fale com a gente": uma mensagem para a equipe, e a resposta dela.

    Quem está logado manda pelo app e recebe a resposta lá (com aviso). Quem
    NÃO consegue entrar (ex.: a conta foi invadida e a senha trocada) manda sem
    login, informando um e-mail: a resposta vai por e-mail.
    """
    __tablename__ = "chamados"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    email_contato: Mapped[str | None] = mapped_column(String(254))  # só sem login
    assunto: Mapped[AssuntoChamado] = mapped_column(Enum(AssuntoChamado))
    mensagem: Mapped[str] = mapped_column(Text)
    pedido_id: Mapped[int | None] = mapped_column(ForeignKey("pedidos.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    resposta: Mapped[str | None] = mapped_column(Text)
    respondido_em: Mapped[datetime | None] = mapped_column(DateTime)
    respondido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))

    usuario: Mapped["Usuario | None"] = relationship(foreign_keys=[usuario_id])


class AreaAtendimento(Base):
    """
    Uma cidade EXTRA onde o profissional atende, além da cidade onde mora.
    Ex.: mora em Olinda, mas também atende em Recife e Paulista. Assim ele
    aparece na busca de quem está nessas cidades.
    """
    __tablename__ = "areas_atendimento"
    __table_args__ = (UniqueConstraint("usuario_id", "cidade", "uf", name="area_atendimento_unica"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    cidade: Mapped[str] = mapped_column(String(100))
    uf: Mapped[str] = mapped_column(String(2))


class HorarioAtendimento(Base):
    """
    O horário PADRÃO do profissional (um por pessoa): é o que o app já sugere
    quando ele marca um dia novo no calendário. Cada dia pode ter o seu
    horário próprio (veja DiaAtendimento).
    Ter esta linha = a agenda está LIGADA (sem ela, o cliente escolhe qualquer hora).

    Horários em MINUTOS desde a meia-noite: 8h30 = 510, 18h = 1080.
    Assim dá para trabalhar com minutos sem guardar hora e minuto separados.
    """
    __tablename__ = "horarios_atendimento"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    inicio_min: Mapped[int] = mapped_column()
    fim_min: Mapped[int] = mapped_column()
    # Pausa (ex.: almoço). As duas vazias = sem pausa
    pausa_inicio_min: Mapped[int | None] = mapped_column()
    pausa_fim_min: Mapped[int | None] = mapped_column()


class DiaAtendimento(Base):
    """
    Um dia que o profissional marcou no calendário, com o horário DAQUELE dia
    (ex.: segunda das 8h às 17h30; sábado só das 8h às 12h). Minutos desde a meia-noite.
    """
    __tablename__ = "dias_atendimento"
    __table_args__ = (UniqueConstraint("usuario_id", "data", name="dia_atendimento_unico"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    data: Mapped[date] = mapped_column(Date)
    inicio_min: Mapped[int] = mapped_column()
    fim_min: Mapped[int] = mapped_column()
    pausa_inicio_min: Mapped[int | None] = mapped_column()
    pausa_fim_min: Mapped[int | None] = mapped_column()


class VisitaPerfil(Base):
    """
    Quantas vezes o perfil do profissional foi aberto em cada dia.
    Só o NÚMERO: não guardamos quem visitou (LGPD: não precisamos saber).
    """
    __tablename__ = "visitas_perfil"
    __table_args__ = (UniqueConstraint("prestador_id", "dia", name="visita_por_dia"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    prestador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    dia: Mapped[date] = mapped_column(Date)
    total: Mapped[int] = mapped_column(default=0, server_default="0")


class Favorito(Base):
    """O cliente "salva" um profissional de que gostou, para chamar de novo depois."""
    __tablename__ = "favoritos"
    __table_args__ = (UniqueConstraint("usuario_id", "prestador_id", name="favorito_unico"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    prestador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    prestador: Mapped[Usuario] = relationship(foreign_keys=[prestador_id])


class Bloqueio(Base):
    """
    "Não quero mais contato com esta pessoa." Vale para os DOIS lados: nenhum
    dos dois consegue fazer pedido ao outro nem mandar mensagem.
    A pessoa bloqueada não é avisada (como no WhatsApp).
    """
    __tablename__ = "bloqueios"
    # A mesma pessoa não bloqueia a mesma outra duas vezes
    __table_args__ = (UniqueConstraint("quem_bloqueou_id", "bloqueado_id", name="bloqueio_unico"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    quem_bloqueou_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    bloqueado_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    bloqueado: Mapped[Usuario] = relationship(foreign_keys=[bloqueado_id])


# ---------------------------------------------------------------------------
# Média e total de avaliações do prestador, calculados PELO BANCO.
#
# column_property = um "campo calculado": não é uma coluna de verdade na tabela
# usuarios; toda vez que um usuário é carregado, o SQLAlchemy roda junto uma
# subconsulta. Em SQL, seria algo assim:
#
#   SELECT ROUND(AVG(avaliacoes.nota), 1)
#   FROM avaliacoes JOIN pedidos ON pedidos.id = avaliacoes.pedido_id
#   WHERE pedidos.prestador_id = usuarios.id
#
# Fica aqui embaixo porque precisa que Pedido e Avaliacao já existam.
# ---------------------------------------------------------------------------
Usuario.media_avaliacoes = column_property(
    select(func.round(func.avg(Avaliacao.nota), 1))
    .join(Pedido, Pedido.id == Avaliacao.pedido_id)
    .where(Pedido.prestador_id == Usuario.id)
    .correlate_except(Avaliacao, Pedido)
    .scalar_subquery()
)
# Quantos trabalhos o prestador já terminou pelo app. Gera confiança no perfil
# ("32 serviços concluídos") e também é calculado pelo banco, sem coluna nova.
Usuario.servicos_concluidos = column_property(
    select(func.count(Pedido.id))
    .where(Pedido.prestador_id == Usuario.id, Pedido.status == StatusPedido.CONCLUIDO)
    .correlate_except(Pedido)
    .scalar_subquery()
)
# Oferece serviços? = tem pelo menos um serviço cadastrado (mesmo que pausado;
# os excluídos não contam).
# Calculado, e não uma coluna "tipo": é impossível ficar "prestador sem serviço"
# ou "com serviço mas marcado como cliente". EXISTS para no primeiro que achar.
Usuario.oferece_servicos = column_property(
    select(Servico.id)
    .where(Servico.prestador_id == Usuario.id, Servico.excluido_em.is_(None))
    .correlate_except(Servico)
    .exists()
)
Usuario.total_avaliacoes = column_property(
    select(func.count(Avaliacao.id))
    .join(Pedido, Pedido.id == Avaliacao.pedido_id)
    .where(Pedido.prestador_id == Usuario.id)
    .correlate_except(Avaliacao, Pedido)
    .scalar_subquery()
)
