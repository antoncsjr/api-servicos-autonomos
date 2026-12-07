"""
Models = as TABELAS do banco, escritas como classes Python.

Relacionamentos:
    Usuario (prestador) 1 ── N Servico     (um prestador oferece vários serviços)
    Categoria           1 ── N Servico     (uma categoria agrupa vários serviços)
    Servico             1 ── N FotoTrabalho (um serviço tem várias fotos de trabalhos feitos)
    Usuario (cliente)   1 ── N Pedido      (um cliente faz vários pedidos)
    Servico             1 ── N Pedido      (um serviço recebe vários pedidos)
"""
import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class TipoUsuario(str, enum.Enum):
    CLIENTE = "cliente"
    PRESTADOR = "prestador"


class UnidadePreco(str, enum.Enum):
    """Como o prestador cobra. Ex.: R$ 50 'por_hora' ou R$ 200 'por_servico'."""
    POR_HORA = "por_hora"
    POR_DIA = "por_dia"
    POR_SERVICO = "por_servico"
    POR_M2 = "por_m2"


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    # NUNCA guardamos a senha em texto puro, só o "hash" dela (veja security.py)
    senha_hash: Mapped[str] = mapped_column(String(255))
    telefone: Mapped[str | None] = mapped_column(String(20))
    cidade: Mapped[str | None] = mapped_column(String(100))
    tipo: Mapped[TipoUsuario] = mapped_column(Enum(TipoUsuario))
    bio: Mapped[str | None] = mapped_column(Text)  # "sobre mim" do prestador
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # Lista de serviços desse usuário (só faz sentido para prestadores)
    servicos: Mapped[list["Servico"]] = relationship(
        back_populates="prestador", cascade="all, delete-orphan"
    )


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
    criado_em: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # Chaves estrangeiras: ligam o serviço a um prestador e a uma categoria
    prestador_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    categoria_id: Mapped[int] = mapped_column(ForeignKey("categorias.id"))

    prestador: Mapped[Usuario] = relationship(back_populates="servicos")
    categoria: Mapped[Categoria] = relationship(back_populates="servicos")
    fotos: Mapped[list["FotoTrabalho"]] = relationship(
        back_populates="servico", cascade="all, delete-orphan"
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
    EM_ANDAMENTO = "em_andamento"  # o serviço está sendo feito
    CONCLUIDO = "concluido"        # terminou
    CANCELADO = "cancelado"        # cliente desistiu


class Pedido(Base):
    __tablename__ = "pedidos"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[StatusPedido] = mapped_column(Enum(StatusPedido), default=StatusPedido.PENDENTE)
    data_desejada: Mapped[datetime] = mapped_column(DateTime)  # quando o cliente quer o serviço
    endereco: Mapped[str] = mapped_column(String(255))
    observacoes: Mapped[str | None] = mapped_column(Text)
    # "Foto" do preço no momento do pedido. Se o prestador mudar o preço do serviço
    # amanhã, os pedidos antigos continuam com o valor que foi combinado.
    preco_no_pedido: Mapped[Decimal] = mapped_column(Numeric(10, 2))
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
