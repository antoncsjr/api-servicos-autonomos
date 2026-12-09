"""
Registro de acessos (Marco Civil da Internet, art. 15) e limpeza automática.

COMO FUNCIONA
registrar_acesso é uma DEPENDÊNCIA GLOBAL: está ligada no FastAPI(dependencies=[...])
em main.py, então roda em TODAS as rotas, sem precisar escrever nada em cada uma.

Ela usa "yield": o código ANTES do yield roda antes da rota; o código DEPOIS
roda quando a rota termina (mesmo se der erro). Usamos o "depois" porque só
então sabemos QUEM fez a requisição (a rota de login, ou o get_usuario_atual,
anota o id do usuário em request.state).

Por que não um "middleware"? Middleware também roda em toda requisição, mas
fica fora do sistema de dependências do FastAPI, e aí os testes não conseguiriam
trocar o banco verdadeiro pelo banco de teste.

LIMPEZA
Roda sozinha no relógio da API (lembretes.rodar_uma_vez), sem agendador no servidor.
Para rodar na mão:
    python -m app.registro_acesso
"""
import logging
from datetime import timedelta

from fastapi import Depends, Request
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import config, models
from app.database import SessionLocal, get_db
from app.security import agora_utc

logger = logging.getLogger(__name__)


def registrar_acesso(
    request: Request,
    # use_cache=False: uma sessão SÓ para o registro, separada da sessão da rota.
    # Assim, se a rota der erro no meio do caminho, não gravamos nada dela por engano.
    db: Session = Depends(get_db, use_cache=False),
):
    try:
        yield  # aqui a rota roda
    finally:
        try:
            cliente = request.client
            db.add(models.RegistroAcesso(
                data_hora=agora_utc(),
                ip=cliente.host if cliente else "desconhecido",
                porta=cliente.port if cliente else None,
                usuario_id=getattr(request.state, "usuario_id", None),
            ))
            db.commit()
        except Exception:
            # Falhar ao registrar não pode derrubar a resposta para o usuário
            db.rollback()
            logger.exception("Não foi possível gravar o registro de acesso")


def apagar_registros_antigos(db: Session) -> int:
    """Apaga registros mais velhos que o prazo. Devolve quantos foram apagados."""
    limite = agora_utc() - timedelta(days=config.DIAS_GUARDA_REGISTROS_ACESSO)
    resultado = db.execute(delete(models.RegistroAcesso).where(models.RegistroAcesso.data_hora < limite))
    db.commit()
    return resultado.rowcount


if __name__ == "__main__":
    with SessionLocal() as sessao:
        apagados = apagar_registros_antigos(sessao)
    print(f"Registros de acesso apagados (mais de {config.DIAS_GUARDA_REGISTROS_ACESSO} dias): {apagados}")
