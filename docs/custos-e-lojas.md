# Custos para lançar e o que falta para as lojas

Levantamento feito em **09/12/2026**. Preços de serviços mudam com frequência e várias fontes discordaram entre si:
**confira o valor na página de cada serviço antes de contratar.** Os links estão no fim.

Os valores em dólar são convertidos **só como exemplo** a US$ 1 = R$ 5,50, mais 3,5% de IOF (a alíquota de 2026
para compras internacionais no cartão). Troque pela cotação do dia.

---

## 1. Resumo: quanto custa começar

| | Quando paga | Valor | Em reais (exemplo) |
|---|---|---|---|
| Google Play (conta de desenvolvedor) | uma vez só | US$ 25 | ~R$ 142 |
| Apple Developer Program | todo ano | US$ 99 | ~R$ 564/ano |
| Domínio `homeinwork.com.br` (Registro.br) | todo ano | R$ 40 | R$ 40/ano |
| **Total de entrada (lojas + domínio)** | | | **~R$ 746** |
| Hospedagem da API e do banco (Railway, recomendado) | todo mês | US$ 5 a 15 | ~R$ 28 a 85/mês |
| Fotos (Cloudflare R2), e-mail (Brevo), push (Expo), builds (EAS) | todo mês | grátis no piloto | R$ 0 |
| **Total mensal de tecnologia no piloto** | | | **~R$ 30 a 85/mês** |

**Fora da tecnologia** (estimativas, confirme com um contador):
- **CNPJ:** o MEI **não** pode usar a atividade de intermediação de serviços (CNAE 7490-1/04). O caminho comum é uma
  ME ou LTDA no Simples Nacional. Abertura e contabilidade mensal variam por cidade e escritório.
- **Revisão jurídica** dos Termos e da Política de Privacidade: recomendada antes do lançamento.
- **Taxas do Asaas:** são cobradas por pagamento recebido e saem da taxa do Home In Work. Veja a seção 4: é o custo
  que mais pesa.

---

## 2. Comparativo de servidores

O Home In Work precisa de:
- **API ligada o tempo todo.** O relógio dos prazos de 48 h, dos lembretes e da faxina roda a cada minuto. Planos
  grátis que "dormem" não servem.
- **PostgreSQL** com backup.
- **Fotos** fora do servidor (já pronto com o Cloudflare R2).

| | **Railway** ⭐ | **Render** | **Fly.io** | **VPS no Brasil** (Hostinger) |
|---|---|---|---|---|
| Custo do piloto | US$ 5/mês, já com US$ 5 de uso incluído. API pequena + banco ≈ **US$ 5–15** | API ~US$ 7 + PostgreSQL ~US$ 6 ≈ **US$ 13+** | API barata, mas o PostgreSQL gerenciado sai por ~**US$ 38** | ~**R$ 30/mês** (contrato de 2 anos), renova ~R$ 60 |
| Onde fica | EUA (Virgínia), Europa, Ásia | EUA, Europa, Ásia | **São Paulo** | **São Paulo** |
| Atraso para quem está no Brasil | ~0,1 a 0,15 s por toque | igual | o menor | o menor |
| Banco gerenciado, com backup | ✅ | ✅ | ✅ (caro) | ❌ você instala e cuida |
| HTTPS, atualizações, segurança do servidor | automático | automático | automático | **por sua conta** |
| Deploy | liga no GitHub e lê o `Dockerfile` | igual | linha de comando | você configura |
| Pagamento | cartão em dólar | cartão em dólar | cartão em dólar | Pix ou boleto, em reais |
| Facilidade para iniciante | ⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐ | ⭐ |

**Recomendação para o piloto: Railway, na região US East.**
- É o mais barato entre as opções gerenciadas e cuida do banco, do backup e do HTTPS.
- O atraso por estar nos EUA não aparece num app de pedir serviço.
- Como a API roda em Docker, mudar para São Paulo depois (Fly.io ou VPS) não exige reescrever nada.

**Por que não o VPS, mesmo sendo mais barato:** o dono do VPS é o administrador do servidor. Firewall, atualizações de
segurança, backup e HTTPS ficam com você, e um servidor mal cuidado com dados pessoais é o pior cenário para a LGPD.
Vale considerar quando o app crescer e houver alguém para cuidar disso.

