# Fluxo do pedido e do dinheiro

O coração do Home In Work é o **pedido**. Cada pedido tem um **status**, e cada pagamento também. A regra de ouro:

> **A equipe, o cliente e o profissional mudam o status do pedido. O dinheiro segue o status.**

Nenhum botão mexe no dinheiro direto. Quem move o dinheiro é uma função só, `sincronizar_pagamentos`
(`app/pagamentos.py`), que olha o status do pedido e faz o que falta. Assim, nenhum caminho "esquece" do
dinheiro: nem o cliente confirmando, nem o prazo vencendo, nem a equipe decidindo uma disputa.

## Os status do pedido

```mermaid
stateDiagram-v2
    [*] --> pendente: cliente pede
    pendente --> aceito: profissional aceita
    pendente --> recusado: profissional recusa
    pendente --> cancelado: cliente desiste
    aceito --> em_andamento: profissional digita o código do cliente
    aceito --> cancelado: um dos dois desiste (profissional explica o motivo)
    em_andamento --> aguardando_confirmacao: profissional diz "terminei"
    aguardando_confirmacao --> concluido: cliente confirma, ou 48h sem resposta
    aguardando_confirmacao --> em_disputa: cliente contesta, com motivo e fotos
    em_disputa --> concluido: cliente retira a contestação, ou a equipe libera
    em_disputa --> cancelado: profissional devolve, ou a equipe devolve
    concluido --> [*]
    recusado --> [*]
    cancelado --> [*]
```

| Status | O que significa |
|---|---|
| `pendente` | O cliente pediu, o profissional ainda não respondeu |
| `aceito` | O profissional aceitou. O cliente paga agora |
| `recusado` | O profissional não pode atender (status final) |
| `em_andamento` | O profissional chegou e digitou o código de início, que só o cliente tem |
| `aguardando_confirmacao` | O profissional disse "terminei". O cliente tem 48 horas para confirmar ou contestar |
| `em_disputa` | O cliente contestou. O pagamento fica retido até se acertarem ou a equipe decidir |
| `concluido` | Terminou: o cliente confirmou, o prazo passou ou a equipe liberou (status final) |
| `cancelado` | Alguém desistiu, ou o dinheiro foi devolvido (status final) |

A tabela de quem pode fazer cada mudança fica em `app/regras_pedido.py`, a "máquina de estados". Ela é Python puro,
sem banco e sem FastAPI, para ser fácil de ler e de testar. Mudar uma regra do negócio é mudar essa tabela.

**Proteções importantes:**
- O serviço só começa com o **código de início** do app do cliente: é a prova de que o profissional foi até lá.
- O profissional não consegue começar enquanto o cliente não tiver pago.
- O profissional sozinho não conclui: ele diz "terminei", e quem confirma é o cliente.
- O cliente não consegue "sumir" para não pagar: sem resposta em 48 horas, o pedido conclui sozinho.
- Na equipe, ninguém julga uma disputa em que participa.

## Os status do pagamento

```mermaid
stateDiagram-v2
    [*] --> aguardando: cliente toca em pagar (pedido aceito)
    aguardando --> retido: cliente pagou (webhook do Asaas)
    aguardando --> cancelado: pedido cancelado antes de pagar
    retido --> liberado: pedido concluído, repasse pedido ao Asaas
    retido --> devolvido: pedido cancelado depois de pago
    liberado --> [*]
    devolvido --> [*]
    cancelado --> [*]
```

| Status | Onde está o dinheiro |
|---|---|
| `aguardando` | O cliente pediu o link de pagamento, mas ainda não pagou |
| `retido` | Pago. O dinheiro fica guardado na conta do Home In Work no Asaas, nem com o cliente nem com o profissional |
| `liberado` | O pedido foi concluído e a parte do profissional (sem a taxa) foi mandada para a conta de recebimento dele |
| `devolvido` | O pedido foi cancelado depois de pago e o dinheiro voltou para o cliente |
| `cancelado` | O pedido foi cancelado antes do pagamento e a cobrança foi anulada |

### O repasse ao profissional

Quando o pagamento é liberado, a API pede ao Asaas uma transferência (`POST /transfers`) para a **conta de
recebimento** do profissional, uma subconta no nome dele. O repasse tem um status próprio:

| Status do repasse | O que fazer |
|---|---|
| `enviando` | Pedido ao Asaas, esperando a confirmação (webhook `TRANSFER_*`) |
| `feito` | Caiu na conta de recebimento do profissional |
| `falhou` | O Asaas recusou. A API tenta de novo sozinha |
| `verificar` | A API pediu, mas a resposta não voltou. Pode ter dado certo! A equipe confere no Asaas antes de tentar de novo, para não pagar duas vezes |

## A linha do tempo de um pedido que deu certo

```mermaid
sequenceDiagram
    actor Cliente
    participant API
    participant Asaas
    actor Profissional
    Cliente->>API: pede o serviço (dia, horário, endereço)
    API-->>Profissional: aviso "novo pedido"
    Profissional->>API: aceita
    Cliente->>API: toca em pagar
    API->>Asaas: cria a cobrança e devolve o link
    Cliente->>Asaas: paga (Pix, cartão ou boleto, na página do Asaas)
    Asaas->>API: webhook "pago"
    Note over API: pagamento RETIDO
    Profissional->>API: no local, digita o código do cliente
    Profissional->>API: "terminei"
    Cliente->>API: "ficou pronto"
    Note over API: pedido CONCLUÍDO
    API->>Asaas: transferência para a conta de recebimento
    Asaas->>API: webhook "repasse feito"
    Cliente->>API: avalia o serviço
```

## A taxa

O Home In Work fica com **5%** de cada serviço, com mínimo de R$ 2,50, descontado do que o profissional recebe. Nos
pedidos feitos até 31/03/2027 (lançamento), a taxa é de 3,5%. Os valores ficam em `app/config.py`
(`TAXA_PLATAFORMA_PERCENTUAL`, `TAXA_LANCAMENTO_ATE`, `TAXA_LANCAMENTO_PERCENTUAL`, `TAXA_MINIMA`) e o profissional
vê o valor exato antes de aceitar.

## O relógio de fundo

`app/lembretes.py` liga uma tarefa que acorda a cada minuto e:
- conclui os pedidos cujo prazo de 48 horas venceu (e avisa os dois);
- manda os lembretes de horário (véspera e 1 hora antes) e o lembrete de avaliar;
- apaga as tentativas antigas do limite de tentativas e os registros de acesso com mais de 6 meses.

O prazo de 48 horas também é conferido quando alguém abre o pedido. Por isso, mesmo que o relógio fique parado um
tempo, ninguém vê um pedido "preso".
