# Como colocar o Home In Work no ar

Este guia é a lista do que falta para sair do "roda no meu computador" para o "qualquer pessoa instala da loja".
Ele está em ordem: cada parte depende das anteriores.

Os preços, o comparativo de servidores e a conferência das regras das lojas estão em
[custos e lojas](custos-e-lojas.md).

Legenda: ✅ já está pronto no código · 🔧 falta fazer no código · 👤 depende de você (conta, contrato ou decisão)

---

## 1. Contas e decisões (👤)

- [ ] **CNPJ** para a conta principal no Asaas (sem CNPJ o Asaas não cria as subcontas dos profissionais).
- [ ] **Conta no Asaas** de produção, com a chave de API.
- [ ] **Domínio**, por exemplo `homeinwork.com.br`. A API fica em `api.homeinwork.com.br`.
- [ ] **Onde hospedar a API**: uma plataforma (Railway, Render, Fly.io) ou um servidor próprio (VPS).
- [ ] **Serviço de e-mail** (Brevo, Amazon SES...), com o domínio configurado (SPF, DKIM e DMARC) para os e-mails não
      caírem no spam.
- [ ] **Contas de desenvolvedor**: Apple (anual) e Google Play (taxa única), e uma conta na Expo.
- [ ] **Identificador do app**, por exemplo `br.com.homeinwork.app`. Não muda depois de publicado.
- [ ] **Revisão jurídica** dos Termos e da Política de Privacidade (`app/textos_legais.py`) e um e-mail real para o
      encarregado de dados (`CONTATO_ENCARREGADO`).

## 2. Preparar a API para o servidor

- ✅ **Trava de produção**: com `AMBIENTE=producao`, a API **se recusa a ligar** se alguma configuração perigosa
  ficou com o valor de teste, e diz o que falta (`problemas_de_producao` em `app/config.py`).
- ✅ **Limite de tentativas no banco**, que funciona com vários processos.
- ✅ **Relógio de fundo seguro com vários processos**: cada lembrete é "marcado" no banco antes de sair, então dois
  processos não mandam o mesmo aviso duas vezes.
- ✅ **PostgreSQL**. No computador o banco continua sendo o SQLite; no servidor, basta pôr o endereço do PostgreSQL
  em `DATABASE_URL` (pode ser no formato `postgres://...` que a hospedagem dá: a API acrescenta o driver sozinha).
  - As migrações rodam do zero no PostgreSQL, e voltam (downgrade) e refazem sem erro.
  - A busca sem acento e a "perto de mim" usam funções SQL criadas pela migração (`app/funcoes_sql.py`), sem
    precisar de extensão. Um teste confere que elas dão o mesmo resultado que a versão em Python.
  - O GitHub Actions roda todos os testes duas vezes: no SQLite e num PostgreSQL 16.
  - `python -m app.backup` usa o `pg_dump` (precisa do cliente do PostgreSQL no servidor). Muitas plataformas
    também fazem backup automático do banco: vale ligar os dois.
  - Para rodar os testes no PostgreSQL no seu computador, veja "Testes" no README.
- ✅ **Fotos fora do disco do servidor**. Com `ARMAZEM_FOTOS=s3`, as fotos vão para um armazenamento na nuvem
  (Cloudflare R2, Amazon S3...) em vez das pastas `uploads/` e `privado/`. Muitas plataformas apagam o disco a cada
  atualização, e sem isso as fotos sumiriam. Para fazer:
  - criar um balde (bucket) **privado**. As fotos privadas mostram a casa das pessoas, e quem decide quem vê é a API;
  - criar uma chave de acesso com permissão **só para esse balde**;
  - preencher `S3_BALDE`, `S3_ENDERECO`, `S3_REGIAO`, `S3_CHAVE_ID` e `S3_CHAVE_SECRETA` (veja a tabela abaixo);
  - o Cloudflare R2 não cobra pela saída de dados e tem 10 GB grátis por mês: um bom começo.
  - Num servidor com disco permanente (VPS), `ARMAZEM_FOTOS=pasta` também serve.
- ✅ **Arquivo de execução do servidor**: `python -m app.servidor` (`app/servidor.py`). Ele confere a configuração,
  atualiza o banco (uma vez só, antes de ligar) e liga a API em vários processos, na porta `PORT`, com
  `WEB_CONCURRENCY` processos (padrão 2). A hospedagem acha o comando sozinha:
  - **`Dockerfile`**: Railway, Render, Fly.io ou servidor próprio. A API roda sem ser administradora da caixa, e a
    imagem já vem com o `pg_dump` do backup. O `.dockerignore` impede que `.env`, bancos e fotos entrem na imagem.
  - **`Procfile`**: para quem roda Python direto (`web: python -m app.servidor`).
  - O GitHub Actions monta a imagem a cada push, liga a API dentro dela e confere `/saude`.
