"""
Cópia de segurança (backup) do banco e das fotos.

Roda no servidor, por quem tem acesso a ele (como o app.equipe):

    python -m app.backup            -> cria backups/homeinwork-AAAA-MM-DD_HHMM.zip
    python -m app.backup --manter 30   (padrão: guarda as 14 cópias mais novas)

O que vai no .zip:
- o banco, copiado de um jeito que sai inteiro mesmo com a API rodando e
  gravando (copiar o arquivo na mão poderia pegar uma gravação pela metade):
    SQLite     -> servicos.db, pela "backup API" do próprio SQLite;
    PostgreSQL -> banco.dump, pelo pg_dump (precisa estar instalado no servidor;
                  se não estiver no PATH, diga onde com a variável PG_DUMP).
                  Para restaurar: pg_restore --clean --no-owner -d <endereço> banco.dump
- as fotos, nas pastas uploads/ (públicas) e privado/ (pedidos, chat e disputas)
  do .zip. Com ARMAZEM_FOTOS=s3, elas são baixadas da nuvem (app/armazem.py).

LGPD: o backup tem TODOS os dados pessoais. Guarde num lugar só seu (HD
externo, nuvem com senha forte e verificação em duas etapas), nunca em pasta
pública ou no Git. Quem exclui a conta ainda aparece nas cópias antigas até
elas saírem do rodízio, por isso guardamos poucas (14) e apagamos as velhas.

Para rodar todo dia sozinho no Windows: Agendador de Tarefas -> "Criar Tarefa
Básica" -> Diariamente -> programa: o python.exe do .venv, argumentos:
"-m app.backup", iniciar em: a pasta da API.
"""
import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.armazem import ArmazemPasta, ArmazemS3, armazem_atual
from app.database import DATABASE_URL

PASTA_BACKUPS = Path("backups")
PREFIXO = "homeinwork-"
MANTER_PADRAO = 14


class BancoNaoSuportado(Exception):
    pass


class FalhaNoBackup(Exception):
    pass


def caminho_do_sqlite(url: str) -> Path:
    """"sqlite:///./servicos.db" -> Path("servicos.db")."""
    return Path(url.removeprefix("sqlite:///"))


def _copiar_sqlite(url: str, pasta: Path) -> Path:
    banco = caminho_do_sqlite(url)
    if not banco.exists():
        raise FileNotFoundError(f"Banco não encontrado: {banco}")
    copia = pasta / banco.name
    origem = sqlite3.connect(banco)
    alvo = sqlite3.connect(copia)
    try:
        origem.backup(alvo)  # cópia consistente, mesmo com a API gravando
    finally:
        alvo.close()
        origem.close()
    return copia


def _copiar_postgres(url: str, pasta: Path) -> Path:
    programa = os.getenv("PG_DUMP") or shutil.which("pg_dump")
    if not programa:
        raise BancoNaoSuportado(
            "pg_dump não encontrado. Instale o cliente do PostgreSQL no servidor "
            "(ou diga onde ele está com a variável PG_DUMP)."
        )
    endereco = make_url(url)
    copia = pasta / "banco.dump"
    comando = [programa, "--format=custom", "--no-owner", f"--file={copia}"]
    if endereco.host:
        comando.append(f"--host={endereco.host}")
    if endereco.port:
        comando.append(f"--port={endereco.port}")
    if endereco.username:
        comando.append(f"--username={endereco.username}")
    comando.append(endereco.database)
    # A senha vai por variável de ambiente, e não no comando: o comando de um
    # programa aparece para qualquer um que liste os processos do servidor
    ambiente = {**os.environ, "PGPASSWORD": endereco.password or ""}
    resultado = subprocess.run(comando, env=ambiente, capture_output=True, text=True)
    if resultado.returncode != 0:
        raise FalhaNoBackup(f"pg_dump falhou: {resultado.stderr.strip()}")
    return copia


def copiar_banco(url: str, pasta: Path) -> Path:
    """Copia o banco para dentro de `pasta` e devolve o arquivo da cópia."""
    if url.startswith("sqlite:///"):
        return _copiar_sqlite(url, pasta)
    if url.startswith(("postgresql", "postgres://")):
        return _copiar_postgres(url, pasta)
    raise BancoNaoSuportado("O backup sabe copiar SQLite e PostgreSQL.")


def fazer_backup(
    url: str = DATABASE_URL,
    destino: Path = PASTA_BACKUPS,
    armazem: ArmazemPasta | ArmazemS3 | None = None,
    manter: int = MANTER_PADRAO,
    agora: datetime | None = None,
) -> Path:
    """Cria o .zip e apaga os mais antigos. Devolve o caminho do novo."""
    destino.mkdir(parents=True, exist_ok=True)
    carimbo = (agora or datetime.now()).strftime("%Y-%m-%d_%H%M%S")
    arquivo_zip = destino / f"{PREFIXO}{carimbo}.zip"

    with tempfile.TemporaryDirectory() as pasta_temporaria:
        copia = copiar_banco(url, Path(pasta_temporaria))

        # Escreve num nome provisório e só renomeia no fim: se faltar espaço
        # no meio, não sobra um .zip pela metade parecendo um backup bom
        provisorio = arquivo_zip.with_suffix(".parcial")
        with zipfile.ZipFile(provisorio, "w", compression=zipfile.ZIP_DEFLATED) as zipado:
            zipado.write(copia, copia.name)
            armazem = armazem or armazem_atual()
            for tipo, pasta_no_zip in (("publico", "uploads"), ("privado", "privado")):
                for nome in armazem.listar(tipo):
                    conteudo = armazem.ler(tipo, nome)
                    if conteudo is not None:  # apagada enquanto o backup rodava
                        zipado.writestr(f"{pasta_no_zip}/{nome}", conteudo)
        provisorio.replace(arquivo_zip)

    apagar_antigos(destino, manter)
    return arquivo_zip


def apagar_antigos(destino: Path, manter: int) -> list[Path]:
    """Deixa só os `manter` backups mais novos (o nome tem a data: ordem = idade)."""
    todos = sorted(destino.glob(f"{PREFIXO}*.zip"))
    velhos = todos[:-manter] if manter > 0 else []
    for velho in velhos:
        velho.unlink()
    return velhos


def main(argumentos: list[str] | None = None) -> int:
    leitor = argparse.ArgumentParser(description="Backup do banco e das fotos do Home In Work")
    leitor.add_argument("--manter", type=int, default=MANTER_PADRAO, help="quantas cópias guardar (padrão 14)")
    opcoes = leitor.parse_args(argumentos)
    if opcoes.manter < 1:
        print("--manter precisa ser pelo menos 1", file=sys.stderr)
        return 2
    try:
        arquivo = fazer_backup(manter=opcoes.manter)
    except (BancoNaoSuportado, FalhaNoBackup, FileNotFoundError) as erro:
        print(erro, file=sys.stderr)
        return 1
    tamanho_mb = arquivo.stat().st_size / 1_000_000
    print(f"Backup criado: {arquivo} ({tamanho_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
