# API de Serviços Autônomos

API REST que conecta **clientes** a **prestadores de serviço autônomos** (eletricistas, diaristas,
pintores...), no estilo de apps como Uber e iFood. O prestador divulga seus serviços com preço e
fotos de trabalhos feitos; o cliente encontra, faz o pedido e acompanha cada etapa.

📱 É o **back-end de um app para celular** (Android e iPhone): o aplicativo consome esta API pela internet.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)
![Testes](https://img.shields.io/badge/testes-89%20passando-brightgreen)

> Projeto de estudo desenvolvido durante o curso de Análise e Desenvolvimento de Sistemas.

## Funcionalidades

- **Cadastro** de clientes e prestadores, com senha protegida por hash (bcrypt)
- **Login com JWT** e rotas protegidas por perfil (cliente / prestador)
- **Refresh token** com rotação e detecção de reuso: o usuário continua logado no app por
  semanas, e um token roubado derruba todas as sessões
- **Serviços** com preço e forma de cobrança (por hora, dia, serviço ou m²)
- **Portfólio**: upload de fotos de trabalhos já feitos, com validação de tipo e tamanho
- **Busca** de serviços por categoria e cidade, com ordenação pelos mais bem avaliados
- **Pedidos** com ciclo de vida controlado por uma máquina de estados
- **Avaliações** após o serviço concluído: nota de 1 a 5, comentário e até 3 **pontos fortes**
  (pontualidade, capricho, educação...), com média e ranking de elogios calculados pelo banco
- **Migrations** com Alembic: a estrutura do banco é versionada junto com o código
- **89 testes automatizados** (unidade, integração e migrations) com pytest

## Tecnologias

| | |
|---|---|
| Linguagem | Python 3.12 |
| Framework web | FastAPI (documentação interativa automática via OpenAPI/Swagger) |
| Banco de dados | SQLite + SQLAlchemy 2.0 (ORM) + Alembic (migrations) |
| Validação | Pydantic |
| Autenticação | JWT (PyJWT) + bcrypt |
| Testes | pytest + TestClient |

## Ciclo de vida do pedido

As regras ficam em uma tabela de transições ([app/regras_pedido.py](app/regras_pedido.py)),
que define para qual status cada pedido pode ir e **quem** pode fazer essa mudança.

```mermaid
stateDiagram-v2
    [*] --> pendente: cliente faz o pedido
    pendente --> aceito: prestador
    pendente --> recusado: prestador
    pendente --> cancelado: cliente
    aceito --> em_andamento: prestador
    aceito --> cancelado: cliente
    em_andamento --> concluido: prestador
    concluido --> [*]
    recusado --> [*]
    cancelado --> [*]
```

## Modelo de dados

```mermaid
erDiagram
    USUARIO ||--o{ SERVICO : "oferece (prestador)"
    CATEGORIA ||--o{ SERVICO : agrupa
    SERVICO ||--o{ FOTO_TRABALHO : tem
    USUARIO ||--o{ PEDIDO : "faz (cliente)"
    USUARIO ||--o{ PEDIDO : "recebe (prestador)"
    SERVICO ||--o{ PEDIDO : recebe
    PEDIDO ||--o| AVALIACAO : "recebe (1 por pedido)"
    AVALIACAO ||--o{ AVALIACAO_PONTO_FORTE : marca
```

## Endpoints

| Método | Rota | Acesso | Descrição |
|---|---|---|---|
| POST | `/usuarios` | público | Cadastro de cliente ou prestador |
| GET | `/usuarios/{id}` | público | Dados de um usuário |
| POST | `/auth/login` | público | Troca e-mail e senha por um access token (30 min) e um refresh token (30 dias) |
| POST | `/auth/refresh` | público | Troca um refresh token por um par novo (cada refresh token vale uma vez) |
| POST | `/auth/logout` | público | Cancela o refresh token do aparelho |
| GET | `/auth/me` | logado | Dados de quem está logado |
| GET | `/categorias` | público | Lista as categorias |
| POST | `/categorias` | público* | Cria uma categoria |
| GET | `/servicos` | público | Busca serviços (filtros: `categoria_id`, `cidade`; `ordenar=melhor_avaliados`) |
| GET | `/servicos/{id}` | público | Detalhes de um serviço, com fotos |
| POST | `/servicos` | prestador | Cadastra um serviço |
| POST | `/servicos/{id}/fotos` | dono do serviço | Envia uma foto de trabalho feito |
| POST | `/pedidos` | cliente | Faz um pedido |
| GET | `/pedidos` | logado | Lista os pedidos feitos (cliente) ou recebidos (prestador) |
| GET | `/pedidos/{id}` | participantes | Detalhes de um pedido |
| PATCH | `/pedidos/{id}/status` | participantes | Aceitar, recusar, iniciar, concluir ou cancelar |
| POST | `/pedidos/{id}/avaliacao` | cliente do pedido | Avalia um pedido concluído (nota, comentário e pontos fortes) |
| GET | `/prestadores/{id}/avaliacoes` | público | Média, pontos fortes mais citados e lista de avaliações |

\* Futuramente restrito a administradores.

## Como rodar

Pré-requisito: Python 3.12+

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # no Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head                # cria/atualiza as tabelas do banco
python seed.py                      # opcional: cria usuários e dados de teste
uvicorn app.main:app --reload --reload-dir app
```

Abra **http://127.0.0.1:8000/docs** para testar todos os endpoints pelo navegador.
Para as rotas protegidas, clique em **Authorize** e entre com um usuário do `seed.py`.

## Migrations (Alembic)

A estrutura do banco é versionada na pasta `migrations/`, junto com o código.

```powershell
# Depois de mudar algo em app/models.py, gere a migration:
alembic revision --autogenerate -m "descreva a mudança"
# Confira o arquivo gerado em migrations/versions/ e aplique:
alembic upgrade head
# Desfazer a última migration:
alembic downgrade -1
# Ver em qual versão o banco está:
alembic current
```

Para usar outro banco (ex.: PostgreSQL), defina a variável de ambiente `DATABASE_URL`.

## Testes

```powershell
pip install -r requirements-dev.txt
pytest -v
```

Cada teste roda com um banco novo em memória, isolado dos outros e do banco de desenvolvimento.
Os testes também conferem se as migrations estão em dia com os models.

## Estrutura do projeto

```
app/
  main.py           -> cria a aplicação e registra as rotas
  config.py         -> configurações (chave do JWT, validade do token)
  database.py       -> conexão com o banco
  models.py         -> tabelas (Usuario, Categoria, Servico, FotoTrabalho, Pedido, Avaliacao)
  schemas.py        -> formato e validação dos dados de entrada e saída
  security.py       -> hash de senhas e tokens JWT
  dependencias.py   -> identifica o usuário logado a partir do token
  regras_pedido.py  -> máquina de estados do pedido
  routers/          -> endpoints separados por assunto
migrations/         -> histórico de versões do banco (Alembic)
tests/              -> testes de unidade, de integração e das migrations
seed.py             -> popula o banco com dados de teste
```

## Roadmap

- [x] Cadastro de clientes e prestadores
- [x] Login com JWT e rotas protegidas
- [x] Serviços com preço, categorias e fotos de portfólio
- [x] Busca por categoria e cidade
- [x] Pedidos com máquina de estados
- [x] Testes automatizados
- [x] Avaliações com nota, comentário e pontos fortes
- [x] Migrations com Alembic

**Próximos passos, pensando no app de celular:**

- [x] Refresh token (manter o usuário logado no app por semanas)
- [ ] Fotos de celular: suporte a HEIC, compressão automática e foto de perfil
- [ ] Paginação das listas (rolagem infinita)
- [ ] Busca por localização via GPS (prestadores perto de mim)
- [ ] PostgreSQL + deploy em nuvem (API acessível pelo celular)
- [ ] App mobile (React Native ou Flutter)
- [ ] Notificações push (novo pedido, pedido aceito...)
- [ ] Perfil de administrador
