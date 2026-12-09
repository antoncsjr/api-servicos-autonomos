# Receita da "caixa" (imagem) que roda a API no servidor. Quase toda hospedagem
# sabe ler este arquivo: Railway, Render, Fly.io, ou um servidor próprio com Docker.
#
# Para testar no seu computador (precisa do Docker instalado):
#   docker build -t homeinwork-api .
#   docker run -p 8000:8000 --env-file .env homeinwork-api
FROM python:3.12-slim-trixie

# Python sem arquivos .pyc e com os prints aparecendo na hora no log da hospedagem
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Cliente do PostgreSQL: o pg_dump que o "python -m app.backup" usa.
# (O do Debian trixie é a versão 17, que copia bancos 17 e mais antigos.)
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Primeiro só as dependências: enquanto o requirements.txt não mudar, o Docker
# reaproveita esta etapa e a imagem nova sai em segundos
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini .
COPY migrations ./migrations
COPY app ./app

# A API NÃO roda como administrador (root) da caixa: se alguém um dia achar uma
# falha nela, fica preso a um usuário sem poder nenhum
RUN useradd --create-home --uid 10001 homeinwork \
    && mkdir -p uploads privado backups \
    && chown -R homeinwork:homeinwork uploads privado backups
USER homeinwork

EXPOSE 8000

# A hospedagem pergunta "está viva?" aqui (veja GET /saude em app/main.py)
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/saude' % os.getenv('PORT', '8000'), timeout=4)"

CMD ["python", "-m", "app.servidor"]
