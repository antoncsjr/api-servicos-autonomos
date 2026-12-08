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

POR QUE NA MEMÓRIA (e não no banco)?
É rápido e simples, e serve enquanto a API roda num servidor só. Se um dia
houver vários servidores, cada um teria o seu balde: aí o certo é trocar este
dicionário por um Redis, mantendo as mesmas funções. Reiniciar a API zera os
baldes, o que não é um problema (o pior caso é um invasor ganhar mais 5 chutes).
"""
import math
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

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

_baldes: dict[str, deque[float]] = defaultdict(deque)
# Duas requisições ao mesmo tempo não podem bagunçar o mesmo balde
_trava = threading.Lock()


def ip_de(request: Request) -> str:
    return request.client.host if request.client else "desconhecido"


def _limpar_velhas(balde: deque[float], agora: float, janela: int) -> None:
    while balde and balde[0] <= agora - janela:
        balde.popleft()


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
    agora = time.monotonic()
    with _trava:
        balde = _baldes[f"{acao}:{chave}"]
        _limpar_velhas(balde, agora, janela)
        if len(balde) >= maximo:
            raise _erro_429(balde[0] + janela - agora)


def registrar(acao: str, chave: str, regra: tuple[int, int]) -> None:
    """Conta uma tentativa no balde."""
    _, janela = regra
    agora = time.monotonic()
    with _trava:
        balde = _baldes[f"{acao}:{chave}"]
        _limpar_velhas(balde, agora, janela)
        balde.append(agora)


def consumir(acao: str, chave: str, regra: tuple[int, int]) -> None:
    """Confere E conta: para ações em que toda tentativa conta (cadastro, denúncia...)."""
    verificar(acao, chave, regra)
    registrar(acao, chave, regra)


def zerar(acao: str, chave: str) -> None:
    """Esvazia um balde. Ex.: acertou a senha, os erros anteriores deixam de contar."""
    with _trava:
        _baldes.pop(f"{acao}:{chave}", None)


def zerar_tudo() -> None:
    """Usado pelos testes: cada teste começa com todos os baldes vazios."""
    with _trava:
        _baldes.clear()
