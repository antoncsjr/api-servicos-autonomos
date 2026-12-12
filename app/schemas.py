"""
Schemas = o FORMATO dos dados que entram e saem da API (JSON).

Por que separar dos models?
- O model é como o dado fica no BANCO (tem senha_hash, por exemplo).
- O schema é o que o CLIENTE da API vê/envia (recebe "senha", mas nunca devolve).
O Pydantic também valida tudo sozinho: e-mail inválido, preço negativo etc.
"""
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    AfterValidator, AliasChoices, BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator,
)

from app import cidades, config
from app.moderacao import sem_ofensa
from app.senhas import problema_da_senha
from app.models import (
    AssuntoChamado, MotivoDenuncia, PontoForte, StatusPagamento, StatusPedido, TipoConsentimento, UnidadePreco,
)
from app.documentos import normalizar_cpf, normalizar_cpf_ou_cnpj, so_digitos


# ---------- Login ----------
class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    # Em quantos SEGUNDOS o access token expira. O app usa isso para renovar
    # um pouco antes de vencer, sem o usuário perceber.
    expires_in: int


def _senha_valida(senha: str) -> str:
    problema = problema_da_senha(senha)
    if problema:
        raise ValueError(problema)
    return senha


# Senha NOVA (cadastro, troca, redefinição): mínimo 8, máximo 72 bytes, nada de
# senha da lista das mais usadas. Regras em app/senhas.py.
SenhaNova = Annotated[str, AfterValidator(_senha_valida), Field(description="Mínimo de 8 caracteres")]


class TrocaSenha(BaseModel):
    """
    Pedimos a senha ATUAL de novo: se alguém pegar o celular desbloqueado da
    pessoa, não consegue trocar a senha (e roubar a conta) sem saber a atual.
    """
    senha_atual: str = Field(max_length=200)
    nova_senha: SenhaNova