**O que não serve:**
- **Render grátis**: a API dorme após 15 minutos parada, e o relógio do app para junto.
- **Neon grátis**: o relógio consulta o banco a cada minuto, então ele nunca "dorme" e a cota de horas acaba antes do
  fim do mês.

### Serviços de apoio (todos com plano grátis suficiente para o piloto)

| Serviço | Para quê | Plano grátis |
|---|---|---|
| **Cloudflare R2** | Fotos | 10 GB/mês e saída de dados grátis. Depois, US$ 0,015 por GB |
| **Brevo** | E-mails (códigos, avisos) | 300 e-mails/dia (o Resend dá 100/dia) |
| **Expo Push** | Notificações | grátis |
| **Expo EAS** | Gerar o app para as lojas | ~30 builds/mês, em fila mais lenta. O Starter custa US$ 19/mês se precisar de pressa |
| **UptimeRobot** | Aviso de "fora do ar" (chama `/saude`) | grátis |
| **Sentry** | Avisos de erro | grátis no início |

---

## 3. As lojas

### Google Play
- **Taxa:** US$ 25, **uma vez só**.
- **Conta pessoal (CPF) criada depois de nov/2023:** antes de publicar, é obrigatório um **teste fechado com pelo menos
  12 pessoas por 14 dias seguidos**. Conta de **organização (CNPJ)** não tem essa exigência, mas pede o número
  **D-U-N-S** da empresa (gratuito, leva alguns dias).
  → **Como o CNPJ já vai ser aberto, crie a conta como organização**: economiza duas semanas e o app aparece com o
  nome da empresa.
- **Versão do Android:** apps novos precisam mirar o Android 16 (API 36) desde 31/08/2026. ✅ O Expo SDK 58 já faz isso.

### App Store (Apple)
- **Taxa:** US$ 99 **por ano** (o valor em reais aparece na inscrição). Cartão que aceite cobrança em dólar.
- **Conta de organização** também pede o D-U-N-S. Com conta pessoal, o seu nome aparece como vendedor.
- **Build:** desde 28/04/2026 o app precisa ser gerado com o Xcode 26 (SDK do iOS 26). ✅ O EAS Build já usa.
- **Revisão:** cada versão passa por uma pessoa da Apple. É preciso dar **contas de teste** (uma de cliente e uma de
  profissional) e explicar como testar um pedido.

---

## 4. As taxas do Asaas e a conta de cada serviço

O Home In Work fica com 5% (mínimo de R$ 2,50; 3,5% no lançamento). **A taxa do Asaas sai dessa parte.** Taxas padrão
encontradas: Pix e boleto R$ 1,99 por pagamento (promoção de R$ 0,99 nos 3 primeiros meses), cartão à vista
2,99% + R$ 0,49.

| Serviço | Taxa do Home In Work | Pago com | Taxa do Asaas | **Sobra para o Home In Work** |
|---|---|---|---|---|
| R$ 50 | R$ 2,50 (mínimo) | Pix | R$ 1,99 | **R$ 0,51** |
| R$ 100 | R$ 5,00 | Pix | R$ 1,99 | **R$ 3,01** |
| R$ 100 | R$ 5,00 | Cartão | R$ 3,48 | **R$ 1,52** |
| R$ 300 | R$ 15,00 | Cartão | R$ 9,46 | **R$ 5,54** |

Em serviços baratos, quase toda a taxa vai para o Asaas. Antes de lançar, vale decidir:
- se o cliente paga a taxa do Asaas (uma "taxa de serviço" visível na hora de pagar);
- ou se o mínimo sobe;
- ou se o piloto aceita só Pix.

### ✅ Cartão de crédito e débito (taxa do cartão paga pelo cliente)

No Asaas, o dinheiro do **cartão de crédito só fica disponível ~32 dias depois**, mas o Home In Work repassa ao
profissional **assim que o pedido é concluído**, e não tem capital de giro para adiantar. A solução, toda no Asaas:

- **Duas opções no app:** "Pix ou boleto" (sem taxa extra; boleto com QR Code Pix, `ASAAS_FORMA_DE_PAGAMENTO=BOLETO`,
  com uma **chave Pix cadastrada na conta Asaas**) e "Cartão de crédito ou débito" (+ taxa do cartão). O cliente vê
  o total de cada uma **antes** de pagar.
