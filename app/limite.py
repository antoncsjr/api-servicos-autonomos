"""
Limite de tentativas (o "rate limit").

O PROBLEMA: sem limite, um robô pode testar milhares de senhas por minuto numa
conta ("força bruta"), criar centenas de contas falsas ou mandar denúncias em
massa contra alguém.

A IDEIA: cada ação tem um "balde" por chave (ex.: o e-mail do login ou o IP de
quem chama). Cada tentativa entra no balde com a hora em que aconteceu. Se o
balde já tem o máximo de tentativas dentro da janela de tempo, a API responde
429 ("muitas tentativas") e diz em quantos segundos tentar de novo.
Tentativas mais velhas que a janela "escorrem" do balde e deixam de contar.

ONDE FICAM OS BALDES (config.LIMITE_ARMAZEM):
- "banco" (o padrão): numa tabela do banco. Num servidor de verdade a API roda
  em VÁRIOS processos ao mesmo tempo (workers); se cada um contasse na própria
  memória, um robô ganharia 5 chutes POR PROCESSO. No banco, todos contam no
  mesmo lugar, e reiniciar a API não zera nada.
- "memoria": um dicionário dentro do processo. Mais rápido, usado nos testes.
O relógio (app/lembretes.py) apaga as tentativas velhas de vez em quando.
"""
import math
import threading
from collections import defaultdict, deque
from datetime import datetime, timedelta

from fastapi import HTTPException, Request, status
from sqlalchemy import delete, select

from app import models
from app.security import agora_utc

# Cada regra: (quantas tentativas, em quantos segundos)
LOGIN_POR_EMAIL = (5, 15 * 60)  # 5 senhas erradas na mesma conta: espera 15 min
LOGIN_POR_IP = (30, 15 * 60)  # um aparelho testando muitas contas diferentes
CADASTRO_POR_IP = (10, 60 * 60)  # contas novas por hora, do mesmo lugar
DENUNCIA_POR_USUARIO = (10, 24 * 60 * 60)  # denúncias por dia, da mesma pessoa
RECUPERACAO_POR_EMAIL = (3, 60 * 60)  # pedidos de "esqueci a senha" por hora
RECUPERACAO_POR_IP = (10, 60 * 60)
CODIGO_RECUPERACAO_POR_EMAIL = (5, 15 * 60)  # chutes do código de 6 dígitos
CODIGO_EMAIL_ENVIO_POR_USUARIO = (5, 60 * 60)  # códigos de e-mail pedidos por hora
CODIGO_EMAIL_POR_USUARIO = (5, 15 * 60)  # chutes do código de confirmação de e-mail
TROCA_EMAIL_SENHA_POR_USUARIO = (5, 15 * 60)  # senhas erradas ao pedir troca de e-mail
CHAMADO_POR_USUARIO = (5, 24 * 60 * 60)  # mensagens à equipe por dia ("Fale com a gente")
CHAMADO_POR_IP = (5, 60 * 60)  # sem login: por hora, do mesmo lugar (evita spam)
# Página "excluir conta" (sem login): cada pedido manda um e-mail, então tem limite
# por lugar (contra robôs) e por e-mail (para ninguém encher a caixa de outra pessoa)
EXCLUSAO_WEB_POR_IP = (5, 60 * 60)
EXCLUSAO_WEB_POR_EMAIL = (3, 24 * 60 * 60)

# A janela mais longa de todas as regras: tentativa mais velha que isto não serve para nada
JANELA_MAIS_LONGA = timedelta(days=1)


class ArmazemMemoria:
    """Baldes num dicionário: cada chave guarda as horas das tentativas."""

    def __init__(self):
        self._baldes: dict[str, deque[datetime]] = defaultdict(deque)
        # Duas requisições ao mesmo tempo não podem bagunçar o mesmo balde
        self._trava = threading.Lock()

    def tentativas_desde(self, chave: str, desde: datetime) -> list[datetime]:
        with self._trava:
            balde = self._baldes[chave]
            while balde and balde[0] <= desde:  # as velhas "escorrem" do balde
                balde.popleft()
            return list(balde)

    def anotar(self, chave: str, quando: datetime) -> None:
        with self._trava:
            self._baldes[chave].append(quando)

    def esvaziar(self, chave: str) -> None:
        with self._trava:
            self._baldes.pop(chave, None)

    def esvaziar_tudo(self) -> None:
        with self._trava:
            self._baldes.clear()


