# 🏠 Home In Work

API REST do app **Home In Work**, que conecta **clientes** a **prestadores de serviço autônomos** (eletricistas, diaristas,
pintores...), no estilo de apps como Uber e iFood. O prestador divulga seus serviços com preço e
fotos de trabalhos feitos; o cliente encontra, faz o pedido e acompanha cada etapa.

📱 É o **back-end de um app para celular** (Android e iPhone): o aplicativo consome esta API pela internet.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)
![Testes](https://img.shields.io/badge/testes-792%20passando-brightgreen)
[![CI](https://github.com/antoncsjr/api-servicos-autonomos/actions/workflows/testes.yml/badge.svg)](https://github.com/antoncsjr/api-servicos-autonomos/actions/workflows/testes.yml)
![LGPD](https://img.shields.io/badge/LGPD-Lei%2013.709%2F2018-blue)

> Projeto de estudo desenvolvido durante o curso de Análise e Desenvolvimento de Sistemas.

## Documentação

| Documento | O que explica |
|---|---|
| [Arquitetura](docs/arquitetura.md) | As peças do sistema, o caminho de uma requisição, as pastas da API e do app, login e tokens |
| [Fluxo do pedido e do dinheiro](docs/fluxo-do-pedido.md) | Os status do pedido e do pagamento, o repasse ao profissional, a taxa e o relógio de fundo |
| [Decisões importantes](docs/decisoes.md) | O que foi decidido e por quê (pagamento, privacidade, segurança) |
| [Como colocar no ar](docs/colocar-no-ar.md) | O passo a passo e a lista do que falta para o lançamento |
| [Custos e lojas](docs/custos-e-lojas.md) | Quanto custa lançar, comparativo de servidores e o que falta para a Google Play e a App Store |

Com a API rodando, a lista de todas as rotas, com um botão para testar cada uma, fica em
[http://localhost:8000/docs](http://localhost:8000/docs) (gerada automaticamente pelo FastAPI).

## Funcionalidades

- **Conta única**: a mesma pessoa contrata e oferece serviços (quem é cliente ou prestador é decidido em cada pedido), com senha protegida por hash (bcrypt)
- **Login com JWT**; permissões pelo papel no pedido (cliente ou prestador daquele pedido) e por ser dono do serviço
- **Refresh token** com rotação e detecção de reuso: o usuário continua logado no app por
  semanas, e um token roubado derruba todas as sessões
- **Serviços** com preço e forma de cobrança (por hora, dia, serviço ou m²)
- **Perfil do prestador** completo numa chamada só: foto de rosto, serviços com preços e fotos,
  média de estrelas, pontos fortes, últimas avaliações e quantos serviços já concluiu
- **Portfólio**: upload e remoção de fotos de trabalhos já feitos, com validação de tipo e tamanho
- **Gestão dos serviços** pelo próprio prestador: editar preço e descrição, desativar e reativar
- **Cidade, estado e telefone obrigatórios**: o prestador é encontrado pela região e vê de onde vem cada pedido (contas antigas completam o cadastro antes de contratar ou anunciar)
- **Cidades padronizadas (IBGE)**: a cidade é escolhida na lista oficial dos 5.571 municípios e guardada com o nome oficial ("sao paulo" + SP vira "São Paulo"), então a busca nunca separa a mesma cidade em duas
- **Notificações**: cada passo do pedido (novo pedido, aceite, pagamento, início, "terminei", conclusão, contestação, mensagem nova) gera um aviso para a OUTRA pessoa, guardado no "sininho" e enviado por push (Expo) aos celulares registrados. O texto nunca leva endereço, telefone ou o conteúdo do chat
- **Busca** pelo nome do profissional ou pelo serviço (sem ligar para acentos: "joao" acha João), por cidade, estado ou **região do Brasil** (Norte, Nordeste, Centro-Oeste, Sudeste, Sul), com **filtros** (faixa de preço, nota mínima,
  só perfis verificados), **5 ordens** (recentes, melhor avaliados, mais avaliados, menor e maior preço) e
  **paginação** de 20 em 20 (rolagem infinita no app)
- **Perto de mim**: busca até 5, 10, 20 ou 50 km, com a distância em cada resultado e a ordem "mais perto". O
  profissional aparece só se ATIVAR a localização, guardada arredondada a ~1 km (nunca o endereço); a posição de
  quem busca não é guardada
- **Favoritos**: o cliente salva profissionais para chamar de novo
- **Região de atendimento**: além da cidade onde mora, o profissional marca até 10 cidades e os bairros onde
  atende, e aparece na busca de todas elas
- **Orçamento**: serviços "sob orçamento" (ou qualquer pedido) recebem um valor com descrição do que está
  incluído; o cliente aceita ou recusa antes de pagar
- **Agenda em calendário**: o profissional toca num dia do calendário e escolhe o horário daquele dia, com minutos (ex.: 8h30 às 16h45) e pausa opcional; o atalho "Seg. a sex." marca os dias úteis do mês; o cliente escolhe o dia num calendário com só os horários livres (de 30 em 30 minutos)
- **Duração e horário combinado**: cada anúncio diz quanto tempo o trabalho leva (1h, meio período, dia inteiro ou "a combinar"); a agenda só oferece os começos em que o trabalho cabe inteiro e cada pedido ocupa a agenda pelo tempo dele. O horário do cliente é uma sugestão: o profissional pode propor outro dia/hora/duração e o cliente aceita ou recusa; se o trabalho passar do previsto, o profissional estende o tempo
- **Horário reservado**: assim que o cliente pede, aquele horário fica reservado ; se o profissional recusa ou o cliente cancela, ele volta a ficar livre; se aceita, continua ocupado. Dois pedidos para o mesmo horário no mesmo instante: só o primeiro passa (uma trava por profissional)
- **Sem dias marcados, sem pedidos**: dia que o profissional não marca no calendário é dia sem atendimento; sem nenhum dia marcado ele não recebe pedidos, e o app mostra um aviso para ele montar a agenda
  (sem choque com outros pedidos) nos próximos 14 dias
- **Painel do profissional**: ganhos dos últimos 6 meses, valor a receber, pedidos esperando, nota,
  avaliações sem resposta e visitas ao perfil (só a contagem por dia, sem guardar quem visitou)
- **Resposta às avaliações**: o profissional responde publicamente, uma vez, a cada avaliação
- **Fotos no chat**: privadas, só para os dois do pedido (e para a equipe, numa disputa)
- **Selo de perfil verificado**: dado só pela equipe, depois de conferir a identidade por fora do app
- **Pedidos** com ciclo de vida controlado por uma máquina de estados
- **Pagamento** com taxa de 5% do app (**3,5% no lançamento, até 31/03/2027**; mínimo de R$ 2,50 por pedido), dinheiro retido até a conclusão e aviso assinado do intermediador
- **Ganhos do profissional**: a receber, recebido no mês, últimos 6 meses e cada serviço pago (valor, taxa e quanto ficou). O dinheiro vai para a **conta de recebimento dele no Asaas** (subconta): o app não guarda saldo nem chave Pix
- **Lembretes de horário**: o cliente e o profissional recebem um aviso na véspera e 1 hora antes do serviço combinado. Se ainda não foi pago, o lembrete diz isso (o cliente lembra de pagar; o profissional sabe que não deve sair). Sem endereço nem valores no texto do push
- **Avaliações** após o serviço concluído: nota de 1 a 5, comentário e até 3 **pontos fortes**
  (pontualidade, capricho, educação...), com média e ranking de elogios calculados pelo banco
- **Lembrete de avaliar**: 1 dia depois do serviço concluído, o cliente que ainda não avaliou recebe um aviso, uma vez só (não lembra de serviço com mais de 7 dias nem do que ele tirou da lista)
- **Recusar e cancelar com motivo**: motivos prontos ou texto livre (até 200 caracteres), que aparecem no pedido da outra pessoa (no push, só "toque para ver o motivo"). O profissional pode desistir de um pedido já aceito (ficou doente, imprevisto), mas o motivo é obrigatório e, se já foi pago, o dinheiro volta ao cliente
- **Fale com a gente**: perguntas frequentes e mensagem para a equipe, que responde pelo app (com aviso). Quem não consegue entrar (ex.: conta invadida) também escreve, informando um e-mail para a resposta, com limite por IP contra spam
- **Profissional avalia o cliente**: depois de concluído, só a nota (1 a 5, sem comentário). O profissional vê a média do cliente no pedido, antes de aceitar; o cliente não vê a nota de cada pedido (só na exportação de dados)
- **Fotos no pedido**: o cliente pode mandar até 3 fotos do problema (ao pedir ou enquanto o pedido está pendente/aceito). São privadas: só o cliente e o profissional do pedido veem, e somem quando o cliente apaga a conta
- **Preferências de avisos**: cada pessoa escolhe se o celular toca para mensagens do chat, lembretes e respostas às avaliações. Desligar só tira o push (o aviso fica no sininho); avisos de pedido, pagamento e segurança da conta chegam sempre
- **Página pública do perfil** (`/p/{id}`): o link que o app compartilha abre uma página com nome, cidade, nota e serviços (nunca contato), com prévia no WhatsApp e o botão "Abrir no app". Sem nenhum script, e tudo o que a pessoa digitou é escapado (contra XSS)
- **Páginas que as lojas pedem** (sem login, sem nenhum script): `/termos`, `/politica-de-privacidade` e `/conta/excluir`, para pedir a exclusão da conta sem o app (exigência da Google Play). A exclusão pela web manda um link ao e-mail da conta (só o hash fica no banco, vale 30 minutos e uma vez só) e só exclui depois que a pessoa aperta o botão: abrir o link não basta, porque programas de e-mail abrem links sozinhos. A resposta é a mesma com ou sem conta, para ninguém descobrir quem está cadastrado. Os textos dos termos ficam em `app/textos_legais.py`, a mesma fonte que o app usa
- **Desistências no perfil**: o perfil público mostra quantos pedidos o profissional aceitou e depois cancelou nos últimos 12 meses (recusar um pedido novo não conta)
- **Disputas resolvidas pela equipe**: sem acordo, um administrador vê as provas dos dois lados
  (linha do tempo, motivo, resposta, fotos e chat) e decide liberar ou devolver o pagamento, com justificativa
- **Denunciar e bloquear**: denúncias com motivo e descrição vão só para a equipe (o denunciado nunca sabe
  quem foi); o bloqueio vale para os dois lados, sem pedido novo nem mensagem entre as duas pessoas
- **Proteção contra força bruta**: limite de tentativas no login (por e-mail e por IP), no cadastro,
  nas denúncias e na recuperação de senha, com resposta 429 e `Retry-After`
- **Esqueci minha senha**: código de 6 números por e-mail (guardado só como hash), válido por 15 minutos e
  5 tentativas; a resposta é sempre a mesma, para não revelar quais e-mails têm conta
- **E-mail confirmado por código**: no cadastro e na troca de e-mail (que exige a senha atual; o
  e-mail antigo recebe um aviso). O `PATCH /me` não troca o e-mail
- **Senhas fortes**: mínimo de 8, máximo de 72 bytes (o limite do bcrypt) e recusa das senhas mais comuns;
  trocar ou redefinir a senha derruba na hora os tokens de acesso antigos (versão da sessão no JWT)
- **Fotos limpas**: cada imagem é aberta e redesenhada com o Pillow (só passa imagem de verdade), sem os
  metadados EXIF (o GPS da foto não vaza o endereço do cliente), com limite de tamanho e de pixels
- **Proteções gerais**: limite de tamanho das requisições, cabeçalhos de segurança (nosniff, anti-iframe,
  HSTS em produção), IP real atrás do proxy só de proxies confiáveis e `/docs` desligado em produção
- **Trava de produção**: com `AMBIENTE=producao`, a API se recusa a iniciar com chaves de exemplo,
  pagamento simulado, e-mail só no terminal ou sem dizer quais são os proxies
- **Migrations** com Alembic: a estrutura do banco é versionada junto com o código
- **Testes automatizados** (unidade, integração e migrations) com pytest

## Privacidade e LGPD

A API foi construída seguindo a **Lei Geral de Proteção de Dados** (Lei nº 13.709/2018):

| Princípio / direito | Como a API atende |
|---|---|
| Necessidade (art. 6º, III) | Perfil público sem e-mail e telefone; contato só entre quem tem um pedido em comum |
| Transparência (art. 9º) | `GET /privacidade` lista os dados coletados, a finalidade de cada um e o contato do encarregado |
| Prova do consentimento (art. 8º) | Aceite dos Termos e da Política de Privacidade registrado com versão e data |
| Menores de idade (art. 14) | Cadastro exige declaração de maioridade |
| Acesso e portabilidade (art. 18, II e V) | `GET /me/exportar` devolve todos os dados da pessoa em JSON |
| Correção (art. 18, III) | `PATCH /me` (o e-mail, por ser a chave da conta, troca com senha + código em `/me/email/trocar`) |
| Eliminação (art. 18, VI) | `POST /me/excluir-conta` anonimiza os dados pessoais e apaga fotos e sessões, mantendo o histórico de terceiros sem identificar a pessoa (art. 12) |
| Segurança (art. 46) | Senhas com bcrypt, refresh tokens e códigos guardados só como hash, tokens curtos com rotação, limite de tentativas, fotos sem metadados (GPS) |

**Marco Civil da Internet (Lei nº 12.965/2014), art. 15:** toda requisição gera um registro de acesso
com data/hora (UTC), IP, porta de origem e usuário (quando logado). Atrás de um proxy (nginx etc.),
o IP e a porta reais vêm dos cabeçalhos `X-Forwarded-For` e `X-Client-Port`, aceitos só dos IPs
listados em `PROXIES_CONFIAVEIS`. Os registros ficam em sigilo,
não são expostos por nenhuma rota e são apagados após 186 dias (o maior período de 6 meses tem 184).
A limpeza roda sozinha no relógio da API (de minuto em minuto, junto com os lembretes). Para rodar na mão:
`python -m app.registro_acesso`.

> A parte técnica não substitui os documentos e processos exigidos pela lei
> (Termos de Uso, Política de Privacidade, encarregado de dados), que devem ter apoio jurídico.

## Tecnologias

| | |
|---|---|
| Linguagem | Python 3.12 |
| Framework web | FastAPI (documentação interativa automática via OpenAPI/Swagger) |
| Banco de dados | SQLite (desenvolvimento) e PostgreSQL (servidor) + SQLAlchemy 2.0 (ORM) + Alembic (migrations) |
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
    aceito --> em_andamento: prestador digita o código do cliente
    aceito --> cancelado: cliente
    em_andamento --> aguardando_confirmacao: prestador ("terminei")
    aguardando_confirmacao --> concluido: cliente confirma ou 48h sem resposta
    aguardando_confirmacao --> em_disputa: cliente contesta com motivo e fotos
    em_disputa --> concluido: cliente retira a contestação
    em_disputa --> cancelado: prestador devolve o pagamento
    em_disputa --> concluido: equipe decide "liberar"
    em_disputa --> cancelado: equipe decide "devolver"
    concluido --> [*]
    recusado --> [*]
    cancelado --> [*]
```

### Pagamento com taxa, sem como burlar

O cliente paga o preço anunciado; o Home In Work fica com **3,5%** (`TAXA_PLATAFORMA_PERCENTUAL`), descontados do
valor do prestador (ex.: serviço de R$ 120,00 → prestador recebe R$ 115,80). A taxa é calculada e **congelada no pedido**,
então o prestador vê quanto recebe antes de aceitar. As regras ficam em [app/pagamentos.py](app/pagamentos.py).

**Promoção (desligada):** se `TAXA_LANCAMENTO_ATE` tiver uma data, até ela a taxa é `TAXA_LANCAMENTO_PERCENTUAL`.
Como a taxa é congelada no pedido, quem pediu na promoção continua com ela depois da data. Para subir a taxa um
dia: mude os termos (`app/textos_legais.py`), suba `VERSAO_TERMOS` e avise os profissionais antes.

**Taxa mínima:** o intermediador cobra um valor fixo por pagamento (ex.: Pix), então a taxa nunca fica abaixo de
`TAXA_MINIMA` (padrão R$ 2,50) nem acima do preço. Ex.: serviço de R$ 40 com 3,5% → taxa de R$ 2,50.

**Repasse para a conta de recebimento:** o dinheiro não fica numa "carteira" do app. O profissional abre uma
**conta de recebimento** em nome dele no Asaas (subconta: `POST /me/conta-recebimento`, pedindo a senha). CPF ou
CNPJ, nascimento, renda e endereço vão **direto para o Asaas**; a API guarda só o número da conta, o `walletId`
e a situação da análise. Quando o serviço é concluído, a API transfere a parte dele (já sem a taxa) para essa
conta (`POST /transfers` com o `walletId`). Ele vê o saldo e manda para o banco pelo próprio Asaas.

Por que não o *split* do Asaas na hora do pagamento? O split paga o profissional assim que o cliente paga,
**antes** do serviço; a custódia do Asaas só segura quando quem cobra é a própria subconta, e por no máximo
45 dias. Repassar na conclusão protege o cliente em qualquer prazo (cancelamento, contestação).
Com o Asaas ligado, quem não tem conta de recebimento não aceita nem orça pedidos (o dinheiro não teria para
onde ir). No intermediador simulado a conta é opcional.

```mermaid
stateDiagram-v2
    [*] --> aguardando: cliente pede o link (depois do aceite)
    aguardando --> retido: aviso ASSINADO do intermediador
    aguardando --> cancelado: pedido cancelado antes de pagar
    retido --> liberado: pedido concluído (cliente ou prazo de 48h) + repasse à conta do profissional
    retido --> devolvido: pedido cancelado
```

- O **valor** é calculado no servidor; o app nunca diz quanto custa nem que "já pagou".
- Só o intermediador marca como pago, com um aviso (**webhook**) autenticado (simulado: HMAC-SHA256;
  Asaas: token no cabeçalho `asaas-access-token`). Token errado, valor diferente ou cobrança desconhecida:
  recusado. Aviso repetido: ignorado. Sem webhook (API no seu PC), `POST /pedidos/{id}/pagamento/verificar`
  faz a API **perguntar** ao intermediador.
- O **código de início só aparece depois do pagamento**: o prestador nunca vai até um serviço não pago.
- Ninguém "aperta liberar": o dinheiro segue o status do pedido, num único lugar (`sincronizar_pagamentos`).
- Dois intermediadores com os mesmos métodos: `ProvedorSimulado` (de mentira, para estudar e para os testes)
  e `ProvedorAsaas` (Pix, cartão e boleto na página do Asaas; repasse para a subconta do profissional).
  `PROVEDOR_PAGAMENTO` escolhe.
- O Asaas exige o **CPF** do cliente para cobrar: o app pede no primeiro pagamento, ele vai direto para o Asaas
  e a API guarda só o número do cliente lá (`asaas_cliente_id`).
- Repasse **recusado** pelo Asaas: o pagamento continua retido e a próxima sincronização tenta de novo.
  Repasse **sem resposta** (a conexão caiu no meio): fica "a conferir" e **não** é repetido sozinho, para
  ninguém receber duas vezes; a equipe confere no Asaas.

#### Ligar o Asaas (modo de testes)

1. Crie uma conta no **sandbox** do Asaas e gere a chave da API (Integrações).
2. Copie `.env.exemplo` para `.env` (o `.env` não vai para o Git) e preencha:
   `PROVEDOR_PAGAMENTO=asaas`, `ASAAS_AMBIENTE=sandbox` e `ASAAS_API_KEY=` com a sua chave.
3. Reinicie a API. Para "pagar" no sandbox, use o painel do Asaas (confirmar o recebimento da cobrança)
   ou os cartões de teste do Asaas; ao voltar ao app, ele confere o pagamento sozinho.
4. Webhook (opcional enquanto a API está só no seu PC): no painel do Asaas, aponte para
   `https://SEU-ENDERECO/pagamentos/webhook/asaas` e invente um token em `ASAAS_WEBHOOK_TOKEN`.
   Marque os eventos de cobrança (`PAYMENT_*`), de transferência (`TRANSFER_*`) e de situação da conta
   (`ACCOUNT_STATUS_*`).
5. Subcontas: a conta principal do Asaas precisa ser **pessoa jurídica (CNPJ)**. Em produção, o Asaas faz um
   período de avaliação (até 10 subcontas e R$ 2.000 em cobranças nos primeiros 60 dias).

### Início e conclusão justos para os dois lados

- **Código de início:** ao aceitar, a API sorteia um código de 4 dígitos (`secrets`) que **só o cliente vê**.
  O prestador digita esse código quando chega ao local (`POST /pedidos/{id}/iniciar`): é a prova de que
  ele esteve lá. Depois de 5 erros, o código é trocado (evita "chutar" as 10 mil combinações).
- **Ninguém conclui sozinho:** o prestador avisa que terminou; quem confirma é o cliente.
- **Prazo de 48 horas:** se o cliente não responder, o pedido é concluído automaticamente
  (o cliente não pode "segurar" o pagamento só sumindo). O relógio da API aplica o prazo de minuto em
  minuto e avisa os dois: o profissional, que o pagamento vai para a conta dele; o cliente, que pode avaliar.
- **Contestação com provas:** o cliente pode contestar (`POST /pedidos/{id}/contestar`, formulário
  multipart) com um motivo bem explicado (mínimo 30 caracteres) e **de 1 a 5 fotos** do problema. O
  pagamento fica retido e a disputa é analisada com as provas: horários de início e fim, motivo, fotos e chat.
  As fotos são **privadas** (pasta `privado/`, fora da pasta pública): só o cliente e o prestador do pedido
  as veem, por uma rota que exige login.
- **Os dois lados falam:** o prestador pode responder à contestação **uma vez**
  (`POST /pedidos/{id}/responder-contestacao`) com a sua versão (mínimo 30 caracteres) e até 5 fotos
  opcionais (ex.: o serviço pronto). O cliente recebe um aviso; depois disso a conversa segue no chat.
- **Sem acordo, a equipe decide:** um administrador vê tudo numa tela (`GET /admin/disputas/{id}`) e decide
  **liberar** (pedido concluído, dinheiro ao prestador) ou **devolver** (pedido cancelado, dinheiro ao cliente),
  sempre com uma justificativa que os dois leem no app. Fica registrado quem decidiu e quando, e ninguém
  julga a própria causa (um administrador que participa do pedido não pode decidir).

### Equipe (administradores)

Não existe rota para virar administrador: só por um comando rodado no servidor, por quem tem acesso a ele.
A pessoa precisa ter uma conta normal antes.

```powershell
python -m app.equipe promover email@exemplo.com
python -m app.equipe remover email@exemplo.com
python -m app.equipe listar
```

A equipe também dá o **selo de perfil verificado** (`PUT /admin/usuarios/{id}/verificacao`) depois de
conferir a identidade da pessoa por fora do app (o app não recebe nem guarda documentos). Ninguém
verifica o próprio perfil.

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
    USUARIO ||--o{ FAVORITO : salva
    USUARIO ||--o{ AREA_ATENDIMENTO : "atende em"
    USUARIO ||--o{ HORARIO_ATENDIMENTO : agenda
    USUARIO ||--o{ DIA_ATENDIMENTO : agenda
    USUARIO ||--o{ VISITA_PERFIL : "recebe (contagem por dia)"
    PEDIDO ||--o{ MENSAGEM : "conversa (texto ou foto)"
```

## Endpoints

| Método | Rota | Acesso | Descrição |
|---|---|---|---|
| POST | `/usuarios` | público | Cadastro (a cidade precisa existir no estado, pela lista do IBGE) |
| GET | `/cidades?uf=SP&q=` | público | Cidades de um estado (lista oficial do IBGE), com busca sem acento |
| GET | `/me/notificacoes` | logado | Avisos mais recentes (ou só os novos, com `?depois_de=`) |
| GET | `/me/notificacoes/nao-lidas` | logado | Quantos avisos não lidos (o número do sininho) |
| POST | `/me/notificacoes/lidas` | logado | Marca avisos como lidos (todos ou de um pedido) |
| PUT | `/me/aparelhos` | logado | Registra o celular para receber push |
| POST | `/me/aparelhos/remover` | logado | O celular para de receber push (ao sair da conta) |
| GET | `/prestadores/{id}` | público | Perfil completo: dados, foto, selo, onde atende, serviços com fotos e últimas avaliações (sem contato); `?contar=false` não conta visita |
| PUT | `/me/foto-perfil` | logado | Envia ou troca a foto de perfil, de cliente ou prestador (a antiga é apagada) |
| DELETE | `/me/foto-perfil` | logado | Remove a foto de perfil |
| GET | `/me/servicos` | logado | Os próprios serviços, inclusive os desativados |
| POST | `/auth/login` | público | Troca e-mail e senha por um access token (30 min) e um refresh token (30 dias) |
| POST | `/auth/refresh` | público | Troca um refresh token por um par novo (cada refresh token vale uma vez) |
| POST | `/auth/logout` | público | Cancela o refresh token do aparelho |
| POST | `/auth/esqueci-senha` | público | Manda um código de 6 números para o e-mail (resposta sempre igual) |
| POST | `/auth/redefinir-senha` | público | Troca a senha com o código; encerra as sessões e devolve tokens novos |
| GET | `/privacidade` | público | Dados coletados, finalidades e direitos (LGPD) |
| PATCH | `/me` | logado | Corrige os próprios dados (menos o e-mail) |
| POST | `/me/email/trocar` | logado | Pede a troca de e-mail: confere a senha e manda um código para o e-mail novo |
| POST | `/me/email/confirmar` | logado | Confere o código (do cadastro ou da troca); na troca, avisa o e-mail antigo |
| POST | `/me/email/reenviar-confirmacao` | logado | Manda outro código de confirmação do cadastro |
| GET | `/me/exportar` | logado | Exporta todos os próprios dados em JSON |
| POST | `/me/excluir-conta` | logado | Exclui a conta (anonimiza), confirmando a senha |
| GET | `/auth/me` | logado | Dados de quem está logado |
| POST | `/auth/trocar-senha` | logado | Troca a senha (pede a atual) e encerra as sessões dos outros aparelhos |
| GET | `/categorias` | público | Lista as categorias |
| POST | `/categorias` | logado | Cria uma categoria (se já existir uma parecida, ignorando acentos e maiúsculas, devolve a existente) |
| GET | `/servicos` | público | Busca serviços (filtros: `q` = nome do profissional ou serviço, sem acento; `categoria_id`, `cidade`, `uf`, `regiao`, `preco_min`, `preco_max`, `nota_minima`, `verificados`; perto de mim: `perto_lat` + `perto_lon` + `raio_km`; `ordenar` (inclusive `mais_perto`); `pagina` e `limite`) |
| GET | `/me/favoritos` | logado | Profissionais salvos |
| PUT | `/me/favoritos/{prestador_id}` | logado | Salva um profissional nos favoritos |
| DELETE | `/me/favoritos/{prestador_id}` | logado | Tira dos favoritos |
| GET | `/me/area-atendimento` | logado | Cidades extras e bairros onde atendo |
| PUT | `/me/area-atendimento` | logado | Define as cidades (até 10, lista do IBGE) e os bairros |
| GET | `/me/localizacao` | logado | Minha localização aproximada (busca por distância) |
| PUT | `/me/localizacao` | logado | Ativa ou atualiza: guardada arredondada a ~1 km |
| DELETE | `/me/localizacao` | logado | Desativa e apaga a localização |
| GET | `/me/agenda` | logado | Meus dias marcados (de hoje em diante), cada um com o seu horário, e o horário padrão |
| PUT | `/me/agenda` | logado | Define o horário padrão e os dias marcados (cada dia com início, fim e pausa em minutos), até 92 dias à frente |
| GET | `/prestadores/{id}/horarios-livres` | público | Horários livres ("08:30"...) nos próximos 60 dias. Com `?servico_id=`, só onde aquele serviço cabe inteiro. Sem agenda montada, nenhum horário |
| GET | `/me/painel` | logado | Painel do profissional: ganhos, a receber, pedidos, nota e visitas |
| GET | `/me/ganhos` | logado | A receber, recebido no mês, últimos 6 meses, cada serviço pago e a situação da conta de recebimento |
| POST | `/me/conta-recebimento` | logado | Abre a conta de recebimento (subconta no Asaas), confirmando a senha |
| GET | `/timeline` | público | Serviços com fotos de trabalhos mais recentes (filtro `cidade`, paginação `pagina`/`limite`) |
| GET | `/servicos/{id}` | público | Detalhes de um serviço, com fotos |
| POST | `/servicos` | logado | Cadastra um serviço (quem cadastra passa a ter vitrine) |
| PATCH | `/servicos/{id}` | dono do serviço | Edita o serviço (preço, título...) ou desativa com `{"ativo": false}` |
| POST | `/servicos/{id}/fotos` | dono do serviço | Envia uma foto de trabalho feito |
| DELETE | `/servicos/{id}/fotos/{foto_id}` | dono do serviço | Apaga uma foto de trabalho |
| DELETE | `/servicos/{id}` | dono do serviço | Exclui o anúncio (recusa se houver pedido em aberto; com pedidos antigos, some de tudo mas os pedidos guardam o título) |
| POST | `/pedidos` | logado | Faz um pedido (vira o cliente dele; não vale o próprio serviço) |
| GET | `/pedidos` | logado | Lista os pedidos feitos (cliente) ou recebidos (prestador) |
| GET | `/pedidos/{id}` | participantes | Detalhes de um pedido |
| PATCH | `/pedidos/{id}/status` | participantes | Aceitar, recusar, cancelar, "terminei" e confirmar a conclusão |
| POST | `/pedidos/{id}/arquivar` | participantes | Arquivar (no app, deslizando o cartão): pedido terminado vai para o Histórico de quem tirou (14 dias no app; o registro fica guardado) |
| POST | `/pedidos/{id}/desarquivar` | participantes | Devolve o pedido do Histórico para a lista |
| DELETE | `/pedidos/{id}/historico` | participantes | "Excluir" no Histórico: some do app de quem excluiu na hora, sem esperar os 14 dias (o registro fica guardado) |
| GET | `/pedidos?historico=true` | logado | O Histórico: pedidos tirados da lista nos últimos 14 dias |
| POST | `/pedidos/{id}/iniciar` | prestador do pedido | Inicia o serviço com o código que o cliente passa pessoalmente |
| POST | `/pedidos/{id}/contestar` | cliente do pedido | Contesta o "terminei" com motivo detalhado e 1 a 5 fotos (pagamento fica retido) |
| POST | `/pedidos/{id}/responder-contestacao` | prestador do pedido | Responde uma vez à contestação com texto e até 5 fotos |
| GET | `/pedidos/{id}/contestacao/fotos/{foto_id}` | cliente ou prestador do pedido | Uma foto da contestação (privada) |
| POST | `/pedidos/{id}/orcamento` | prestador do pedido | Manda o orçamento (valor e o que está incluído) num pedido pendente |
| POST | `/pedidos/{id}/orcamento/responder` | cliente do pedido | Aceita (o pedido é aceito com o novo valor) ou recusa o orçamento |
| POST | `/pedidos/{id}/horario` | prestador do pedido | Propõe outro dia/hora e a duração (pedido pendente ou aceito) |
| POST | `/pedidos/{id}/horario/responder` | cliente do pedido | Aceita (o pedido passa a valer nesse horário) ou recusa a proposta |
| POST | `/pedidos/{id}/estender` | prestador do pedido | O trabalho vai levar mais tempo: ocupa mais da agenda e avisa o cliente |
| POST | `/pedidos/{id}/pagamento` | cliente do pedido | Cria a cobrança (pedido aceito) e devolve o link de pagamento |
| GET | `/pagamentos/taxa` | público | Taxa atual do Home In Work e o mínimo em reais (no lançamento, também `lancamento_ate` e `percentual_depois`) |
| POST | `/pagamentos/webhook/{provedor}` | intermediador | Aviso assinado de pagamento aprovado |
| POST | `/pedidos/{id}/avaliacao` | cliente do pedido | Avalia um pedido concluído (nota, comentário e pontos fortes) |
| GET | `/prestadores/{id}/avaliacoes` | público | Média, pontos fortes mais citados e lista de avaliações (com as respostas) |
| POST | `/avaliacoes/{id}/resposta` | profissional avaliado | Resposta pública à avaliação, uma vez só |
| GET | `/pedidos/{id}/mensagens` | participantes | Conversa do pedido (`?depois_de=` traz só as novas) |
| POST | `/pedidos/{id}/mensagens` | participantes | Envia mensagem (fechado em pedido recusado ou cancelado) |
| POST | `/pedidos/{id}/mensagens/foto` | participantes | Envia uma foto no chat, com legenda opcional |
| GET | `/pedidos/{id}/mensagens/{mensagem_id}/foto` | participantes | Uma foto do chat (privada) |
| POST | `/pedidos/{id}/mensagens/lidas` | participantes | Marca como lidas as mensagens da outra pessoa |
| GET | `/me/mensagens-nao-lidas` | logado | Total de mensagens não lidas e quantas em cada pedido |
| POST | `/usuarios/{id}/denunciar` | logado | Denuncia alguém à equipe (motivo da lista + descrição; pedido opcional) |
| GET | `/me/bloqueios` | logado | Quem eu bloqueei |
| PUT | `/me/bloqueios/{usuario_id}` | logado | Bloqueia: sem pedidos novos, sem aceitar pedido antigo e sem mensagens, nos dois sentidos |
| DELETE | `/me/bloqueios/{usuario_id}` | logado | Desfaz o meu bloqueio |
| GET | `/admin/denuncias?abertas=true` | equipe | Denúncias (abertas primeiro), com quantas a pessoa já recebeu |
| POST | `/admin/denuncias/{id}/analisar` | equipe (que não está envolvida) | Registra o que a equipe fez |
| GET | `/admin/disputas` | equipe | Fila de disputas, as mais antigas primeiro |
| GET | `/admin/disputas/{id}` | equipe | Tudo para julgar: pedido, linha do tempo, fotos dos dois lados e chat |
| GET | `/admin/disputas/{id}/fotos/{foto_id}` | equipe | Uma foto-prova da disputa |
| GET | `/admin/disputas/{id}/mensagens/{mensagem_id}/foto` | equipe | Uma foto do chat do pedido em disputa |
| POST | `/admin/disputas/{id}/decidir` | equipe (que não participa do pedido) | Decide `liberar` ou `devolver`, com justificativa |
| PUT | `/admin/usuarios/{id}/verificacao` | equipe (não a si mesmo) | Dá ou tira o selo de perfil verificado |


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

Em desenvolvimento, os e-mails (ex.: código de "esqueci minha senha") aparecem no **terminal** do uvicorn.
Para mandar de verdade, use `EMAIL_MODO=smtp` com os dados SMTP do seu serviço de envio (Brevo, Amazon SES,
Resend...): `SMTP_HOST`, `SMTP_PORTA` (587 ou 465), `SMTP_USUARIO`, `SMTP_SENHA` e `EMAIL_REMETENTE`
(de um domínio verificado no serviço, senão cai no spam). A conexão é sempre criptografada.

As configurações podem ficar num arquivo **`.env`** na pasta da API (veja `.env.exemplo`); ele fica só no seu
computador. Uma variável definida no sistema vale mais que a do arquivo.

**Em produção**, defina `AMBIENTE=producao` e as variáveis `SECRET_KEY` (32+ caracteres aleatórios),
`PROVEDOR_PAGAMENTO` (com Asaas: `ASAAS_API_KEY`, `ASAAS_AMBIENTE=producao` e `ASAAS_WEBHOOK_TOKEN`),
`EMAIL_MODO` (com `smtp`: os dados do SMTP), `LIMITE_ARMAZEM=banco` (o padrão) e `PROXIES_CONFIAVEIS` (IPs do seu proxy, ou `nenhum`). Se alguma ainda estiver com o valor de exemplo, a API **não inicia** e diz o que falta.
Opcional: `URL_PUBLICA_API` (endereço público fixo usado nos links que a API monta).
Relógio da API (lembretes de horário e de avaliar, prazo de confirmação): ligado por padrão (`LEMBRETES_ATIVOS=0` desliga; `LEMBRETES_INTERVALO_SEGUNDOS`, padrão 60, é de quanto em quanto tempo a API confere). Com mais de um servidor rodando, não há aviso repetido: cada lembrete é marcado no pedido antes de sair.

Abra **http://127.0.0.1:8000/docs** para testar todos os endpoints pelo navegador.
Para as rotas protegidas, clique em **Authorize** e entre com um usuário do `seed.py`.

**No servidor**, o comando é um só: `python -m app.servidor`. Ele confere a configuração, roda as migrations e
liga a API em vários processos (`PORT` e `WEB_CONCURRENCY`). O `Dockerfile` e o `Procfile` já chamam esse comando, e
`GET /saude` diz se a API e o banco estão no ar. Veja [como colocar no ar](docs/colocar-no-ar.md).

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

No servidor, use o PostgreSQL: defina a variável de ambiente `DATABASE_URL` com o endereço dele (veja [como colocar no ar](docs/colocar-no-ar.md)).

## Backup

```powershell
python -m app.backup              # cria backups/homeinwork-AAAA-MM-DD_HHMMSS.zip
python -m app.backup --manter 30  # quantas cópias guardar (padrão: 14, apaga as mais velhas)
```

O .zip tem o banco (copiado com segurança mesmo com a API rodando) e as fotos (das pastas `uploads/` e `privado/`, ou baixadas da nuvem com `ARMAZEM_FOTOS=s3`).
Ele tem **todos os dados pessoais**: guarde num lugar só seu, nunca em pasta pública ou no Git
(a pasta `backups/` já está no `.gitignore`). Para rodar todo dia, use o Agendador de Tarefas do
Windows (instruções em [app/backup.py](app/backup.py)). No PostgreSQL, o mesmo comando usa o `pg_dump`.

## Testes

```powershell
pip install -r requirements-dev.txt
pytest -v
```

Cada teste roda com um banco novo em memória, isolado dos outros e do banco de desenvolvimento.
Os testes também conferem se as migrations estão em dia com os models.

**No PostgreSQL (o banco do servidor):** com um PostgreSQL rodando, crie um banco só para os testes (o nome
precisa ter "teste": cada teste apaga as tabelas dele) e aponte para ele:

```powershell
$env:TESTE_DATABASE_URL = "postgresql://usuario:senha@localhost:5432/homeinwork_teste"
pytest -q
```

**No GitHub (CI):** a cada push na `main` (e em todo pull request), o GitHub Actions instala a API num
Linux limpo e roda todos os testes duas vezes, no SQLite e num PostgreSQL 16 (`.github/workflows/testes.yml`).
O resultado aparece na aba **Actions** e no selo "CI" do topo deste README: ✅ passou, ❌ algo quebrou.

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
  arquivos.py       -> envio e remoção de imagens (confere e limpa cada foto com o Pillow)
  protecao.py       -> IP real atrás do proxy, limite de tamanho e cabeçalhos de segurança
  senhas.py         -> regras de senha (tamanho e lista das mais comuns)
  routers/privacidade.py -> direitos do titular (LGPD)
  registro_acesso.py -> registro de acessos e limpeza (Marco Civil)
  limite.py         -> limite de tentativas (login, cadastro, senha, denúncias)
  email.py          -> envio de e-mails (terminal no desenvolvimento, SMTP de verdade)
  agenda.py         -> horários livres da agenda (sem choque com outros pedidos)
  cidades.py        -> cidades do IBGE e filtro "mora ou atende nesta cidade"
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
- [x] Refresh token (manter o usuário logado no app por semanas)
- [x] LGPD (parte 1): perfil público sem contato, registro de consentimento, corrigir, exportar e excluir conta
- [x] Perfil completo do prestador, foto de perfil e gestão dos próprios serviços e fotos
- [x] Contestação com provas dos dois lados e decisão da equipe quando não há acordo
- [x] Denunciar e bloquear usuários
- [x] Testes automáticos no GitHub (CI) a cada push
- [x] Limite de tentativas, esqueci minha senha e trava de produção
- [x] Paginação, filtros e ordens na busca; favoritos
- [x] Busca por nome do profissional e por região do Brasil
- [x] Região de atendimento (cidades e bairros)
- [x] Orçamento e agenda do profissional
- [x] Painel do profissional, resposta às avaliações e fotos no chat
- [x] Selo de perfil verificado

**Conformidade legal (prioridade):**

- [x] Registro de acessos (IP + data/hora) guardado por 6 meses, com limpeza automática — Marco Civil da Internet, art. 15
- [ ] Perfil de administrador + denúncia e remoção de avaliações e fotos — Marco Civil, art. 19
- [x] Limite de tentativas de login (e de cadastro, senha e denúncias)
- [ ] LGPD (parte 2): limpeza automática de dados antigos
- [ ] Cancelamento revisado (direito de arrependimento) e resumo do pedido — CDC, art. 49
- [ ] Canal de atendimento e dados da empresa (razão social, CNPJ) — Decreto nº 7.962/2013
- [ ] Categorias de profissões regulamentadas (ex.: gás) com comprovação de habilitação

**Pensando no app de celular:**

- [ ] Fotos de celular: suporte a HEIC e compressão automática
- [x] Paginação das listas (rolagem infinita)
- [x] Busca por distância (perto de mim, até X km), com localização aproximada (~1 km) que o profissional liga e desliga
- [x] PostgreSQL (testado no CI)
- [x] Fotos na nuvem (S3 / Cloudflare R2), com as mesmas regras de acesso
- [ ] Deploy em nuvem com HTTPS (API acessível pelo celular)
- [x] App mobile (React Native com Expo), com modo escuro e rótulos para leitor de tela — Lei nº 13.146/2015
- [x] Notificações push (novo pedido, pedido aceito...)
- [ ] Pagamentos via intermediador, sem guardar dados de cartão (PCI-DSS)

**Cuidados de produto (sem código):** evitar regras que gerem vínculo empregatício (punição por
recusa, metas obrigatórias), plano de resposta a incidentes de segurança (comunicação à ANPD) e
Termos de Uso / Política de Privacidade revisados juridicamente.