- **A taxa do cartão é paga pelo cliente** (como no iFood) e cobre exatamente o custo do Asaas: cartão 2,99% +
  antecipação 1,25% + R$ 0,49. Os **3,5% do Home In Work são só sobre o preço do serviço**, nunca sobre essa taxa.
  Ex.: serviço de R$ 80 → cliente paga **R$ 84,06** no cartão → profissional recebe **R$ 77,20** → Home In Work fica
  com **R$ 2,80** (igual ao Pix). Para ver a conta de qualquer valor: `python -m app.cartao taxa 80`.
- **Antecipação automática:** o Asaas adianta o dinheiro do crédito em até ~2 dias úteis (débito cai em ~3 dias
  úteis). Ligue com `python -m app.cartao antecipacao ligar` quando o gerente do Asaas liberar.
- **Trava do dinheiro:** antes de cada repasse, a API pergunta ao Asaas se o dinheiro **daquele** pedido já caiu na
  conta (pago ou antecipado). Se não caiu, o pagamento fica guardado e a API tenta de novo depois. Assim, nunca usa
  o dinheiro de um pedido para pagar outro.
- **Liga e desliga:** `CARTAO_LIGADO=1` mostra o cartão no app (sem atualizar o app na loja). Só ligue **depois** da
  antecipação liberada.
- **Limite por pedido:** `CARTAO_LIMITE_POR_PEDIDO` (padrão R$ 300). Acima disso, só Pix ou boleto (protege contra
  cartão roubado).
- **Chargeback** (o cliente contesta no banco do cartão): o dinheiro do pedido para e o caso aparece na aba
  **Cartão** da área da equipe. A defesa é mandada pelo painel do Asaas. Se perder depois do repasse, o valor é
  descontado dos próximos repasses do profissional (regra nos termos de uso).
- Os custos (`CARTAO_PERCENTUAL`, `CARTAO_ANTECIPACAO_PERCENTUAL`, `CARTAO_TAXA_FIXA`) ficam no `.env`: confira na
  sua conta Asaas (Menu > Taxas) e ajuste se mudarem.

---

## 5. O app segue as regras das lojas?

### ✅ Já atende

| Exigência | Onde está |
|---|---|
| Excluir a conta **dentro do app** (Apple 5.1.1(v), Google) | Perfil → Privacidade |
| Excluir a conta **sem o app**, por um link (Google Play) | `https://<api>/conta/excluir` |
| Política de privacidade e termos com endereço público | `/politica-de-privacidade` e `/termos` |
| Pagamento de serviço feito **fora** da compra da loja (Apple 3.1.5, Google) | Página do Asaas. Serviço presencial não usa a compra da loja |
| Denunciar e bloquear pessoas (Apple 1.2, Google) | Perfil do profissional, pedido e Perfil → Bloqueados |
| Contato visível | "Fale com a gente" |
| Explicação de cada permissão (câmera, fotos, localização, agenda) | `app.json` |
| Sem login de terceiros, então não precisa do "Entrar com Apple" | — |
| Declaração de maior de 18 anos e aceite dos termos no cadastro | Cadastro |
| Android 16 (API 36) e Xcode 26 | Expo SDK 58 + EAS Build |

### Pendências antes de enviar (situação em 09/12/2026)

