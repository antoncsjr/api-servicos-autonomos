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

from app.models import StatusPedido, TipoUsuario, UnidadePreco


# ---------- Login ----------
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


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
