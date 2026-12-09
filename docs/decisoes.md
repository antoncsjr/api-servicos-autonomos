# Decisões importantes

Este arquivo guarda **o que foi decidido e por quê**. O código mostra o "como", mas o motivo de uma escolha
se perde com o tempo, e sem ele alguém pode "consertar" uma decisão que foi tomada de propósito.

Cada decisão tem três partes: **o que** foi decidido, **por que**, e **o que isso implica**.

Antes de mudar uma decisão daqui, leia o motivo. Se mudar, atualize este arquivo.

---

## Dinheiro

### 1. Repasse na conclusão, sem carteira e sem split

**O que:** o cliente paga para a conta principal do Home In Work no Asaas, o dinheiro fica retido e, quando o
pedido é concluído, a API transfere a parte do profissional para a conta de recebimento dele (uma subconta no
Asaas, no nome dele). O app não tem carteira, saque nem chave Pix.

**Por que:**
- O "split" do Asaas paga o profissional assim que o pagamento é confirmado, **antes** do serviço. Isso acaba com a
  proteção do cliente.
- A conta de garantia (escrow) do Asaas só retém o dinheiro se a cobrança for emitida pela subconta do
  profissional, e no máximo por 45 dias.
- Uma carteira com saque faria o Home In Work guardar dinheiro e chaves Pix de terceiros, com mais risco e mais
  responsabilidade.

**Implica:** a conta principal no Asaas precisa ser **CNPJ** para criar subcontas. É preciso ligar os webhooks
`TRANSFER_*` e `ACCOUNT_STATUS_*`. Um repasse sem resposta fica como `verificar` e precisa de conferência da equipe.

### 2. O dinheiro segue o status do pedido

**O que:** nenhum botão mexe no dinheiro. Uma função só (`sincronizar_pagamentos`) olha o status do pedido e libera,
devolve, anula ou tenta o repasse de novo.

**Por que:** há vários caminhos que terminam um pedido (cliente confirma, prazo de 48 horas, profissional devolve,
equipe decide). Com a regra espalhada, um dia um caminho esqueceria do dinheiro.

**Implica:** qualquer jeito novo de concluir ou cancelar um pedido só precisa mudar o status.

### 3. O app nunca diz "paguei"

**O que:** o pagamento só vira `retido` com um aviso **assinado** do intermediador (webhook), ou quando a API
pergunta ao próprio intermediador. O cliente paga na página do Asaas, nunca dentro do app.

**Por que:** se o app pudesse avisar "paguei", qualquer pessoa conseguiria liberar um serviço sem pagar. E sem
cartão nem Pix passando pelo app, o Home In Work não precisa guardar dados de pagamento.

---

## Pedido

### 4. Código de início, confirmação do cliente e prazo de 48 horas

**O que:** o profissional só começa digitando o código que está no app do cliente. Ao terminar, ele diz
"terminei", e quem conclui é o cliente. Sem resposta em 48 horas, o pedido conclui sozinho. Para contestar, o
cliente precisa explicar o motivo.

**Por que:** é justo para os dois lados. O código prova que o profissional foi até lá. O cliente não consegue
"sumir" para não pagar, e o profissional não consegue receber sem o serviço feito.

### 5. A regra do pedido é uma tabela

**O que:** `app/regras_pedido.py` tem uma tabela "do status X, quem pode ir para o status Y", em Python puro.

**Por que:** fica fácil de ler, de testar e de mudar. Mudar uma regra do negócio é mudar uma linha da tabela, não
caçar `if` pelo código.

### 6. Conta única, sem "tipo de usuário"

**O que:** a mesma conta contrata e oferece serviços. "Cliente" e "profissional" são papéis **em cada pedido**.

**Por que:** um eletricista também contrata uma diarista. Duas contas para a mesma pessoa confundiriam o login,
as avaliações e a privacidade.

---

## Privacidade e segurança

### 7. Excluir a conta é anonimizar

**O que:** ao excluir a conta, a API apaga nome, e-mail, telefone, fotos, endereços e o texto das mensagens, mas
mantém a linha da pessoa como "Usuário removido".

**Por que:** pedidos e avaliações também pertencem à **outra** pessoa (o histórico do profissional não pode sumir).
Dado anonimizado deixa de ser dado pessoal (LGPD, art. 12). Pagamentos ficam pelo prazo fiscal e denúncias ficam
para a segurança de outras pessoas (legítimo interesse).

**Implica:** não dá para excluir com pedido em aberto ou com dinheiro a caminho da conta de recebimento.

### 8. Exclusão pela web com link no e-mail, sem senha

**O que:** a página `/conta/excluir` manda um link para o e-mail da conta, e só exclui depois do clique no botão.

**Por que:**
- A Google Play exige que dê para pedir a exclusão sem o app.
- Página na web pedindo senha é o que golpistas imitam.
- Quem manda no e-mail já conseguiria trocar a senha pelo "esqueci a senha", então a segurança é a mesma.
- Abrir o link não exclui, porque programas de e-mail abrem links sozinhos.

### 9. O selo de verificado é dado pela equipe, e o app não guarda documentos