| # | Pendência | Por quê | Situação |
|---|---|---|---|
| 1 | **Identificador do app** em `app.json` (`ios.bundleIdentifier` e `android.package`, ex. `br.com.homeinwork.app`) | Sem ele não dá para gerar o app. Depois de publicado, não muda mais | ✅ `br.com.homeinwork.app`. **Confira antes do primeiro envio:** não muda depois |
| 2 | **Endereço da API** no `eas.json` (hoje `TROCAR-PELO-ENDERECO...`) | O app gerado não acharia o servidor | ✅ `api.homeinwork.com.br` e `api-testes.homeinwork.com.br`. 👤 Falta comprar o domínio e pôr a API no ar |
| 3 | **Filtro de palavras ofensivas** em textos públicos (avaliações, respostas, anúncios, bio) | A Apple (1.2) exige filtrar conteúdo ofensivo onde as pessoas publicam texto, além de denunciar e bloquear. Hoje não há filtro | ✅ `app/moderacao.py`, nos textos públicos (o chat, que é privado, fica com a denúncia) |
| 4 | **Transferência internacional na Política de Privacidade** | O push passa pelos EUA (Expo), e com o Railway o banco também fica lá. A LGPD (art. 33) exige informar | ✅ "Onde seus dados ficam" na Política (versão 2026-12-15) |
| 5 | `supportsTablet: true` no iOS | A Apple testa no iPad e pede capturas de tela de iPad. Se o app não foi testado no iPad, é mais seguro desligar | ✅ Só iPhone (`supportsTablet: false`) |
| 6 | Declarar que o app não usa criptografia especial (`usesNonExemptEncryption: false`) | Evita a pergunta de exportação a cada envio | ✅ `usesNonExemptEncryption: false` |
| 7 | Localização **aproximada** no pedido de permissão (Android: só a "aproximada"; iOS: precisão reduzida) | O app já arredonda para ~1 km, mas pede a precisa. Pedir só a aproximada combina com a Política e passa mais fácil na revisão | ✅ Android sem a precisa; iPhone com precisão reduzida |
| 8 | **Contas de teste** para a revisão da Apple e do Google, no servidor de verdade | A Apple recusa app que ela não consegue testar | ✅ `python -m app.contas_revisao` (rodar no servidor). 👤 Pôr as senhas no formulário das lojas |
| 9 | Decidir o caso do **cartão** (seção 4) | Repasse antes do dinheiro cair | ✅ Boleto com Pix + trava do dinheiro (seção 4) |

### Formulários que você preenche nas lojas
- **Google Play:** "Segurança dos dados", classificação etária (questionário IARC), público-alvo (18+), contato e link
  da política. O que o app coleta está em `GET /privacidade`.
- **Apple:** "Privacidade do app" (os mesmos dados), classificação etária, capturas de tela (iPhone, e iPad se o item 5
  ficar ligado), contas de teste e notas para a revisão.

---

## 6. Ordem sugerida

1. **Contador e CNPJ** (ME), depois pedir o **D-U-N-S** (grátis).
2. **Contas de organização** na Google Play e na Apple. A Apple pode levar alguns dias para aprovar.
3. **Conta Asaas com CNPJ**, liberação das subcontas com o gerente e teste no sandbox.
4. **Railway + Cloudflare R2 + Brevo + domínio**, e a API no ar.
5. Corrigir os itens 1 a 7 da seção 5 e gerar o app com o EAS.
6. **Teste fechado** com conhecidos (mesmo sem a regra dos 12, é o melhor teste) e envio para revisão.

---

## Fontes

- Google Play: [taxa e teste fechado](https://support.google.com/googleplay/android-developer/answer/14151465) ·
  [versão mínima do Android](https://support.google.com/googleplay/android-developer/answer/11926878)
- Apple: [inscrição e taxa](https://developer.apple.com/br/support/enrollment/) ·
  [exigência do SDK 26](https://developer.apple.com/news/upcoming-requirements/) ·
  [diretrizes de revisão](https://developer.apple.com/app-store/review/guidelines/)
- Expo: [planos do EAS](https://expo.dev/pricing) · [SDK 58](https://expo.dev/changelog/sdk-58)
- Hospedagem: [Railway](https://docs.railway.com/reference/pricing/plans) · [Render](https://render.com/pricing) ·
  [Fly.io](https://fly.io/pricing) · [VPS no Brasil](https://hackceleration.com/pt/labs/brasileiro/vps-brasil) ·
  [Neon grátis](https://neon.com/faqs/managed-postgres-databases-free-tier)
- [Cloudflare R2](https://developers.cloudflare.com/r2/pricing/) · [Brevo](https://help.brevo.com/hc/en-us/articles/208580669) ·
  [Resend](https://resend.com/docs/knowledge-base/account-quotas-and-limits.md)
- [Taxas do Asaas](https://www.asaas.com/precos-e-taxas) · [IOF 3,5% em 2026](https://www.arqfinance.com/pt-BR/articles/tabela-atualizada-iof-cartao-credito) ·
  [Domínio .com.br](https://www.locaweb.com.br/blog/produtos/registro-de-dominio/registro-de-dominio-importancia-para-empresas/) ·
  [MEI e o CNAE 7490-1/04](https://contabilidade.com/blog/intermediacao-de-negocios-pode-ser-mei-descubra-como-abrir-empresa/)
