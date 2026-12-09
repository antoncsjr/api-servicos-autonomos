# Arquitetura do Home In Work

O Home In Work tem **duas peças** que conversam pela internet:

- **O app** (React Native com Expo), que roda no celular de cada pessoa. Repositório: `home-in-work-app`.
- **A API** (Python com FastAPI), que roda num servidor, é uma só para todo mundo e guarda os dados. É este repositório.

O app nunca fala direto com o banco de dados, com o intermediador de pagamento ou com o serviço de e-mail. Ele só
fala com a API, e a API decide o que cada pessoa pode ver e fazer.

## Desenho geral

```mermaid
flowchart LR
    subgraph Celular
        APP["App Home In Work<br/>(Expo / React Native)"]
    end

    subgraph Servidor
        API["API<br/>(FastAPI)"]
        REL["Relógio de fundo<br/>(prazos e lembretes)"]
        DB[("Banco de dados<br/>SQLite hoje, PostgreSQL no ar")]
        UP[("Fotos<br/>pastas no PC, nuvem S3 no ar")]
    end

    ASAAS["Asaas<br/>(cobrança e repasse)"]
    SMTP["Serviço de e-mail<br/>(SMTP)"]
    EXPO["Expo Push<br/>(Apple e Google)"]
    WEB["Navegador<br/>(perfil público, termos,<br/>excluir conta)"]

    APP -- "HTTPS + JSON<br/>token de acesso" --> API
    WEB -- "HTML sem scripts" --> API
    API --> DB
    API --> UP
    REL --> DB
    API -- "cria cobrança,<br/>faz repasse" --> ASAAS
    ASAAS -- "webhook assinado<br/>(pago, repasse feito)" --> API
    API -- "códigos e avisos" --> SMTP
    API -- "notificações" --> EXPO
    EXPO --> APP
```

## O caminho de uma requisição

Exemplo: a Ana abre a lista dos pedidos dela.

1. O app chama `GET /pedidos` com o **token de acesso** no cabeçalho `Authorization: Bearer ...`.
2. A API passa pelas camadas de proteção (`app/protecao.py`): cabeçalhos de segurança, limite de tamanho do corpo e
   IP real atrás do proxy.
3. A dependência `get_usuario_atual` (`app/dependencias.py`) confere o token e descobre quem é a pessoa.
4. A rota em `app/routers/pedidos.py` busca no banco **só os pedidos dela** e monta a resposta com os
   schemas de `app/schemas.py`. Os schemas filtram o que sai: senha, telefone e endereço nunca vão para quem não deve ver.
5. O app recebe o JSON e desenha a tela.

## Pastas da API

| Pasta / arquivo | O que tem |
|---|---|
| `app/main.py` | Monta a API: camadas de proteção, rotas, o relógio de fundo e `GET /saude` |
| `app/servidor.py` | Liga a API no servidor: confere, migra e sobe o uvicorn (`Dockerfile`, `Procfile`) |
| `app/config.py` | Todas as configurações, lidas das variáveis de ambiente (`.env`) |
| `app/models.py` | As tabelas do banco (SQLAlchemy) |
| `app/schemas.py` | O formato do que entra e sai de cada rota (Pydantic) |
| `app/routers/` | As rotas, uma área por arquivo (veja a tabela abaixo) |
| `app/regras_pedido.py` | A máquina de estados do pedido (quem pode mudar de qual status para qual) |
| `app/pagamentos.py` | A conversa com o intermediador: simulado nos testes, Asaas de verdade |
| `app/lembretes.py` | O relógio que roda a cada minuto: prazos vencidos, lembretes e faxina |
| `app/notificacoes.py` | Avisos no sininho e push no celular |
| `app/email.py` | Envio de e-mail (no terminal em desenvolvimento, SMTP no ar) |
| `app/limite.py` | Limite de tentativas (senha errada, cadastros, denúncias), guardado no banco |
| `app/security.py`, `app/senhas.py` | Tokens, hash de senha e regras de senha forte |
| `app/html_publico.py` | A casca das páginas públicas (perfil compartilhado, termos, excluir conta) |
| `app/textos_legais.py` | Texto dos Termos e da Política de Privacidade (o app e o site usam o mesmo) |
| `app/backup.py` | Backup do banco e das fotos num .zip |
| `app/armazem.py` | Onde as fotos ficam: pastas do disco ou nuvem S3 (R2, Amazon) |
| `app/funcoes_sql.py` | Funções da busca (sem acento, distância) dentro do PostgreSQL |
| `migrations/` | As mudanças do banco ao longo do tempo (Alembic) |
| `tests/` | Os testes automáticos (pytest) |

