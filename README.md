# API de Serviços Autônomos

API REST que conecta **clientes** a **prestadores de serviço autônomos** (eletricistas, diaristas,
pintores...), no estilo de apps como Uber e iFood. O prestador divulga seus serviços com preço e
fotos de trabalhos feitos; o cliente encontra, faz o pedido e acompanha cada etapa.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)
![Testes](https://img.shields.io/badge/testes-77%20passando-brightgreen)

> Projeto de estudo desenvolvido durante o curso de Análise e Desenvolvimento de Sistemas.

## Funcionalidades

- **Cadastro** de clientes e prestadores, com senha protegida por hash (bcrypt)
- **Login com JWT** e rotas protegidas por perfil (cliente / prestador)
- **Serviços** com preço e forma de cobrança (por hora, dia, serviço ou m²)
- **Portfólio**: upload de fotos de trabalhos já feitos, com validação de tipo e tamanho
- **Busca** de serviços por categoria e cidade, com ordenação pelos mais bem avaliados
- **Pedidos** com ciclo de vida controlado por uma máquina de estados
- **Avaliações** após o serviço concluído: nota de 1 a 5, comentário e até 3 **pontos fortes**
  (pontualidade, capricho, educação...), com média e ranking de elogios calculados pelo banco
- **77 testes automatizados** (unidade e integração) com pytest

## Tecnologias

| | |
|---|---|
| Linguagem | Python 3.12 |
| Framework web | FastAPI (documentação interativa automática via OpenAPI/Swagger) |
| Banco de dados | SQLite + SQLAlchemy 2.0 (ORM) |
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
| POST | `/auth/login` | público | Troca e-mail e senha por um token JWT |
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
python seed.py                      # opcional: cria usuários e dados de teste
uvicorn app.main:app --reload --reload-dir app
```

Abra **http://127.0.0.1:8000/docs** para testar todos os endpoints pelo navegador.
Para as rotas protegidas, clique em **Authorize** e entre com um usuário do `seed.py`.

## Testes

```powershell
pip install -r requirements-dev.txt
pytest -v
```

Cada teste roda com um banco novo em memória, isolado dos outros e do banco de desenvolvimento.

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
tests/              -> testes de unidade e de integração
seed.py             -> popula o banco com dados de teste
```

## Roadmap

- [x] Cadastro de clientes e prestadores
- [x] Login com JWT e rotas protegidas
- [x] Serviços com preço, categorias e fotos de portfólio
- [x] Busca por categoria e cidade
- [x] Pedidos com máquina de estados
- [x] Testes automatizados
- [x] Avaliações (nota de 1 a 5 e média do prestador)
- [ ] Perfil de administrador
- [ ] PostgreSQL + migrations com Alembic
- [ ] Busca por localização (prestadores próximos)
- [ ] Deploy em nuvem
- [ ] Front-end / app mobile