class ArmazemBanco:
    """Baldes na tabela tentativas_limite: valem para todos os processos da API."""

    def __init__(self, fabrica_de_sessoes):
        self._sessao = fabrica_de_sessoes  # uma sessão curta por operação

    def tentativas_desde(self, chave: str, desde: datetime) -> list[datetime]:
        with self._sessao() as db:
            return list(db.scalars(
                select(models.TentativaLimite.momento)
                .where(models.TentativaLimite.chave == chave, models.TentativaLimite.momento > desde)
                .order_by(models.TentativaLimite.momento)
            ))

    def anotar(self, chave: str, quando: datetime) -> None:
        with self._sessao() as db:
            db.add(models.TentativaLimite(chave=chave[:200], momento=quando))
            db.commit()

    def esvaziar(self, chave: str) -> None:
        with self._sessao() as db:
            db.execute(delete(models.TentativaLimite).where(models.TentativaLimite.chave == chave))
            db.commit()

    def esvaziar_tudo(self) -> None:
        with self._sessao() as db:
            db.execute(delete(models.TentativaLimite))
            db.commit()


_armazem: ArmazemMemoria | ArmazemBanco = ArmazemMemoria()


def configurar(tipo: str, fabrica_de_sessoes=None) -> None:
    """Chamado quando a API liga (app/main.py): escolhe onde ficam os baldes."""
    global _armazem
    _armazem = ArmazemBanco(fabrica_de_sessoes) if tipo == "banco" else ArmazemMemoria()


def apagar_antigas(db) -> int:
    """Relógio: tira do banco as tentativas que já não contam para nenhuma regra."""
    resultado = db.execute(
        delete(models.TentativaLimite).where(models.TentativaLimite.momento < agora_utc() - JANELA_MAIS_LONGA)
    )
    db.commit()
    return resultado.rowcount or 0


def ip_de(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


def _erro_429(segundos: float) -> HTTPException:
    minutos = max(1, math.ceil(segundos / 60))
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"Muitas tentativas. Tente de novo em {minutos} minuto{'s' if minutos > 1 else ''}.",
        # Retry-After: cabeçalho padrão que diz "volte daqui a X segundos"
        headers={"Retry-After": str(math.ceil(segundos))},
    )


def verificar(acao: str, chave: str, regra: tuple[int, int]) -> None:
    """Só CONFERE se ainda pode (não conta). Use antes de uma ação que só conta se falhar."""
    maximo, janela = regra
    agora = agora_utc()
    tentativas = _armazem.tentativas_desde(f"{acao}:{chave}", agora - timedelta(seconds=janela))
    if len(tentativas) >= maximo:
        # Libera quando a tentativa mais velha da janela "escorrer" do balde
        raise _erro_429((tentativas[0] + timedelta(seconds=janela) - agora).total_seconds())


def registrar(acao: str, chave: str, regra: tuple[int, int]) -> None:
    """Conta uma tentativa no balde."""
    _armazem.anotar(f"{acao}:{chave}", agora_utc())


def consumir(acao: str, chave: str, regra: tuple[int, int]) -> None:
    """Confere E conta: para ações em que toda tentativa conta (cadastro, denúncia...)."""
    verificar(acao, chave, regra)
    registrar(acao, chave, regra)


def zerar(acao: str, chave: str) -> None:
    """Esvazia um balde. Ex.: acertou a senha, os erros anteriores deixam de contar."""
    _armazem.esvaziar(f"{acao}:{chave}")


def zerar_tudo() -> None:
    """Usado pelos testes: cada teste começa com todos os baldes vazios."""
    _armazem.esvaziar_tudo()