**O que:** a equipe confere a identidade do profissional por fora do app (por exemplo, documento com foto numa
chamada de vídeo) e marca o selo.

**Por que:** guardar RG e CPF de todo mundo seria um alvo enorme num vazamento (LGPD, art. 6º, III: guardar só o
necessário). O CPF que o pagamento exige vai direto para o Asaas.

### 10. Dois tokens, e o de renovação no cofre do celular

**O que:** um token de acesso de 30 minutos (na memória) e um de renovação de 30 dias (no SecureStore). Cada
renovação troca o token de renovação, e um token antigo que aparece de novo é tratado como roubo.

**Por que:** o token que vai em toda requisição vale pouco tempo. O que vale muito fica guardado no lugar mais
seguro do celular.

### 11. Avisos no celular sem dados sensíveis

**O que:** o push nunca leva endereço, telefone, valores ou o texto do chat. O detalhe fica dentro do app.

**Por que:** o push passa pelos servidores da Expo, da Apple e do Google, e aparece na tela bloqueada.

### 12. Localização arredondada a cerca de 1 km

**O que:** a busca "perto de mim" é opcional. O profissional que liga a opção tem a posição guardada arredondada,
e o cliente vê só "a 3 km". A posição de quem busca não é guardada.

**Por que:** a busca por distância funciona com 1 km de precisão, e o endereço exato de alguém é perigoso.

### 13. Páginas públicas sem JavaScript

**O que:** o perfil compartilhado, os termos e a exclusão de conta são HTML simples, com tudo o que a pessoa
digitou escapado e um cabeçalho (`Content-Security-Policy`) que proíbe scripts.

**Por que:** são as páginas que qualquer um abre sem login. Sem script, um nome malicioso como `<script>` vira texto,
e mesmo um escape esquecido não roda nada (proteção contra XSS).

### 14. Limite de tentativas guardado no banco

**O que:** a contagem de senha errada, cadastros, denúncias e mensagens à equipe fica numa tabela do banco.

**Por que:** no servidor a API roda em vários processos ao mesmo tempo. Com a contagem na memória, cada processo
contaria separado (um robô ganharia 5 chutes de senha por processo), e reiniciar a API zeraria tudo.

### 15. Denúncia anônima, e guardada após a exclusão

**O que:** a pessoa denunciada nunca sabe quem denunciou, e a denúncia continua guardada mesmo se uma das contas
for excluída.

**Por que:** sem anonimato, ninguém denuncia por medo. Apagar a denúncia junto com a conta deixaria alguém
problemático "limpar a ficha" criando uma conta nova.

---

## Conteúdo

### 16. Termos e privacidade num lugar só

**O que:** os textos ficam em `app/textos_legais.py`. O app busca em `GET /privacidade` e as páginas `/termos` e
`/politica-de-privacidade` usam o mesmo texto.

**Por que:** com duas cópias, um dia a taxa mudaria numa e não na outra. Mudou o texto? Suba
`config.VERSAO_TERMOS` para avisar as pessoas.

### 17. Cidades da lista oficial do IBGE

**O que:** cidade e estado só são aceitos se existirem na lista do IBGE (`app/dados/municipios_ibge.json`).

**Por que:** "Recife", "recife" e "Recife PE" seriam três cidades diferentes na busca. Com a lista oficial, a busca
por região funciona.

---

## Banco de dados

### 18. SQLite no computador, PostgreSQL no servidor

**O que:** no desenvolvimento e nos testes, o banco é o SQLite (um arquivo, nada para instalar). No servidor, o
PostgreSQL, escolhido só pela variável `DATABASE_URL`. A busca sem acento e a distância são funções escritas duas
vezes: em Python para o SQLite e em SQL puro para o PostgreSQL (`app/funcoes_sql.py`), sem extensões.

**Por que:** o SQLite deixa qualquer pessoa rodar o projeto em um minuto, mas não aguenta vários processos
gravando ao mesmo tempo. Sem depender de extensão (como `unaccent`), o banco funciona em qualquer hospedagem.

**Implica:** o que funciona num banco pode falhar no outro (tipos enum, booleanos, funções). Por isso o CI roda
todos os testes nos dois, e um teste confere que as funções dão o mesmo resultado no Python e no SQL.

### 19. Fotos na nuvem, mas sempre entregues pela API

**O que:** no servidor, as fotos ficam num balde S3 **privado** (`app/armazem.py`). Quem entrega a foto é sempre a
API, pelo mesmo endereço de antes (`/uploads/...` para as públicas e as rotas com login para as privadas).

**Por que:**
- O disco de muitas hospedagens é apagado a cada atualização, e com vários servidores cada um teria fotos diferentes.
- Com um balde público, bastaria descobrir o nome de uma foto privada para ver a casa de alguém. Com a API no meio,
  as regras de acesso continuam num lugar só, e trocar de nuvem não muda nada no app nem no banco.

**Implica:** a foto passa pela API, que gasta um pouco de banda. As fotos públicas saem com cache de 1 ano
(`immutable`), então o celular só baixa uma vez. Se um dia o tráfego crescer, dá para pôr uma CDN na frente das
públicas.
