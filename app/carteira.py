"""
Carteira do prestador: quanto ele tem para sacar e as regras da chave Pix.

DE ONDE VEM O SALDO (sempre calculado, nunca guardado)
  saldo = (o que foi LIBERADO dos pedidos concluídos, já sem a taxa)
        - (saques pedidos ou pagos)
Saque que FALHOU não conta: o dinheiro volta para a carteira sozinho.
Como ninguém "guarda" o saldo numa coluna, não existe um número que alguém
possa mudar para inventar dinheiro: ele sai sempre dos pagamentos reais.

A CHAVE PIX
Conferimos o formato (e os dígitos do CPF/CNPJ) antes de salvar: um número
trocado mandaria o dinheiro para outra pessoa. Fora da própria pessoa, a chave
só aparece mascarada (ex.: ***.456.789-**).
"""
import re
import threading
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models

TIPOS_PIX = ("cpf", "cnpj", "email", "telefone", "aleatoria")
STATUS_QUE_DESCONTAM = (models.StatusSaque.SOLICITADO, models.StatusSaque.PAGO)

# Um saque por vez para cada pessoa: dois toques rápidos em "Sacar" não podem
# ler o mesmo saldo e sacar duas vezes. (Com vários servidores, o banco precisa
# travar a linha: o with_for_update() em app/routers/carteira.py faz isso no PostgreSQL.)
_travas: dict[int, threading.Lock] = defaultdict(threading.Lock)


def trava_do_usuario(usuario_id: int) -> threading.Lock:
    return _travas[usuario_id]


# ---------- Valores ----------
def _somar(db: Session, consulta) -> Decimal:
    return Decimal(db.scalar(consulta) or 0)


def total_liberado(db: Session, usuario_id: int) -> Decimal:
    return _somar(db, select(func.coalesce(func.sum(models.Pagamento.valor_prestador), 0))
                  .join(models.Pagamento.pedido)
                  .where(models.Pedido.prestador_id == usuario_id,
                         models.Pagamento.status == models.StatusPagamento.LIBERADO))


def a_receber(db: Session, usuario_id: int) -> Decimal:
    """Pago pelo cliente e guardado: entra na carteira quando o serviço for confirmado."""
    return _somar(db, select(func.coalesce(func.sum(models.Pagamento.valor_prestador), 0))
                  .join(models.Pagamento.pedido)
                  .where(models.Pedido.prestador_id == usuario_id,
                         models.Pagamento.status == models.StatusPagamento.RETIDO))


def total_sacado(db: Session, usuario_id: int) -> Decimal:
    return _somar(db, select(func.coalesce(func.sum(models.Saque.valor), 0))
                  .where(models.Saque.usuario_id == usuario_id, models.Saque.status.in_(STATUS_QUE_DESCONTAM)))


def saldo_disponivel(db: Session, usuario_id: int) -> Decimal:
    return total_liberado(db, usuario_id) - total_sacado(db, usuario_id)


def tem_saque_em_andamento(db: Session, usuario_id: int) -> bool:
    return db.scalar(select(models.Saque.id).where(
        models.Saque.usuario_id == usuario_id, models.Saque.status == models.StatusSaque.SOLICITADO,
    ).limit(1)) is not None


# ---------- Chave Pix ----------
def _so_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto)


def _cpf_valido(cpf: str) -> bool:
    if len(cpf) != 11 or cpf == cpf[0] * 11:  # 111.111.111-11 passa na conta, mas não existe
        return False
    for tamanho in (9, 10):
        soma = sum(int(cpf[i]) * (tamanho + 1 - i) for i in range(tamanho))
        digito = (soma * 10) % 11 % 10
        if digito != int(cpf[tamanho]):
            return False
    return True


def _cnpj_valido(cnpj: str) -> bool:
    if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
        return False
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        soma = sum(int(cnpj[i]) * pesos[i] for i in range(tamanho))
        digito = 0 if soma % 11 < 2 else 11 - soma % 11
        if digito != int(cnpj[tamanho]):
            return False
    return True


def normalizar_chave(tipo: str, chave: str) -> str:
    """Deixa a chave no formato que o Pix usa. ValueError se ela não for válida."""
    chave = chave.strip()
    if tipo == "cpf":
        numeros = _so_digitos(chave)
        if not _cpf_valido(numeros):
            raise ValueError("CPF inválido. Confira os números.")
        return numeros
    if tipo == "cnpj":
        numeros = _so_digitos(chave)
        if not _cnpj_valido(numeros):
            raise ValueError("CNPJ inválido. Confira os números.")
        return numeros
    if tipo == "email":
        chave = chave.lower()
        if len(chave) > 77 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", chave):
            raise ValueError("E-mail inválido.")
        return chave
    if tipo == "telefone":
        numeros = _so_digitos(chave)
        if numeros.startswith("55") and len(numeros) in (12, 13):
            numeros = numeros[2:]
        if len(numeros) not in (10, 11):
            raise ValueError("Telefone inválido. Use DDD + número, ex.: (81) 99999-0000.")
        return f"+55{numeros}"
    if tipo == "aleatoria":
        chave = chave.lower()
        if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", chave):
            raise ValueError("Chave aleatória inválida. Copie e cole do app do seu banco.")
        return chave
    raise ValueError("Tipo de chave inválido")


def mascarar(tipo: str | None, chave: str | None) -> str | None:
    """Para mostrar sem expor a chave inteira. Ex.: CPF -> ***.456.789-**"""
    if not tipo or not chave:
        return None
    if tipo == "cpf" and len(chave) == 11:
        return f"***.{chave[3:6]}.{chave[6:9]}-**"
    if tipo == "cnpj" and len(chave) == 14:
        return f"**.{chave[2:5]}.{chave[5:8]}/{chave[8:12]}-**"
    if tipo == "email" and "@" in chave:
        nome, dominio = chave.split("@", 1)
        return f"{nome[0]}***@{dominio}"
    if tipo == "telefone":
        return f"(**) *****-{chave[-4:]}"
    return f"{chave[:4]}…{chave[-4:]}"
