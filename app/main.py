"""
Ponto de entrada da API. Rode com:
    uvicorn app.main:app --reload --reload-dir app
e abra http://127.0.0.1:8000/docs para testar tudo pelo navegador.
"""
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.database import Base, engine
from app.routers import auth, avaliacoes, categorias, pedidos, servicos, usuarios

# Cria as tabelas no banco se ainda não existirem.
# (Mais pra frente vamos trocar isso por "migrations" com o Alembic.)
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="API de Serviços Autônomos",
    description="Conecta clientes a prestadores de serviço autônomos.",
    version="0.4.0",
)

app.include_router(auth.router)
app.include_router(usuarios.router)
app.include_router(categorias.router)
app.include_router(servicos.router)
app.include_router(pedidos.router)
app.include_router(avaliacoes.router)

# Deixa as fotos enviadas acessíveis em http://127.0.0.1:8000/uploads/<arquivo>
Path("uploads").mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")


@app.get("/", tags=["Status"])
def raiz():
    return {"mensagem": "API no ar! Acesse /docs para ver a documentação."}
