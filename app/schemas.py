"""
Schemas = o FORMATO dos dados que entram e saem da API (JSON).

Por que separar dos models?
- O model é como o dado fica no BANCO (tem senha_hash, por exemplo).
- O schema é o que o CLIENTE da API vê/envia (recebe "senha", mas nunca devolve).
O Pydantic também valida tudo sozinho: e-mail inválido, preço negativo etc.
"""
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models import PontoForte, StatusPedido, TipoUsuario, UnidadePreco


# ---------- Login ----------
class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    # Em quantos SEGUNDOS o access token expira. O app usa isso para renovar
    # um pouco antes de vencer, sem o usuário perceber.
    expires_in: int


class RefreshTokenEntrada(BaseModel):
    refresh_token: str


# ---------- Usuário ----------
class UsuarioCriar(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    email: EmailStr
    senha: str = Field(min_length=8, description="Mínimo de 8 caracteres")
    telefone: str | None = None
    cidade: str | None = None
    tipo: TipoUsuario
    bio: str | None = None


class UsuarioResposta(BaseModel):
    # from_attributes: permite converter um model do SQLAlchemy direto neste schema
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    email: EmailStr
    telefone: str | None
    cidade: str | None
    tipo: TipoUsuario
    bio: str | None
    criado_em: datetime
    # Calculados pelo banco (veja column_property em models.py). Para clientes, ficam vazios.
    media_avaliacoes: float | None
    total_avaliacoes: int
    # Repare: NÃO existe campo de senha aqui. Ela nunca sai da API.


# ---------- Categoria ----------
class CategoriaCriar(BaseModel):
    nome: str = Field(min_length=2, max_length=80)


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
class ServicoCriar(BaseModel):
    titulo: str = Field(min_length=3, max_length=120)
    descricao: str | None = None
    preco: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    unidade_preco: UnidadePreco
    categoria_id: int


class PrestadorResumo(BaseModel):
    """Versão curta do prestador, para aparecer dentro do serviço."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    nome: str
    cidade: str | None
    media_avaliacoes: float | None
    total_avaliacoes: int


class ServicoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    titulo: str
    descricao: str | None
    preco: Decimal
    unidade_preco: UnidadePreco
    categoria: CategoriaResposta
    prestador: PrestadorResumo
    fotos: list[FotoResposta]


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
        # Se vier com fuso horário (ex.: -03:00), convertemos para o horário local sem fuso,
        # que é como guardamos no banco
        if valor.tzinfo is not None:
            valor = valor.astimezone().replace(tzinfo=None)
        if valor <= datetime.now():
            raise ValueError("A data desejada precisa ser no futuro")
        return valor


class PedidoMudarStatus(BaseModel):
    status: StatusPedido


class UsuarioResumo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    nome: str
    telefone: str | None


class ServicoResumo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    titulo: str


class PedidoResposta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: StatusPedido
    data_desejada: datetime
    endereco: str
    observacoes: str | None
    preco_no_pedido: Decimal
    servico: ServicoResumo
    cliente: UsuarioResumo
    prestador: UsuarioResumo
    criado_em: datetime
    atualizado_em: datetime


# ---------- Avaliação ----------
class AvaliacaoCriar(BaseModel):
    nota: int = Field(ge=1, le=5, description="De 1 a 5 estrelas")
    comentario: str | None = Field(None, max_length=1000)
    pontos_fortes: list[PontoForte] = Field(
        default_factory=list,
        max_length=3,
        description="Opcional. Até 3 pontos fortes do prestador.",
    )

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