class EsqueciSenha(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def _email(cls, valor: str) -> str:
        return normalizar_email(valor)


class RedefinirSenha(BaseModel):
    email: str
    codigo: str = Field(pattern=r"^\d{6}$", description="Os 6 números que chegaram por e-mail")
    nova_senha: SenhaNova

    @field_validator("email")
    @classmethod
    def _email(cls, valor: str) -> str:
        return normalizar_email(valor)


class RefreshTokenEntrada(BaseModel):
    refresh_token: str


# ---------- Usuário ----------
def normalizar_email(email: str) -> str:
    """
    E-mail sempre minúsculo e sem espaços: "Ana@Teste.com " -> "ana@teste.com".
    Sem isso, "Ana@..." e "ana@..." virariam duas contas, e o login falharia
    por causa de uma letra maiúscula que o celular colocou sozinho.
    """
    return email.strip().lower()


# As 27 unidades da federação. Literal = a API só aceita exatamente um destes textos.
UF = Literal[
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
    "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
]


def normalizar_telefone(valor: str) -> str:
    """
    Guarda só os números, com DDD: "(81) 99999-9999" -> "81999999999".
    Aceita também com o +55 do Brasil na frente. Fixo tem 10 números; celular, 11.
    """
    numeros = re.sub(r"\D", "", valor)
    if len(numeros) in (12, 13) and numeros.startswith("55"):
        numeros = numeros[2:]  # tira o código do país
    if len(numeros) not in (10, 11) or numeros[0] == "0":
        raise ValueError("Telefone inválido. Use o DDD + número, ex.: (81) 99999-9999")
    return numeros


def normalizar_cidade(valor: str) -> str:
    """"  recife  " -> "recife" (espaços sobrando fora). Mínimo de 2 letras."""
    valor = " ".join(valor.split())
    if len(valor) < 2:
        raise ValueError("Escreva o nome da sua cidade")
    return valor


# ---------- Notificações ----------
class NotificacaoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tipo: str
    titulo: str
    texto: str
    pedido_id: int | None
    criada_em: datetime
    lida_em: datetime | None


class PreferenciasDeAvisos(BaseModel):
    """Quais avisos opcionais fazem o celular tocar (os essenciais chegam sempre)."""
    model_config = ConfigDict(from_attributes=True)
    push_mensagens: bool
    push_lembretes: bool
    push_avaliacoes: bool


class AvisosDoPedido(BaseModel):
    pedido_id: int
    quantidade: int


class NotificacoesNaoLidas(BaseModel):
    total: int
    # Avisos não lidos de cada pedido (aceito, pago, concluído...), para a bolinha da aba
    # Serviços. Sem os de "mensagem nova": essas o app já conta pelo chat.
    por_pedido: list[AvisosDoPedido] = []


class MarcarNotificacoesLidas(BaseModel):
    """Sem pedido_id: marca TODAS. Com pedido_id: só as daquele pedido."""
    pedido_id: int | None = None


class AparelhoEntrada(BaseModel):
    """O endereço de push que o app recebe da Expo: ExponentPushToken[xxxxxxxx]."""
    token: str = Field(max_length=200, pattern=r"^Expo(nent)?PushToken\[[A-Za-z0-9_\-]+\]$")


class CidadeResposta(BaseModel):
    """Uma cidade da lista do IBGE. id = código do município no IBGE."""
    id: int
    nome: str
    uf: str


class UsuarioCriar(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    email: EmailStr
    senha: SenhaNova
    # Obrigatórios: quem oferece serviços é encontrado pela cidade, e quem
    # contrata mostra ao prestador de onde vem o pedido. O ENDEREÇO completo
    # não é pedido aqui: só no pedido, e só o prestador daquele pedido vê.
    telefone: str = Field(description="Com DDD. Ex.: (81) 99999-9999")
    cidade: str = Field(max_length=100)
    uf: UF = Field(description="Sigla do estado. Ex.: PE")
    # Não existe mais "tipo" (cliente/prestador): a conta é uma só. Se um app
    # antigo ainda mandar "tipo", o Pydantic simplesmente ignora o campo.
    bio: str | None = None
    # LGPD: o app mostra os termos e a política de privacidade, e a pessoa marca
    # as caixinhas. Sem os dois "true", o cadastro é recusado (422).
    aceite_termos_e_privacidade: bool = Field(
        description="A pessoa leu e aceitou os Termos de Uso e a Política de Privacidade",
    )
    declara_maior_de_18: bool = Field(description="A pessoa declara ter 18 anos ou mais")

    @field_validator("email")
    @classmethod
    def email_minusculo(cls, valor: str) -> str:
        return normalizar_email(valor)

    @field_validator("nome")
    @classmethod
    def nome_arrumado(cls, valor: str) -> str:
        # "  ana   souza " -> "ana souza" (e só espaços não vale como nome)
        valor = " ".join(valor.split())
        if len(valor) < 2:
            raise ValueError("Escreva seu nome (pelo menos 2 letras)")
        return sem_ofensa(valor)  # o nome aparece no perfil e nas avaliações

    @field_validator("telefone")
    @classmethod
    def telefone_valido(cls, valor: str) -> str:
        return normalizar_telefone(valor)

    @field_validator("cidade")
    @classmethod
    def cidade_valida(cls, valor: str) -> str:
        return normalizar_cidade(valor)

    # "after" = roda depois dos campos, quando já temos cidade E estado juntos.
    # A cidade precisa existir NAQUELE estado (lista do IBGE) e é guardada com o
    # nome oficial: "sao paulo" + SP -> "São Paulo".
    @model_validator(mode="after")
    def cidade_existe_no_estado(self):
        self.cidade = cidades.validar(self.cidade, self.uf)
        return self

    @field_validator("aceite_termos_e_privacidade", "declara_maior_de_18")
    @classmethod
    def precisa_ser_verdadeiro(cls, valor: bool, info) -> bool:
        if not valor:
            mensagens = {
                "aceite_termos_e_privacidade": "É preciso aceitar os Termos de Uso e a Política de Privacidade",
                "declara_maior_de_18": "O Home In Work é apenas para maiores de 18 anos",
            }
            raise ValueError(mensagens[info.field_name])
        return valor


class TrocaEmail(BaseModel):
    """Trocar o e-mail exige a senha atual (o celular pode estar na mão de outra pessoa)."""
    senha_atual: str = Field(max_length=200)
    email_novo: EmailStr

    @field_validator("email_novo")
    @classmethod
    def email_minusculo(cls, valor: str) -> str:
        return normalizar_email(valor)


class ConfirmarEmail(BaseModel):
    codigo: str = Field(pattern=r"^\d{6}$", description="Os 6 números que chegaram por e-mail")


class UsuarioAtualizar(BaseModel):
    """
    LGPD art. 18, III: direito de CORRIGIR dados.
    Todos os campos são opcionais: só muda o que for enviado.
    Mas telefone, cidade e estado, se enviados, não podem ser APAGADOS (null):
    são obrigatórios. Dá para trocar, não para deixar sem.
    Se a cidade é da lista do IBGE é conferido na rota (PATCH /me), porque
    pode precisar do estado que já está salvo (ex.: só a cidade foi enviada).
    """
    nome: str | None = Field(None, min_length=2, max_length=120)
    email: EmailStr | None = None
    telefone: str | None = None
    cidade: str | None = Field(None, max_length=100)
    uf: UF | None = None
    bio: str | None = Field(None, max_length=1000)

    _ofensa = field_validator("nome", "bio")(classmethod(lambda cls, v: sem_ofensa(v)))

    @field_validator("email")
    @classmethod
    def email_minusculo(cls, valor: str | None) -> str | None:
        return normalizar_email(valor) if valor else valor

    # Estes validadores só rodam quando o campo VEIO na requisição
    @field_validator("telefone")
    @classmethod
    def telefone_valido(cls, valor: str | None) -> str:
        if valor is None:
            raise ValueError("O telefone é obrigatório")
        return normalizar_telefone(valor)

    @field_validator("cidade")
    @classmethod
    def cidade_valida(cls, valor: str | None) -> str:
        if valor is None:
            raise ValueError("A cidade é obrigatória")
        return normalizar_cidade(valor)

    @field_validator("uf")
    @classmethod
    def uf_obrigatoria(cls, valor: str | None) -> str:
        if valor is None:
            raise ValueError("O estado é obrigatório")
        return valor


class UsuarioResposta(BaseModel):
    """Dados COMPLETOS: só para o próprio usuário (ex.: /auth/me)."""
    # from_attributes: permite converter um model do SQLAlchemy direto neste schema
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    email: str
    telefone: str | None
    cidade: str | None
    uf: str | None
    bio: str | None
    foto_perfil: str | None
    criado_em: datetime
    # False em contas antigas sem cidade/estado/telefone: o app pede para completar
    cadastro_completo: bool
    # True quando a pessoa tem pelo menos um serviço cadastrado: o app mostra
    # "Meus serviços" e a aba "Recebi" nos pedidos
    oferece_servicos: bool
    # Calculados pelo banco (veja column_property em models.py). Sem avaliações, ficam vazios.
    media_avaliacoes: float | None
    total_avaliacoes: int
    # True só para a equipe do Home In Work: o app pode mostrar a área de disputas
    eh_admin: bool = False
    verificado: bool = False  # selo de perfil verificado (só a equipe marca)
    verificado_em: datetime | None = None
    # False até a pessoa digitar o código que mandamos para o e-mail (rotas /me/email)
    email_confirmado: bool = False
    # Repare: NÃO existe campo de senha aqui. Ela nunca sai da API.


# ---------- Categoria ----------
class CategoriaCriar(BaseModel):
    nome: str = Field(min_length=2, max_length=80)

    # Arruma o nome ANTES de salvar: "  pintura   de  parede " -> "Pintura de parede".
    # Assim a lista do app fica bonita e padronizada, não importa como foi digitado.
    @field_validator("nome")
    @classmethod
    def arrumar_nome(cls, valor: str) -> str:
        valor = " ".join(valor.split())  # tira espaços das pontas e os repetidos no meio
        if len(valor) < 2:
            raise ValueError("Escreva o nome da categoria (pelo menos 2 letras)")
        return valor[0].upper() + valor[1:]  # só a 1ª letra maiúscula; o resto fica como digitado


class CategoriaResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nome: str


# ---------- Foto ----------
class FotoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    caminho: str
    legenda: str | None


# ---------- Serviço ----------
# Duração de um trabalho: de 30 em 30 minutos, de meia hora até 12 horas
# (as mesmas regras de app/agenda.py). None = "a combinar".
DURACAO_PASSO, DURACAO_MINIMA, DURACAO_MAXIMA = 30, 30, 720


def validar_duracao(valor: int | None) -> int | None:
    if valor is None:
        return None
    if valor < DURACAO_MINIMA or valor > DURACAO_MAXIMA or valor % DURACAO_PASSO:
        raise ValueError("A duração vai de 30 minutos a 12 horas, de meia em meia hora")
    return valor


def para_horario_local(valor: datetime) -> datetime:
    # Se vier com fuso horário (ex.: -03:00), convertemos para o horário local sem fuso,
    # que é como guardamos no banco
    if valor.tzinfo is not None:
        valor = valor.astimezone().replace(tzinfo=None)
    return valor


class ServicoCriar(BaseModel):
    titulo: str = Field(min_length=3, max_length=120)
    descricao: str | None = None
    preco: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    unidade_preco: UnidadePreco
    categoria_id: int
    # Quanto tempo o trabalho costuma levar (60 = 1h, 240 = meio período,
    # 480 = dia inteiro). null = "a combinar" com o cliente.
    duracao_minutos: int | None = Field(60, description="Em minutos. null = a combinar")

    _duracao = field_validator("duracao_minutos")(classmethod(lambda cls, v: validar_duracao(v)))
    _ofensa = field_validator("titulo", "descricao")(classmethod(lambda cls, v: sem_ofensa(v)))


class ServicoAtualizar(BaseModel):
    """
    Tudo opcional: o prestador manda só o que quer mudar.
    Ex.: {"preco": "90.00"} muda só o preço. {"ativo": false} desativa o serviço.
    """
    titulo: str | None = Field(None, min_length=3, max_length=120)
    descricao: str | None = None
    preco: Decimal | None = Field(None, gt=0, max_digits=10, decimal_places=2)
    unidade_preco: UnidadePreco | None = None
    categoria_id: int | None = None
    ativo: bool | None = None
    # null aqui É permitido: vira "a combinar"
    duracao_minutos: int | None = None

    _duracao = field_validator("duracao_minutos")(classmethod(lambda cls, v: validar_duracao(v)))
    _ofensa = field_validator("titulo", "descricao")(classmethod(lambda cls, v: sem_ofensa(v)))

    # "Não enviar" o campo = não mudar. Mas enviar null num campo obrigatório
    # (ex.: {"preco": null}) é erro: um serviço não pode ficar sem preço.
    # A descrição fica de fora: ela pode ser apagada com null.
    @field_validator("titulo", "preco", "unidade_preco", "categoria_id", "ativo")
    @classmethod
    def nao_pode_ficar_vazio(cls, valor):
        if valor is None:
            raise ValueError("Este campo não pode ficar vazio")
        return valor


class PrestadorResumo(BaseModel):
    """Versão curta do prestador, para aparecer dentro do serviço (cartão da busca)."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    nome: str
    cidade: str | None
    uf: str | None
    foto_perfil: str | None
    media_avaliacoes: float | None
    total_avaliacoes: int
    verificado: bool = False  # selo: a equipe conferiu a identidade


class ServicoNoPerfil(BaseModel):
    """Serviço dentro do perfil: igual ao ServicoResposta, mas sem repetir o prestador."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    titulo: str
    descricao: str | None
    preco: Decimal
    unidade_preco: UnidadePreco
    duracao_minutos: int | None = None  # None = "a combinar"
    ativo: bool
    categoria: CategoriaResposta
    fotos: list[FotoResposta]


class ServicoResposta(ServicoNoPerfil):
    # Herança: tem todos os campos do ServicoNoPerfil + o resumo do prestador
    prestador: PrestadorResumo
    # Só na busca "perto de mim": a quantos km (aproximados) o profissional está
    distancia_km: float | None = None


class ItemTimeline(BaseModel):
    """Um cartão da tela de Início: um serviço que ganhou fotos novas de trabalhos."""
    servico: ServicoResposta
    ultima_foto_em: datetime  # quando o prestador postou a foto mais recente


# ---------- Pedido ----------
class PedidoCriar(BaseModel):
    servico_id: int
    data_desejada: datetime = Field(description="Quando o serviço deve ser feito. Ex.: 2027-01-15T14:00:00")
    endereco: str = Field(min_length=5, max_length=255)
    observacoes: str | None = None

    # Validador personalizado: o Pydantic chama esta função sozinho
    @field_validator("data_desejada")
    @classmethod
    def data_no_futuro(cls, valor: datetime) -> datetime:
        valor = para_horario_local(valor)
        if valor <= datetime.now():
            raise ValueError("A data desejada precisa ser no futuro")
        return valor


class PedidoMudarStatus(BaseModel):
    status: StatusPedido
    # Ao recusar ou cancelar: o porquê, para a outra pessoa entender.
    # Obrigatório quando o PROFISSIONAL cancela um pedido já aceito.
    motivo: str | None = Field(None, max_length=200)


class UsuarioResumo(BaseModel):
    """A outra pessoa do pedido. Cidade e estado: o prestador sabe de ONDE vem o pedido."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    nome: str
    telefone: str | None
    cidade: str | None = None
    uf: str | None = None


class ServicoResumo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    titulo: str
    # O app usa para saber se o pedido é "sob orçamento" (aí o profissional não aceita direto)
    unidade_preco: UnidadePreco
    duracao_minutos: int | None = None  # a duração do anúncio (None = a combinar)


class PagamentoResumo(BaseModel):
    """Situação do dinheiro do pedido (sem o número interno da cobrança)."""
    model_config = ConfigDict(from_attributes=True)

    status: StatusPagamento
    valor: Decimal  # o que o cliente paga (no cartão: preço + taxa do cartão)
    forma: str = "pix_boleto"  # "pix_boleto" ou "cartao"
    valor_taxa_cartao: Decimal = Decimal("0")
    criado_em: datetime
    pago_em: datetime | None
    liberado_em: datetime | None
    devolvido_em: datetime | None


class PagamentoCriar(BaseModel):
    """
    Corpo (opcional) do "quero pagar". O CPF só é pedido quando o intermediador
    exige (o Asaas exige no primeiro pagamento). Ele vai direto para o
    intermediador: a API não guarda o CPF.
    """
    cpf: str | None = None
    # Pix ou boleto (sem taxa extra) ou cartão de crédito/débito (+ taxa do cartão)
    forma: Literal["pix_boleto", "cartao"] = "pix_boleto"

    @field_validator("cpf")
    @classmethod
    def cpf_valido(cls, valor: str | None) -> str | None:
        if valor is None or not valor.strip():
            return None
        return normalizar_cpf(valor)


class CobrancaResposta(BaseModel):
    """Resposta do "quero pagar": o link onde o cliente paga e o pedido atualizado."""
    link_pagamento: str
    pedido: "PedidoResposta"


class OpcaoPagamento(BaseModel):
    """Uma forma de pagar o pedido, com o total que o cliente vai pagar nela."""
    forma: str  # "pix_boleto" ou "cartao"
    titulo: str
    total: Decimal
    taxa_cartao: Decimal = Decimal("0")
    disponivel: bool = True
    motivo: str | None = None  # por que não está disponível (ex.: acima do limite)


class ChargebackResumo(BaseModel):
    """Para a equipe: um pagamento no cartão que o cliente contestou no banco."""
    pagamento_id: int
    pedido_id: int
    valor: Decimal
    valor_prestador: Decimal
    status_pagamento: StatusPagamento
    chargeback_status: str
    chargeback_em: datetime | None
    servico: str


class ChargebackDecidir(BaseModel):
    """
    A equipe registra o andamento: "em_disputa" (mandou as provas ao Asaas),
    "revertido" (ganhou: o repasse volta a andar) ou "perdido" (o banco devolveu ao cliente).
    """
    situacao: Literal["em_disputa", "revertido", "perdido"]


class TaxaPlataforma(BaseModel):
    percentual: Decimal  # a porcentagem que vale HOJE (menor durante o lançamento)
    minimo: Decimal  # a taxa nunca fica abaixo disto, em reais
    descricao: str
    # Lançamento: até quando vale a taxa menor, e quanto passa a ser depois
    # (vazio = não há promoção)
    lancamento_ate: date | None = None
    percentual_depois: Decimal | None = None


class OrcamentoEnviar(BaseModel):
    valor: Decimal = Field(gt=0, le=config.ORCAMENTO_VALOR_MAXIMO, decimal_places=2, description="Em reais. Ex.: 850.00")
    descricao: str = Field(
        min_length=config.ORCAMENTO_DESCRICAO_MINIMA, max_length=2000,
        description="O que está incluído: material, quantos dias, etc.",
    )

    @field_validator("descricao")
    @classmethod
    def _descricao(cls, valor: str) -> str:
        valor = valor.strip()
        if len(valor) < config.ORCAMENTO_DESCRICAO_MINIMA:
            raise ValueError("Explique o que o orçamento inclui (material, prazo...)")
        return valor


class OrcamentoResposta(BaseModel):
    aceitar: bool


# ---------- Conta de recebimento e ganhos do profissional ----------
TIPOS_EMPRESA = Literal["MEI", "LIMITED", "INDIVIDUAL", "ASSOCIATION"]


class ContaRecebimentoCriar(BaseModel):
    """
    Dados que o Asaas exige para abrir a conta de recebimento do profissional.
    Vão DIRETO para o Asaas: a API não guarda CPF, nascimento, renda nem endereço
    (minimização, LGPD). Nome, e-mail e celular já estão no cadastro.
    Pede a senha: é a conta para onde vai o dinheiro.
    """
    cpf_cnpj: str = Field(description="CPF (pessoa física) ou CNPJ (MEI ou empresa)")
    data_nascimento: date | None = Field(default=None, description="Obrigatória para CPF")
    tipo_empresa: TIPOS_EMPRESA | None = Field(default=None, description="Obrigatório para CNPJ")
    renda_mensal: Decimal = Field(gt=0, max_digits=12, decimal_places=2, description="Renda ou faturamento por mês")
    cep: str
    endereco: str = Field(min_length=3, max_length=120, description="Rua, avenida...")
    numero: str = Field(min_length=1, max_length=10)
    complemento: str | None = Field(default=None, max_length=60)
    bairro: str = Field(min_length=2, max_length=60)
    senha: str

    @field_validator("cpf_cnpj")
    @classmethod
    def _documento(cls, valor: str) -> str:
        return normalizar_cpf_ou_cnpj(valor)

    @field_validator("cep")
    @classmethod
    def _cep(cls, valor: str) -> str:
        numeros = so_digitos(valor)
        if len(numeros) != 8:
            raise ValueError("CEP inválido. Use os 8 números, ex.: 50000-000.")
        return numeros

    @model_validator(mode="after")
    def _pessoa_ou_empresa(self):
        if len(self.cpf_cnpj) == 11:
            if self.data_nascimento is None:
                raise ValueError("Informe a data de nascimento.")
            hoje = date.today()
            idade = hoje.year - self.data_nascimento.year - (
                (hoje.month, hoje.day) < (self.data_nascimento.month, self.data_nascimento.day)
            )
            if not 18 <= idade <= 120:
                raise ValueError("Para receber pelo app é preciso ter 18 anos ou mais.")
        elif self.tipo_empresa is None:
            raise ValueError("Informe o tipo da empresa (MEI, individual, limitada ou associação).")
        return self


class ContaRecebimentoResposta(BaseModel):
    # nao_cadastrada | em_analise (Asaas conferindo documentos) | aprovada | recusada
    situacao: Literal["nao_cadastrada", "em_analise", "aprovada", "recusada"]
    # True = sem ela o profissional não consegue aceitar pedidos (com o Asaas ligado)
    exigida: bool


class RepasseResposta(BaseModel):
    """Um serviço pago, do ponto de vista do profissional: quanto foi e onde está o dinheiro."""
    pedido_id: int
    servico: str
    data_servico: datetime
    valor: Decimal  # o que o cliente pagou
    valor_taxa: Decimal  # a taxa do Home In Work
    valor_prestador: Decimal  # o que fica para o profissional
    # a_receber: guardado até o serviço ser confirmado | enviando: a caminho da conta
    # recebido: já está na conta de recebimento | falhou / verificar: estamos resolvendo
    situacao: Literal["a_receber", "enviando", "recebido", "falhou", "verificar"]
    recebido_em: datetime | None


class HorarioPropor(BaseModel):
    """O profissional propõe outro dia/hora e quanto tempo o trabalho vai levar."""
    data: datetime = Field(description="Novo começo. Ex.: 2027-01-15T14:00:00")
    duracao_minutos: int = Field(description="Quanto tempo o trabalho leva, em minutos (30 a 720)")

    @field_validator("data")
    @classmethod
    def _data(cls, valor: datetime) -> datetime:
        valor = para_horario_local(valor)
        if valor <= datetime.now():
            raise ValueError("O novo horário precisa ser no futuro")
        if valor.second or valor.microsecond or valor.minute % 5:
            raise ValueError("Escolha um horário de 5 em 5 minutos (ex.: 14:00, 14:05)")
        return valor

    _duracao = field_validator("duracao_minutos")(classmethod(lambda cls, v: validar_duracao(v)))


class HorarioResposta(BaseModel):
    aceitar: bool


class TempoEstender(BaseModel):
    """O trabalho vai passar do previsto: quanto tempo a mais (de 30 em 30 minutos)."""
    minutos: int = Field(ge=30, le=480, description="Ex.: 60 = mais 1 hora")

    @field_validator("minutos")
    @classmethod
    def _minutos(cls, valor: int) -> int:
        if valor % DURACAO_PASSO:
            raise ValueError("Estenda de meia em meia hora (30, 60, 90...)")
        return valor


class PedidoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: StatusPedido
    data_desejada: datetime
    # Quanto tempo o trabalho segura da agenda (None = a combinar)
    duracao_minutos: int | None = None
    endereco: str
    observacoes: str | None
    cancelado_por: str | None = None
    motivo_cancelamento: str | None = None
    preco_no_pedido: Decimal  # o que o cliente paga
    # Taxa do Home In Work (sai da parte do prestador) e o que sobra para ele
    taxa_percentual: Decimal
    valor_taxa: Decimal
    valor_prestador: Decimal
    # Vazio enquanto o cliente não pediu para pagar
    pagamento: PagamentoResumo | None = None
    servico: ServicoResumo
    cliente: UsuarioResumo
    prestador: UsuarioResumo
    criado_em: datetime
    atualizado_em: datetime
    # Orçamento (vazio enquanto o profissional não mandou)
    orcamento_valor: Decimal | None = None
    orcamento_descricao: str | None = None
    orcamento_enviado_em: datetime | None = None
    orcamento_aceito: bool | None = None
    orcamento_respondido_em: datetime | None = None
    # Outro horário proposto pelo profissional (vazio enquanto ele não propôs)
    horario_proposto: datetime | None = None
    duracao_proposta: int | None = None
    horario_proposto_em: datetime | None = None
    horario_aceito: bool | None = None
    horario_respondido_em: datetime | None = None
    # Código de início: só aparece para o CLIENTE (para o prestador, sempre vazio).
    # Se o prestador visse, poderia "iniciar" sem ter ido até a casa.
    codigo_inicio: str | None = None
    # Linha do tempo (UTC): servem de prova se houver discordância
    iniciado_em: datetime | None = None
    finalizado_em: datetime | None = None
    prazo_confirmacao: datetime | None = None
    contestado_em: datetime | None = None
    motivo_contestacao: str | None = None
    # A defesa do prestador (vazia enquanto ele não respondeu)
    resposta_contestacao: str | None = None
    respondido_em: datetime | None = None
    # As fotos-prova dos DOIS lados (veja "lado"). "url" é uma rota que EXIGE login
    fotos_contestacao: list["FotoContestacaoResposta"] = []
    # Fotos do que precisa ser feito (o cliente manda junto do pedido)
    fotos: list["FotoPedidoResposta"] = []
    # Decisão da equipe, quando os dois não se acertaram: "liberar" ou "devolver".
    # Quem decidiu NÃO aparece (protege a pessoa da equipe), mas o porquê sim.
    decisao_disputa: str | None = None
    justificativa_decisao: str | None = None
    decidido_em: datetime | None = None
    concluido_em: datetime | None = None
    # Quando ESTA pessoa tirou o pedido da lista (vazio = está na lista normal)
    arquivado_em: datetime | None = None
    concluido_automaticamente: bool = False
    # Vazio enquanto o cliente não avaliou. O app usa isso para decidir se
    # mostra o botão "Avaliar" ou a avaliação já feita.
    # Entre aspas porque AvaliacaoResposta só é definida mais abaixo no arquivo
    # (o model_rebuild() no final resolve isso).
    avaliacao: "AvaliacaoResposta | None" = None
    # Só para o PROFISSIONAL do pedido (para o cliente, sempre vazios):
    # a nota que ele deu ao cliente neste pedido e a reputação geral do cliente
    nota_cliente: int | None = None
    reputacao_cliente: "ReputacaoCliente | None" = None
    # O recibo já pode ser baixado (serviço concluído e dinheiro liberado)
    recibo_disponivel: bool = False


class ReputacaoCliente(BaseModel):
    """Como outros profissionais avaliaram este cliente (média e quantas notas)."""
    media: float | None
    total: int


class AvaliacaoClienteCriar(BaseModel):
    nota: int = Field(ge=1, le=5, description="De 1 a 5: como foi atender este cliente")


class NotaComoCliente(BaseModel):
    """Na exportação de dados: cada nota que a pessoa recebeu de um profissional."""
    model_config = ConfigDict(from_attributes=True)
    pedido_id: int
    nota: int
    avaliado_em: datetime | None


# ---------- Avaliação ----------
class AvaliacaoCriar(BaseModel):
    nota: int = Field(ge=1, le=5, description="De 1 a 5 estrelas")
    comentario: str | None = Field(None, max_length=1000)
    pontos_fortes: list[PontoForte] = Field(
        default_factory=list,
        max_length=3,
        description="Opcional. Até 3 pontos fortes do prestador.",
    )
    _ofensa = field_validator("comentario")(classmethod(lambda cls, v: sem_ofensa(v)))

    @field_validator("pontos_fortes")
    @classmethod
    def remover_repetidos(cls, valor: list[PontoForte]) -> list[PontoForte]:
        # dict.fromkeys remove repetidos mantendo a ordem original
        return list(dict.fromkeys(valor))


class AutorAvaliacao(BaseModel):
    """
    Só o NOME de quem avaliou. As avaliações são públicas, então não podemos
    mostrar telefone ou e-mail do cliente aqui (privacidade!).
    """
    model_config = ConfigDict(from_attributes=True)
    nome: str


class AvaliacaoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nota: int
    comentario: str | None
    criado_em: datetime
    pedido_id: int
    autor: AutorAvaliacao
    pontos_fortes: list[PontoForte]
    resposta: str | None = None  # a resposta pública do profissional
    respondida_em: datetime | None = None


class RespostaAvaliacao(BaseModel):
    texto: str = Field(max_length=1000)

    @field_validator("texto")
    @classmethod
    def _texto(cls, valor: str) -> str:
        valor = valor.strip()
        if len(valor) < 2:
            raise ValueError("Escreva a sua resposta")
        return sem_ofensa(valor)


class ContagemPontoForte(BaseModel):
    ponto_forte: PontoForte
    quantidade: int


class AvaliacoesDoPrestador(BaseModel):
    prestador_id: int
    media: float | None
    total: int
    # Ex.: [{"ponto_forte": "pontualidade", "quantidade": 12}, ...] do mais citado ao menos citado
    pontos_fortes: list[ContagemPontoForte]
    avaliacoes: list[AvaliacaoResposta]


# ---------- Perfil do prestador ----------
class CidadeUF(BaseModel):
    """Uma cidade da lista oficial do IBGE, sempre com o estado."""
    model_config = ConfigDict(from_attributes=True)
    cidade: str
    uf: str = Field(min_length=2, max_length=2)

    @field_validator("uf")
    @classmethod
    def _uf(cls, valor: str) -> str:
        return valor.upper()

    @model_validator(mode="after")
    def _cidade_existe(self):
        self.cidade = cidades.validar(self.cidade, self.uf)
        return self


MAXIMO_CIDADES_ATENDIDAS = 30


# ---------- Agenda ----------
# Os horários andam de 5 em 5 minutos (8h00, 8h05...): minuto "quebrado"
# como 8h07 não tem uso numa agenda e só complica a escolha do cliente
PASSO_MINUTOS = 5


class HorarioDoDia(BaseModel):
    """
    Ex.: {"inicio": 480, "fim": 1050, "pausa_inicio": 720, "pausa_fim": 780}
    = das 8h às 17h30, com pausa das 12h às 13h. MINUTOS desde a meia-noite.
    """
    model_config = ConfigDict(from_attributes=True)
    inicio: int = Field(ge=0, le=1435, validation_alias=AliasChoices("inicio", "inicio_min"))
    fim: int = Field(ge=5, le=1440, validation_alias=AliasChoices("fim", "fim_min"))
    pausa_inicio: int | None = Field(None, validation_alias=AliasChoices("pausa_inicio", "pausa_inicio_min"))
    pausa_fim: int | None = Field(None, validation_alias=AliasChoices("pausa_fim", "pausa_fim_min"))

    @model_validator(mode="after")
    def _horario_coerente(self):
        minutos = [m for m in (self.inicio, self.fim, self.pausa_inicio, self.pausa_fim) if m is not None]
        if any(m % PASSO_MINUTOS for m in minutos):
            raise ValueError(f"Use horários de {PASSO_MINUTOS} em {PASSO_MINUTOS} minutos")
        if self.fim <= self.inicio:
            raise ValueError("O horário final precisa ser depois do inicial")
        if (self.pausa_inicio is None) != (self.pausa_fim is None):
            raise ValueError("Informe o começo e o fim da pausa")
        if self.pausa_inicio is not None and not (self.inicio < self.pausa_inicio < self.pausa_fim < self.fim):
            raise ValueError("A pausa precisa ficar dentro do horário de atendimento")
        return self


class DiaDaAgenda(HorarioDoDia):
    """Um dia marcado no calendário, com o horário daquele dia."""
    data: date


class AgendaDados(BaseModel):
    """
    A agenda é um CALENDÁRIO: o profissional marca os dias em que vai atender
    e cada dia tem o seu horário. "padrao" é o horário que o app sugere ao
    marcar um dia novo. Sem "padrao" = agenda desligada (qualquer horário vale).
    """
    padrao: HorarioDoDia | None = None
    dias: list[DiaDaAgenda] = Field(default=[], max_length=200, description="Dias em que atende")

    @model_validator(mode="after")
    def _coerente(self):
        datas = [d.data for d in self.dias]
        if len(datas) != len(set(datas)):
            raise ValueError("O mesmo dia apareceu duas vezes")
        self.dias.sort(key=lambda d: d.data)
        if self.dias and self.padrao is None:
            raise ValueError("Escolha o horário de atendimento")
        return self


class DiaLivre(BaseModel):
    data: date
    horarios: list[str]  # ["08:00", "08:30", ...]: os começos livres daquele dia


class HorariosLivres(BaseModel):
    # False = o profissional não montou a agenda (e por isso não recebe pedidos)
    tem_agenda: bool
    dias: list[DiaLivre]  # vazio = nenhum horário livre: não dá para pedir


class AreaAtendimentoDados(BaseModel):
    """Onde o profissional atende: cidades extras + bairros/regiões em texto livre."""
    cidades: list[CidadeUF] = Field(default=[], max_length=MAXIMO_CIDADES_ATENDIDAS)
    bairros_atendidos: str | None = Field(None, max_length=200)

    @field_validator("bairros_atendidos")
    @classmethod
    def _bairros(cls, valor: str | None) -> str | None:
        valor = " ".join((valor or "").split())
        return valor or None


class LocalizacaoDados(BaseModel):
    """Onde a pessoa está, vindo do GPS do celular. A API arredonda para ~1 km antes de guardar."""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class LocalizacaoResposta(BaseModel):
    latitude: float | None  # None = a busca por distância está desligada para esta pessoa
    longitude: float | None
    atualizada_em: datetime | None


class PerfilPrestador(BaseModel):
    """
    TUDO o que a tela de perfil do app precisa, numa chamada só.
    No celular (ainda mais no 4G), cada ida à internet demora: uma chamada
    em vez de três deixa a tela abrindo bem mais rápido.

    LGPD (art. 6º, III - necessidade): sem e-mail e sem telefone. O contato só
    aparece para quem tem um pedido com o prestador.
    """
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    cidade: str | None
    uf: str | None
    bio: str | None
    foto_perfil: str | None
    criado_em: datetime  # o app mostra "No Home In Work desde dez/2026"
    media_avaliacoes: float | None
    total_avaliacoes: int
    servicos_concluidos: int
    # Pedidos aceitos e depois cancelados por ele, nos últimos 12 meses
    desistencias_12_meses: int = 0
    pontos_fortes: list[ContagemPontoForte]  # do mais citado ao menos citado
    atende_em: list[CidadeUF] = []  # cidades EXTRAS onde também atende
    bairros_atendidos: str | None = None
    verificado: bool = False  # selo: a equipe conferiu a identidade
    servicos: list[ServicoNoPerfil]  # só os ativos
    ultimas_avaliacoes: list[AvaliacaoResposta]  # a lista completa fica em /prestadores/{id}/avaliacoes


# ---------- Privacidade (LGPD) ----------
class ConsentimentoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    tipo: TipoConsentimento
    versao: str
    aceito_em: datetime


class PedidoIniciar(BaseModel):
    codigo: str = Field(min_length=4, max_length=4, pattern=r"^\d{4}$", description="Os 4 números do app do cliente")


class FotoContestacaoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    lado: str  # "cliente" (o problema) ou "prestador" (a resposta)
    enviada_em: datetime


class FotoPedidoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    enviada_em: datetime


# ---------- Equipe: disputas ----------
class DisputaResumo(BaseModel):
    """Uma linha da fila de disputas da equipe."""
    pedido_id: int
    servico: str
    cliente: str
    prestador: str
    valor: Decimal
    contestado_em: datetime | None
    prestador_respondeu: bool


class DisputaDetalhe(BaseModel):
    """
    TUDO o que a equipe precisa para julgar, numa tela só: o pedido (com a linha
    do tempo, o motivo e a resposta), as fotos dos dois lados e a conversa.
    As fotos aqui apontam para a rota da EQUIPE (a rota normal só aceita o
    cliente e o prestador do pedido).
    """
    pedido: PedidoResposta
    fotos: list[FotoContestacaoResposta]
    mensagens: list["MensagemResposta"]


class DecisaoDisputa(BaseModel):
    decisao: Literal["liberar", "devolver"] = Field(
        description="liberar = o pagamento vai para o prestador; devolver = volta para o cliente",
    )
    justificativa: str = Field(max_length=2000, description="Por que essa decisão (mínimo 30 caracteres)")

    @field_validator("justificativa")
    @classmethod
    def justificativa_explicada(cls, valor: str) -> str:
        # Os dois lados vão ler isto: "procede" não explica nada
        valor = " ".join(valor.split())
        if len(valor) < config.JUSTIFICATIVA_MINIMA:
            raise ValueError(
                f"Explique a decisão para os dois lados (mínimo {config.JUSTIFICATIVA_MINIMA} caracteres)",
            )
        return valor


# ---------- Denúncias e bloqueios ----------
# ---------- "Fale com a gente" ----------
class ChamadoCriar(BaseModel):
    assunto: AssuntoChamado
    mensagem: str = Field(max_length=2000, description="O que aconteceu (mínimo 10 caracteres)")
    pedido_id: int | None = Field(None, description="Opcional: o pedido de que se trata (só com login)")
    # Só para quem NÃO está logado (ex.: não consegue entrar): é por onde a equipe responde
    email_contato: EmailStr | None = None

    @field_validator("mensagem")
    @classmethod
    def mensagem_explicada(cls, valor: str) -> str:
        valor = valor.strip()
        if len(valor) < 10:
            raise ValueError("Conte um pouco mais (mínimo 10 caracteres)")
        return valor

    @field_validator("email_contato")
    @classmethod
    def email_minusculo(cls, valor: str | None) -> str | None:
        return normalizar_email(valor) if valor else None


class ChamadoResposta(BaseModel):
    """O que quem escreveu vê (e o que vai na exportação de dados)."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    assunto: AssuntoChamado
    mensagem: str
    pedido_id: int | None
    criado_em: datetime
    resposta: str | None
    respondido_em: datetime | None


class ChamadoParaEquipe(ChamadoResposta):
    usuario: "PessoaNaDenuncia | None"
    email_contato: str | None


class ChamadoResponder(BaseModel):
    resposta: str = Field(min_length=5, max_length=2000)


class DenunciaCriar(BaseModel):
    motivo: MotivoDenuncia
    descricao: str = Field(max_length=2000, description="O que aconteceu (mínimo 20 caracteres)")
    pedido_id: int | None = Field(None, description="Opcional: o pedido em que aconteceu")

    @field_validator("descricao")
    @classmethod
    def descricao_explicada(cls, valor: str) -> str:
        valor = " ".join(valor.split())
        if len(valor) < config.DENUNCIA_MINIMA:
            raise ValueError(f"Conte o que aconteceu (mínimo {config.DENUNCIA_MINIMA} caracteres)")
        return valor


class DenunciaFeita(BaseModel):
    """O que QUEM DENUNCIOU vê (inclusive na exportação de dados)."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    denunciado_id: int
    pedido_id: int | None
    motivo: MotivoDenuncia
    descricao: str
    criada_em: datetime
    analisada_em: datetime | None


class PessoaNaDenuncia(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nome: str


class DenunciaParaEquipe(DenunciaFeita):
    """A equipe vê também quem denunciou, quem foi denunciado e as anotações."""
    autor: PessoaNaDenuncia
    denunciado: PessoaNaDenuncia
    observacao_equipe: str | None
    # Quantas denúncias essa pessoa já recebeu no total: ajuda a ver um padrão
    denuncias_contra_essa_pessoa: int = 0


class Verificacao(BaseModel):
    verificado: bool = Field(description="true = dá o selo; false = tira")


class VerificacaoResposta(BaseModel):
    usuario_id: int
    nome: str
    verificado: bool
    verificado_em: datetime | None


class AnaliseDenuncia(BaseModel):
    observacao: str = Field(min_length=5, max_length=2000, description="O que a equipe fez ou concluiu")


class BloqueioResposta(BaseModel):
    usuario_id: int
    nome: str
    bloqueado_em: datetime


# ---------- Chat do pedido ----------
LIMITE_MENSAGEM = 2000


class MensagemCriar(BaseModel):
    texto: str = Field(max_length=LIMITE_MENSAGEM)

    @field_validator("texto")
    @classmethod
    def nao_pode_ser_vazia(cls, valor: str) -> str:
        valor = valor.strip()  # tira espaços e "enter" das pontas
        if not valor:
            raise ValueError("A mensagem está vazia")
        return valor


class MensagemResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    pedido_id: int
    texto: str
    autor_id: int  # o app compara com o próprio id para saber se a mensagem é "minha"
    enviada_em: datetime
    lida_em: datetime | None
    foto: str | None = Field(None, exclude=True)  # o nome do arquivo nunca sai da API
    # Rota que EXIGE login (não é um endereço público como /uploads). A equipe
    # recebe outra rota, a dela (veja app/routers/equipe.py).
    foto_url: str | None = None

    @model_validator(mode="after")
    def _url_da_foto(self):
        if self.foto and self.foto_url is None:
            self.foto_url = f"/pedidos/{self.pedido_id}/mensagens/{self.id}/foto"
        return self


class NaoLidasDoPedido(BaseModel):
    pedido_id: int
    quantidade: int


class MensagensNaoLidas(BaseModel):
    """Para as "bolinhas vermelhas" do app: total na aba e quantas em cada pedido."""
    total: int
    por_pedido: list[NaoLidasDoPedido]


class ExportacaoDados(BaseModel):
    """
    LGPD art. 18, II e V: acesso e PORTABILIDADE.
    Tudo o que o Home In Work guarda sobre a pessoa, num formato que outro
    sistema consegue ler (JSON).
    """
    gerado_em: datetime
    perfil: UsuarioResposta
    consentimentos: list[ConsentimentoResposta]
    servicos_oferecidos: list[ServicoResposta]
    pedidos: list[PedidoResposta]
    avaliacoes_feitas: list[AvaliacaoResposta]
    avaliacoes_recebidas: list[AvaliacaoResposta]
    notas_recebidas_como_cliente: list[NotaComoCliente] = []
    mensagens_enviadas: list[MensagemResposta]
    avisos_recebidos: list[NotificacaoResposta] = []
    # Quantos celulares recebem push (o endereço em si é técnico e não ajuda a pessoa)
    celulares_com_notificacao: int = 0
    # Denúncias que a PESSOA fez e quem ela bloqueou. As denúncias CONTRA ela não
    # entram: revelariam quem denunciou e o colocariam em risco (segurança de terceiros).
    denuncias_feitas: list["DenunciaFeita"] = []
    mensagens_para_a_equipe: list[ChamadoResposta] = []
    favoritos: list[PrestadorResumo] = []
    agenda: "AgendaDados | None" = None
    area_atendimento: AreaAtendimentoDados | None = None
    localizacao: LocalizacaoResposta | None = None
    bloqueios: list["BloqueioResposta"] = []
    # O que a pessoa recebeu pelos serviços prestados (e se tem conta de recebimento)
    conta_recebimento: "ContaRecebimentoResposta | None" = None
    repasses: list["RepasseResposta"] = []
    sessoes_ativas: int


class ConfirmacaoSenha(BaseModel):
    senha: str


class InformacoesPrivacidade(BaseModel):
    versao_termos: str
    contato_encarregado: str
    dados_coletados: dict[str, str]
    seus_direitos: dict[str, str]
    termos: list[str] = Field(description="As regras dos Termos de Uso, uma por item")


# Agora que AvaliacaoResposta existe, o Pydantic consegue completar o PedidoResposta
PedidoResposta.model_rebuild()
CobrancaResposta.model_rebuild()
DisputaDetalhe.model_rebuild()
ExportacaoDados.model_rebuild()
ChamadoParaEquipe.model_rebuild()


# ---------- Painel do profissional ----------
class ResumoDoMes(BaseModel):
    mes: str  # "2026-12"
    ganhos: Decimal  # o que ele recebeu (já sem a taxa) dos serviços concluídos no mês
    servicos_concluidos: int


class PainelPrestador(BaseModel):
    """Os números do negócio do profissional, numa chamada só."""
    meses: list[ResumoDoMes]  # os últimos 6 meses, do mais antigo para o atual
    a_receber: Decimal  # pago pelo cliente e guardado: vira dele quando o serviço for confirmado
    pedidos_esperando_resposta: int
    servicos_em_andamento: int
    media_avaliacoes: float | None
    total_avaliacoes: int
    avaliacoes_sem_resposta: int
    visitas_perfil_30_dias: int


class GanhosResposta(BaseModel):
    """A aba "Ganhos" do profissional: o que ele tem a receber e o que já recebeu."""
    a_receber: Decimal  # pago pelo cliente e guardado: vai para a conta quando o serviço for confirmado
    recebido_no_mes: Decimal  # o que caiu na conta de recebimento neste mês
    meses: list[ResumoDoMes]  # os últimos 6 meses, do mais antigo para o atual
    repasses: list[RepasseResposta]  # os mais recentes primeiro
    conta_recebimento: ContaRecebimentoResposta
