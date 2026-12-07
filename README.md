# API de Serviços Autônomos

API que conecta **clientes** a **prestadores de serviço autônomos**.
Feita com Python + FastAPI + SQLAlchemy (SQLite por enquanto).

## Como rodar

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --reload-dir app
```

`--reload-dir app` faz a API reiniciar só quando mudar algo dentro da pasta `app/`
(e não na `.venv` ou quando o OneDrive mexe em outros arquivos).

Depois abra http://127.0.0.1:8000/docs para testar os endpoints pelo navegador.

## Testes automatizados

```powershell
pip install -r requirements-dev.txt
pytest
```

Cada teste usa um banco novo em memória, então o `servicos.db` nunca é alterado.
Use `pytest -v` para ver o nome de cada teste e `pytest -x` para parar no primeiro erro.

## Estrutura

```
app/
  main.py         -> liga tudo e inicia a API
  config.py       -> configurações (chave do JWT, validade do token)
  database.py     -> conexão com o banco
  models.py       -> tabelas do banco (Usuario, Categoria, Servico, FotoTrabalho)
  schemas.py      -> formato do JSON que entra e sai (com validação)
  security.py     -> hash de senhas e tokens JWT
  dependencias.py -> descobre quem está logado a partir do token
  regras_pedido.py-> máquina de estados do pedido (quem pode mudar para qual status)
  routers/        -> endpoints separados por assunto
tests/
  conftest.py     -> preparação compartilhada (banco de teste, login, etc.)
  test_*.py       -> os testes, um arquivo por assunto
uploads/          -> fotos enviadas (não vai para o Git)
```

## Roadmap

- [x] Cadastro de clientes e prestadores (senha com hash)
- [x] Categorias de serviço
- [x] Prestador cadastra serviços com preço e unidade (hora, dia, serviço, m²)
- [x] Upload de fotos de trabalhos feitos
- [x] Busca de serviços por categoria e cidade
- [x] Login com JWT e rotas protegidas (prestador só mexe nos próprios serviços)
- [x] Testes automatizados (pytest)
- [x] Pedidos: cliente solicita, prestador aceita/recusa (máquina de estados)
- [ ] Avaliações
- [ ] Trocar SQLite por PostgreSQL + migrations (Alembic)
