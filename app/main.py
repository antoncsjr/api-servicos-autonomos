"""
Ponto de entrada da API. Antes da primeira vez (e sempre que houver migration nova):
    alembic upgrade head
Depois rode:
    uvicorn app.main:app --reload --reload-dir app
e abra http://127.0.0.1:8000/docs para testar tudo pelo navegador.
No servidor, use python -m app.servidor (veja app/servidor.py).

As tabelas NÃO são mais criadas aqui: quem cuida da estrutura do banco
agora são as migrations do Alembic (pasta migrations/).
"""
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import arquivos, config, lembretes, limite
from app.database import SessionLocal, get_db
from app.protecao import CabecalhosDeSeguranca, IpRealAtrasDoProxy, LimiteDeCorpo
from app.registro_acesso import registrar_acesso
from app.routers import (
    agenda, auth, avaliacoes, categorias, cidades, email_conta, equipe, favoritos, ganhos, mensagens, notificacoes,
    pagamentos, pagina_publica, paginas_legais, painel,
    pedidos, prestadores, privacidade, seguranca, servicos, suporte, timeline, usuarios,
)

# Em produção, chaves de exemplo = a API nem liga (melhor parar aqui do que
# ficar no ar aberta). Mensagem clara dizendo o que falta configurar.
log = logging.getLogger(__name__)

_problemas = config.problemas_de_producao()
if _problemas:
    raise RuntimeError("A API não pode ligar em produção:\n- " + "\n- ".join(_problemas))

@asynccontextmanager
async def ciclo_de_vida(_app):
    """O que roda quando a API liga e desliga: limites contra abuso e o relógio."""
    limite.configurar(config.LIMITE_ARMAZEM, SessionLocal)
    lembretes.iniciar_relogio()
    yield
    lembretes.parar_relogio()


app = FastAPI(
    lifespan=ciclo_de_vida,
    # Dependência GLOBAL: roda em todas as rotas (Marco Civil, art. 15)
    dependencies=[Depends(registrar_acesso)],
    title="Home In Work",
    description=(
        "API do app **Home In Work**: conecta clientes a prestadores de serviço autônomos.\n\n"
        "Construída seguindo a LGPD (Lei nº 13.709/2018). Veja `GET /privacidade`."
    ),
    version="0.30.0",
    # Em produção, a documentação interativa fica DESLIGADA: ela é um mapa de
    # todas as rotas, ótimo para estudar e ótimo para quem quer atacar
    docs_url=None if config.AMBIENTE == "producao" else "/docs",
    redoc_url=None if config.AMBIENTE == "producao" else "/redoc",
    openapi_url=None if config.AMBIENTE == "producao" else "/openapi.json",
)

# Middlewares: o ÚLTIMO adicionado é o primeiro a rodar. Ordem de execução:
# descobre o IP real -> recusa corpo gigante -> põe os cabeçalhos de segurança
app.add_middleware(CabecalhosDeSeguranca)
app.add_middleware(LimiteDeCorpo)
app.add_middleware(IpRealAtrasDoProxy)

app.include_router(auth.router)
app.include_router(usuarios.router)
app.include_router(prestadores.router)
app.include_router(privacidade.router)
app.include_router(email_conta.router)
app.include_router(categorias.router)
app.include_router(cidades.router)
app.include_router(servicos.router)
app.include_router(pedidos.router)
app.include_router(avaliacoes.router)
app.include_router(timeline.router)
app.include_router(mensagens.router)
app.include_router(notificacoes.router)
app.include_router(pagamentos.router)
app.include_router(seguranca.router)
app.include_router(favoritos.router)
app.include_router(agenda.router)
app.include_router(painel.router)
app.include_router(ganhos.router)
app.include_router(equipe.router)
app.include_router(suporte.router)
app.include_router(pagina_publica.router)
app.include_router(paginas_legais.router)

# As fotos PÚBLICAS (perfil e trabalhos), em http://127.0.0.1:8000/uploads/<arquivo>.
# Quem busca a foto é a API, na pasta ou na nuvem (app/armazem.py): o app não
# precisa saber onde ela mora. "immutable": o nome é aleatório e uma foto nunca
# muda (trocar a foto gera outro nome), então o celular pode guardar por 1 ano.
@app.get("/uploads/{nome}", include_in_schema=False)
def foto_publica(nome: str):
    return arquivos.entregar_foto("publico", nome, cache="public, max-age=31536000, immutable")


def saude(request):
    """
    GET /saude: "a API está no ar e enxerga o banco?" Quem pergunta é a hospedagem
    (para saber se a versão nova ligou bem antes de tirar a velha do ar) e o
    monitor de "fora do ar". Responde 200 ou 503, sem nenhum dado.

    Fica FORA do FastAPI (é uma rota simples do Starlette, que não roda as
    dependências globais): um monitor batendo a cada minuto não é uma pessoa
    acessando, e encheria o registro de acessos do Marco Civil com 1.440
    linhas por dia.
    """
    # request.app (e não a variável app): é o app que está atendendo esta requisição.
    # Nos testes, ele traz a troca do banco verdadeiro pelo banco de teste.
    fabrica = request.app.dependency_overrides.get(get_db, get_db)
    sessoes = fabrica()
    try:
        next(sessoes).execute(text("SELECT 1"))
        corpo, codigo = {"status": "ok"}, 200
    except Exception:
        log.exception("Saúde: o banco não respondeu")
        corpo, codigo = {"status": "banco fora do ar"}, 503
    finally:
        sessoes.close()
    return JSONResponse(corpo, status_code=codigo, headers={"Cache-Control": "no-store"})


app.add_route("/saude", saude, methods=["GET"])


@app.get("/", tags=["Status"])
def raiz():
    return {"mensagem": "Home In Work no ar! Acesse /docs para ver a documentação."}
