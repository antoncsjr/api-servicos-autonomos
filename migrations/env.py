"""
Configuração do Alembic: é este arquivo que roda quando você usa os comandos
`alembic upgrade`, `alembic revision`, etc.

O que personalizamos aqui:
  1. O endereço do banco vem do app (app/database.py), num lugar só.
  2. target_metadata aponta para os nossos models, para o Alembic conseguir
     COMPARAR os models com o banco e gerar migrations sozinho (--autogenerate).
  3. render_as_batch=True, por causa de uma limitação do SQLite (veja abaixo).
"""
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

# Importar os models é o que "registra" as tabelas no Base.metadata
import app.models  # noqa: F401
from app.database import DATABASE_URL, Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Se ninguém passou outro endereço (os testes passam), usa o mesmo banco da API
if not config.get_main_option("sqlalchemy.url"):
    config.set_main_option("sqlalchemy.url", DATABASE_URL)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Modo 'offline': só gera o SQL na tela, sem conectar no banco (alembic upgrade --sql)."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Modo normal: conecta no banco e aplica as migrations."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # O SQLite não sabe fazer vários tipos de ALTER TABLE (ex.: apagar uma
            # coluna em versões antigas, mudar o tipo). Com batch, o Alembic recria a
            # tabela por baixo dos panos: cria uma nova, copia os dados e troca.
            render_as_batch=True,
            compare_type=True,  # também detecta quando o TIPO de uma coluna muda
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
