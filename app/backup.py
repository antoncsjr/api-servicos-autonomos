"""
Cópia de segurança (backup) do banco e das fotos.

Roda no servidor, por quem tem acesso a ele (como o app.equipe):

    python -m app.backup            -> cria backups/homeinwork-AAAA-MM-DD_HHMM.zip
    python -m app.backup --manter 30   (padrão: guarda as 14 cópias mais novas)

O que vai no .zip:
- o banco SQLite, copiado com a "backup API" do próprio SQLite: a cópia sai
  inteira mesmo com a API rodando e gravando (copiar o arquivo .db na mão
  poderia pegar uma gravação pela metade e gerar um banco corrompido);
- as pastas uploads/ (fotos públicas) e privado/ (fotos de pedidos e disputas).

LGPD: o backup tem TODOS os dados pessoais. Guarde num lugar só seu (HD
externo, nuvem com senha forte e verificação em duas etapas), nunca em pasta
pública ou no Git. Quem exclui a conta ainda aparece nas cópias antigas até
elas saírem do rodízio, por isso guardamos poucas (14) e apagamos as velhas.

Para rodar todo dia sozinho no Windows: Agendador de Tarefas -> "Criar Tarefa
Básica" -> Diariamente -> programa: o python.exe do .venv, argumentos:
"-m app.backup", iniciar em: a pasta da API.
"""
import argparse
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from app.arquivos import PASTA_PRIVADA, PASTA_UPLOADS
from app.database import DATABASE_URL

PASTA_BACKUPS = Path("backups")
PREFIXO = "homeinwork-"
MANTER_PADRAO = 14


class BancoNaoSuportado(Exception):
    pass


def caminho_do_sqlite(url: str) -> Path:
    """"sqlite:///./servicos.db" -> Path("servicos.db"). Outros bancos: erro."""
    if not url.startswith("sqlite:///"):
        # PostgreSQL tem a própria ferramenta, que faz isso melhor: pg_dump
        raise BancoNaoSuportado(
            "Este script só copia banco SQLite. No PostgreSQL use: pg_dump -Fc -f backup.dump <endereço>"
        )
    return Path(url.removeprefix("sqlite:///"))


def fazer_backup(
    url: str = DATABASE_URL,
    destino: Path = PASTA_BACKUPS,
    pastas: tuple[Path, ...] = (PASTA_UPLOADS, PASTA_PRIVADA),
    manter: int = MANTER_PADRAO,
    agora: datetime | None = None,
) -> Path:
    """Cria o .zip e apaga os mais antigos. Devolve o caminho do novo."""
    banco = caminho_do_sqlite(url)
    if not banco.exists():
        raise FileNotFoundError(f"Banco não encontrado: {banco}")
    destino.mkdir(parents=True, exist_ok=True)
    carimbo = (agora or datetime.now()).strftime("%Y-%m-%d_%H%M%S")
    arquivo_zip = destino / f"{PREFIXO}{carimbo}.zip"

    with tempfile.TemporaryDirectory() as pasta_temporaria:
        copia = Path(pasta_temporaria) / banco.name
        origem = sqlite3.connect(banco)
        alvo = sqlite3.connect(copia)
        try:
            origem.backup(alvo)  # cópia consistente, mesmo com a API gravando
        finally:
            alvo.close()
            origem.close()

        # Escreve num nome provisório e só renomeia no fim: se faltar espaço
        # no meio, não sobra um .zip pela metade parecendo um backup bom
        provisorio = arquivo_zip.with_suffix(".parcial")
        with zipfile.ZipFile(provisorio, "w", compression=zipfile.ZIP_DEFLATED) as zipado:
            zipado.write(copia, banco.name)
            for pasta in pastas:
                if pasta.is_dir():
                    for foto in sorted(pasta.rglob("*")):
                        if foto.is_file():
                            zipado.write(foto, Path(pasta.name) / foto.relative_to(pasta))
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
    except (BancoNaoSuportado, FileNotFoundError) as erro:
        print(erro, file=sys.stderr)
        return 1
    tamanho_mb = arquivo.stat().st_size / 1_000_000
    print(f"Backup criado: {arquivo} ({tamanho_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
