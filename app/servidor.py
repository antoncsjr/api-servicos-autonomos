"""
Liga a API NO SERVIDOR (no seu computador, continue com o uvicorn --reload).

    python -m app.servidor               -> confere, atualiza o banco e liga a API
    python -m app.servidor --sem-migrar  -> liga sem rodar as migrations

É o comando que a hospedagem roda (veja o Dockerfile e o Procfile). Em ordem:

1. CONFERE a configuração: com AMBIENTE=producao e alguma variável faltando, para
   AQUI, com a lista do que falta, antes de mexer no banco.
2. ATUALIZA o banco (alembic upgrade head), UMA vez, antes de ligar os processos.
   Se cada processo da API tentasse migrar ao mesmo tempo, um atrapalharia o outro.
   Se a migration falhar, a API não liga: melhor do que ligar com o banco pela metade.
3. LIGA a API com o uvicorn, em vários processos (um processo trava enquanto
   espera o banco ou a nuvem; com vários, os outros continuam atendendo).

Variáveis que as hospedagens costumam definir sozinhas:
    PORT             porta onde a API escuta (padrão 8000)
    WEB_CONCURRENCY  quantos processos (padrão 2: bom para um servidor pequeno)
"""
import argparse
import os
import sys
from pathlib import Path

PASTA_DA_API = Path(__file__).resolve().parent.parent  # onde está o alembic.ini


def opcoes_do_uvicorn() -> dict:
    return {
        "host": "0.0.0.0",  # aceita conexões de fora do servidor (o proxy da hospedagem)
        "port": int(os.getenv("PORT", "8000")),
        "workers": max(1, int(os.getenv("WEB_CONCURRENCY", "2"))),
        # O IP real de quem chamou é descoberto pela própria API (IpRealAtrasDoProxy,
        # com a lista PROXIES_CONFIAVEIS). Se o uvicorn também mexesse nisso, os dois
        # poderiam discordar, e o registro do Marco Civil guardaria o IP errado.
        "proxy_headers": False,
        "server_header": False,  # não conta para quem chama qual servidor roda aqui
        # Ao atualizar, a hospedagem pede para desligar: espera as requisições em
        # andamento terminarem (até 20 s) em vez de cortá-las no meio
        "timeout_graceful_shutdown": 20,
    }


def migrar() -> None:
    from alembic import command
    from alembic.config import Config

    configuracao = Config(str(PASTA_DA_API / "alembic.ini"))
    command.upgrade(configuracao, "head")


def main(argumentos: list[str] | None = None) -> int:
    leitor = argparse.ArgumentParser(description="Liga a API do Home In Work no servidor")
    leitor.add_argument("--sem-migrar", action="store_true", help="não roda alembic upgrade head antes")
    opcoes = leitor.parse_args(argumentos)

    from app import config

    problemas = config.problemas_de_producao()
    if problemas:
        print("A API não pode ligar em produção:\n- " + "\n- ".join(problemas), file=sys.stderr)
        return 1

    if not opcoes.sem_migrar:
        print("Atualizando o banco (alembic upgrade head)...", flush=True)
        migrar()

    import uvicorn

    uvicorn.run("app.main:app", **opcoes_do_uvicorn())
    return 0


if __name__ == "__main__":
    sys.exit(main())
