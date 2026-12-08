"""
Proteções que valem para TODAS as requisições (middlewares "puros" do ASGI).

Por que middleware aqui (e não dependência, como o registro de acesso)? Estas
regras precisam agir ANTES de o FastAPI ler o corpo da requisição ou DEPOIS de
montar a resposta, coisas que uma dependência não alcança.

1. IpRealAtrasDoProxy: em produção, a API fica atrás de um "proxy" (nginx,
   Cloudflare...). Sem isto, a API veria o IP do PROXY em toda requisição: o
   limite de tentativas trataria o Brasil inteiro como uma pessoa só, e o
   registro do Marco Civil (art. 15: IP E PORTA) guardaria o dado errado.
   Só confiamos nos cabeçalhos se a conexão vier de um proxy NOSSO: senão,
   qualquer um mandaria "X-Forwarded-For: 1.2.3.4" e se passaria por outro IP.
2. LimiteDeCorpo: recusa requisições gigantes ANTES de lê-las (senão alguém
   mandaria um "arquivo" de 10 GB e lotaria a memória/disco do servidor).
3. CabecalhosDeSeguranca: instruções para o navegador (contra clickjacking,
   troca de tipo de arquivo etc.).
"""
import ipaddress
import json

from starlette.exceptions import HTTPException

from app import config

_LIMITE_CORPO_PADRAO = 30 * 1024 * 1024  # 30 MB: cabe a contestação com 5 fotos de 5 MB


def _ip_valido(texto: str) -> str | None:
    try:
        return str(ipaddress.ip_address(texto.strip()))
    except ValueError:
        return None


def _cabecalho(scope, nome: bytes) -> str | None:
    for chave, valor in scope.get("headers", []):
        if chave == nome:
            return valor.decode("latin-1")
    return None


class IpRealAtrasDoProxy:
    """
    Troca o "client" da requisição pelo IP/porta reais de quem chamou.
    Configuração: PROXIES_CONFIAVEIS="127.0.0.1,10.0.0.0/8" (IPs ou redes dos SEUS proxies).
    O proxy deve mandar X-Forwarded-For (IP) e X-Client-Port (porta), ex. no nginx:
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Client-Port   $remote_port;
    """

    def __init__(self, app, proxies: list[str] | None = None):
        self.app = app
        lista = config.PROXIES_CONFIAVEIS if proxies is None else proxies
        self.redes = [ipaddress.ip_network(p.strip(), strict=False) for p in lista if p.strip()]

    def _confiavel(self, ip: str | None) -> bool:
        if not ip or not _ip_valido(ip):
            return False
        endereco = ipaddress.ip_address(ip)
        return any(endereco in rede for rede in self.redes)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and self.redes and scope.get("client"):
            ip_conexao, porta_conexao = scope["client"]
            if self._confiavel(ip_conexao):
                encaminhado = _cabecalho(scope, b"x-forwarded-for")
                if encaminhado:
                    # Lê da DIREITA para a esquerda: os da direita foram escritos
                    # pelos nossos proxies; o primeiro que não é nosso é o cliente.
                    # (o da esquerda pode ter sido inventado por quem chamou)
                    candidatos = [p.strip() for p in encaminhado.split(",")]
                    real = None
                    for ip in reversed(candidatos):
                        if not self._confiavel(ip):
                            real = _ip_valido(ip)
                            break
                    if real:
                        porta = _cabecalho(scope, b"x-client-port")
                        porta = int(porta) if porta and porta.isdigit() and int(porta) < 65536 else None
                        scope = dict(scope, client=(real, porta))
        await self.app(scope, receive, send)


class LimiteDeCorpo:
    """Recusa (413) corpos maiores que o limite, pelo Content-Length E contando o que chega."""

    def __init__(self, app, limite: int = _LIMITE_CORPO_PADRAO):
        self.app = app
        self.limite = limite

    async def _recusar(self, send):
        corpo = json.dumps({"detail": "Requisição grande demais"}).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(corpo)).encode())]})
        await send({"type": "http.response.body", "body": corpo})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        tamanho = _cabecalho(scope, b"content-length")
        if tamanho and tamanho.isdigit() and int(tamanho) > self.limite:
            return await self._recusar(send)

        # Sem Content-Length (envio "em pedaços"): conta enquanto chega
        recebido = 0
        limite = self.limite

        async def receive_contando():
            nonlocal recebido
            mensagem = await receive()
            if mensagem["type"] == "http.request":
                recebido += len(mensagem.get("body", b""))
                if recebido > limite:
                    raise _CorpoGrandeDemais()
            return mensagem

        resposta_comecou = False

        async def send_anotando(mensagem):
            nonlocal resposta_comecou
            if mensagem["type"] == "http.response.start":
                resposta_comecou = True
            await send(mensagem)

        try:
            await self.app(scope, receive_contando, send_anotando)
        except _CorpoGrandeDemais:
            if not resposta_comecou:
                await self._recusar(send)


class _CorpoGrandeDemais(HTTPException):
    """
    É um HTTPException de propósito: o erro nasce DENTRO da rota (quando ela lê o
    corpo), e o próprio FastAPI já o transforma numa resposta 413 bonitinha.
    """

    def __init__(self):
        super().__init__(413, "Requisição grande demais")


# Cabeçalhos de segurança. A API só devolve JSON e fotos: nada aqui atrapalha o app.
_CABECALHOS = [
    (b"x-content-type-options", b"nosniff"),  # o navegador não "adivinha" o tipo do arquivo
    (b"x-frame-options", b"DENY"),  # ninguém coloca a API dentro de um iframe (clickjacking)
    (b"referrer-policy", b"no-referrer"),  # links não vazam o endereço de onde vieram
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"permissions-policy", b"geolocation=(), camera=(), microphone=()"),
]
# HSTS: "só fale comigo por HTTPS" (só faz sentido em produção, que tem HTTPS)
_HSTS = (b"strict-transport-security", b"max-age=31536000; includeSubDomains")


class CabecalhosDeSeguranca:
    def __init__(self, app, hsts: bool | None = None):
        self.app = app
        self.extras = _CABECALHOS + ([_HSTS] if (config.AMBIENTE == "producao" if hsts is None else hsts) else [])

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_com_cabecalhos(mensagem):
            if mensagem["type"] == "http.response.start":
                existentes = {chave.lower() for chave, _ in mensagem.get("headers", [])}
                mensagem = dict(mensagem, headers=list(mensagem.get("headers", [])) + [
                    (k, v) for k, v in self.extras if k not in existentes
                ])
            await send(mensagem)

        await self.app(scope, receive, send_com_cabecalhos)