- ✅ **`GET /saude`**: responde `{"status": "ok"}` (ou 503 se o banco cair). É o que a hospedagem consulta para
  saber se a versão nova ligou, e o que o monitor de "fora do ar" deve chamar. Não entra no registro de acessos.
- ✅ **Faxina automática**: os registros de acesso com mais de 6 meses são apagados pelo relógio da própria API.
  Não precisa de agendador (cron) no servidor.

## 3. Variáveis de ambiente no servidor

Nunca no Git: elas ficam no painel de "variáveis secretas" da plataforma.

| Variável | Valor no ar | Para quê |
|---|---|---|
| `AMBIENTE` | `producao` | Liga a trava de produção e o HSTS |
| `SECRET_KEY` | 64 caracteres aleatórios | Assina os tokens. Quem souber, entra em qualquer conta |
| `DATABASE_URL` | endereço do PostgreSQL | O banco de dados |
| `URL_PUBLICA_API` | `https://api.homeinwork.com.br/` | Os links que a API monta (perfil, exclusão de conta) |
| `PROXIES_CONFIAVEIS` | IPs do proxy da plataforma, ou `nenhum` | IP real do cliente (registro do Marco Civil) |
| `PROVEDOR_PAGAMENTO` | `asaas` | Pagamento de verdade |
| `ASAAS_API_KEY` | a chave de produção | Falar com o Asaas |
| `ASAAS_AMBIENTE` | `producao` | Sai do sandbox |
| `ASAAS_WEBHOOK_TOKEN` | 32+ caracteres aleatórios | Prova que o aviso veio mesmo do Asaas |
| `EMAIL_MODO` | `smtp` | E-mail de verdade |
| `SMTP_HOST`, `SMTP_PORTA`, `SMTP_USUARIO`, `SMTP_SENHA`, `EMAIL_REMETENTE` | os do serviço de e-mail | Envio |
| `EXPO_ACCESS_TOKEN` | token da conta Expo (opcional) | Push com mais segurança |
| `CONTATO_ENCARREGADO` | e-mail real | Aparece na Política de Privacidade |
| `ARMAZEM_FOTOS` | `s3` (ou `pasta` com disco permanente) | Onde as fotos ficam |
| `S3_BALDE` | nome do balde privado | As fotos |
| `S3_ENDERECO` | R2: `https://<conta>.r2.cloudflarestorage.com`; Amazon: vazio | Qual nuvem |
| `S3_REGIAO` | R2: `auto`; Amazon: ex. `sa-east-1` | Região do balde |
| `S3_CHAVE_ID`, `S3_CHAVE_SECRETA` | chave com acesso só ao balde | Gravar e ler as fotos |

Para gerar um valor aleatório:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

## 4. Ligar o Asaas

- [ ] No painel do Asaas, cadastrar o webhook para `https://api.homeinwork.com.br/pagamentos/webhook/asaas`, com o
      mesmo `ASAAS_WEBHOOK_TOKEN` (o Asaas manda no cabeçalho `asaas-access-token`).
- [ ] Ligar os eventos de cobrança (`PAYMENT_*`), de transferência (`TRANSFER_*`) e de situação da conta
      (`ACCOUNT_STATUS_*`).
- [ ] **Teste completo no sandbox antes**: cobrança, pagamento confirmado, repasse ao profissional e devolução.
- 🔧 Tela da equipe para os repasses com status `verificar` (hoje só dá para ver no banco).

## 5. O app para as lojas

- [ ] Pôr o identificador em `app.json` (`ios.bundleIdentifier` e `android.package`).
- [ ] Trocar os `TROCAR-PELO-ENDERECO...` do `eas.json` pelo endereço `https://` da API.
- [ ] Atualizar o Expo para a última versão do SDK 58 (`npx expo install --check`).
- [ ] Gerar as versões com o EAS (`npx eas-cli build`) e testar no celular, **principalmente o push**, que não funciona
      no Expo Go.
- [ ] Cadastrar nas lojas com os links da API:
  - Política de privacidade: `https://api.homeinwork.com.br/politica-de-privacidade`
  - Termos de uso: `https://api.homeinwork.com.br/termos`
  - Exclusão de conta (Google Play): `https://api.homeinwork.com.br/conta/excluir`
- [ ] Preencher a "segurança dos dados" da Google Play e a "privacidade do app" da Apple com o que está em
      `GET /privacidade`.

## 6. Depois que estiver no ar

- [ ] **Backup automático diário**, e um teste de restaurar o backup (backup que nunca foi restaurado não é backup).
- [ ] **Monitoramento de erros** (Sentry ou parecido), para saber de um erro antes do usuário reclamar.
- [ ] **Aviso de "fora do ar"** (UptimeRobot ou parecido), que chama `GET /saude` a cada poucos minutos.
- [ ] **Deploy automático**: push na `main` → GitHub Actions roda os testes → só se passarem, o servidor atualiza.
- [ ] Promover a primeira pessoa da equipe: `python -m app.equipe promover <e-mail>`, rodado no servidor.