### As áreas da API (`app/routers/`)

| Arquivo | Área |
|---|---|
| `auth.py` | Cadastro, login, renovação do token, esqueci a senha |
| `usuarios.py`, `email_conta.py` | Conta da pessoa, confirmar e trocar e-mail |
| `privacidade.py` | LGPD: o que coletamos, corrigir, exportar e excluir a conta |
| `prestadores.py`, `pagina_publica.py` | Perfil público do profissional (no app e no link compartilhado) |
| `servicos.py`, `categorias.py`, `cidades.py` | Anúncios, categorias e a lista de cidades do IBGE |
| `timeline.py`, `favoritos.py` | Busca, filtros, "perto de mim" e favoritos |
| `agenda.py` | Dias e horários de atendimento do profissional |
| `pedidos.py` | O pedido inteiro: criar, aceitar, código de início, terminar, confirmar, contestar |
| `pagamentos.py`, `ganhos.py` | Cobrança, webhook do intermediador, conta de recebimento e repasses |
| `mensagens.py` | Chat do pedido (texto e foto) |
| `avaliacoes.py` | Avaliações do cliente e a nota que o profissional dá ao cliente |
| `notificacoes.py` | Sininho, aparelhos de push e preferências de avisos |
| `seguranca.py` | Denunciar e bloquear |
| `suporte.py` | "Fale com a gente" |
| `painel.py` | Painel do profissional (visitas, notas, ganhos por mês) |
| `equipe.py` | Área da equipe: disputas, denúncias, selo de verificado |
| `paginas_legais.py` | Páginas públicas de termos, privacidade e exclusão de conta |

## Pastas do app (`home-in-work-app/src`)

| Pasta / arquivo | O que tem |
|---|---|
| `app/` | As telas. Cada arquivo vira uma rota do Expo Router (ex.: `app/pedido/[id].js` é `/pedido/7`) |
| `app/(abas)/` | As abas de baixo: Início, Busca, Serviços e Perfil |
| `app/conta/` | As telas do menu Perfil (agenda, painel, favoritos, privacidade...) |
| `app/equipe/` | A área da equipe (só aparece para quem é da equipe) |
| `componentes/` | Peças usadas por várias telas |
| `api.js` | Todas as chamadas à API, num lugar só |
| `sessao.js` | Login e tokens: o token de acesso fica na memória, o de renovação no cofre do celular (SecureStore) |
| `config.js` | Endereço da API (`EXPO_PUBLIC_API_URL`) e as cores |
| `__tests__/` | Testes automáticos (Jest) |

## Login e tokens

```mermaid
sequenceDiagram
    participant App
    participant API
    App->>API: POST /auth/login (e-mail e senha)
    API-->>App: token de acesso (30 min) + token de renovação (30 dias)
    Note over App: acesso na memória<br/>renovação no cofre do celular
    App->>API: GET /pedidos com o token de acesso
    API-->>App: os pedidos
    Note over App: 30 minutos depois...
    App->>API: GET /pedidos (token vencido)
    API-->>App: 401
    App->>API: POST /auth/refresh com o token de renovação
    API-->>App: tokens novos (o de renovação antigo deixa de valer)
    App->>API: GET /pedidos de novo
```

Por que dois tokens? O de acesso vai em toda requisição, então vale pouco tempo: se vazar, para de funcionar logo.
O de renovação fica guardado no cofre do celular e serve para pegar um de acesso novo sem pedir a senha de novo.
Sair da conta, trocar a senha ou excluir a conta derruba os tokens de renovação.

## Qualidade

- **Testes:** `pytest` na API (mais de 700 testes) e `npm test` (Jest) no app.
- **Integração contínua:** a cada push, o GitHub Actions roda os testes da API (`.github/workflows/testes.yml`).
- **Migrações:** um teste confere que os models e as migrações do Alembic descrevem o mesmo banco.
- **Lint:** `npm run lint` (ESLint) no app.

Veja também: [fluxo do pedido e do dinheiro](fluxo-do-pedido.md), [decisões importantes](decisoes.md) e
[como colocar no ar](colocar-no-ar.md).
