"""
Configurações da aplicação.

A SECRET_KEY é a "chave" usada para assinar os tokens JWT. Quem tem essa chave
consegue fabricar tokens falsos, então em produção ela NUNCA fica no código:
vem de uma variável de ambiente. O valor padrão abaixo serve só para estudo.

DOIS TOKENS (padrão usado por apps como iFood e Uber):
- access token: curto (30 min). Vai em TODA requisição. Se vazar, o estrago dura pouco.
- refresh token: longo (30 dias). Só é usado para pedir um access token novo,
  fica guardado no celular e pode ser cancelado no servidor (logout).
"""
import os
from datetime import date
from decimal import Decimal
from pathlib import Path


def _carregar_env() -> None:
    """
    Lê o arquivo .env (na pasta da API), se existir, e coloca cada linha
    NOME=valor nas variáveis de ambiente.

    Por que um arquivo .env? Chaves secretas (como a do Asaas) não podem ficar no
    código, que vai para o GitHub. O .env fica só no seu computador (ele está no
    .gitignore). Uma variável já definida no sistema vale mais que a do arquivo.
    """
    arquivo = Path(__file__).resolve().parent.parent / ".env"
    if not arquivo.exists():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        nome, valor = linha.split("=", 1)
        os.environ.setdefault(nome.strip(), valor.strip().strip('"').strip("'"))


# Os testes ligam HOMEINWORK_SEM_ENV=1: eles nunca usam as chaves do seu .env
if os.getenv("HOMEINWORK_SEM_ENV") != "1":
    _carregar_env()

# "desenvolvimento" (seu PC) ou "producao" (servidor aberto ao público).
# Em produção, a API se RECUSA a ligar com as chaves de exemplo (veja abaixo).
AMBIENTE = os.getenv("AMBIENTE", "desenvolvimento")

SECRET_KEY = os.getenv("SECRET_KEY", "chave-de-desenvolvimento-troque-em-producao")  # = SECRET_KEY_EXEMPLO
ALGORITMO_JWT = "HS256"
MINUTOS_EXPIRACAO_TOKEN = int(os.getenv("MINUTOS_EXPIRACAO_TOKEN", "30"))
DIAS_EXPIRACAO_REFRESH = int(os.getenv("DIAS_EXPIRACAO_REFRESH", "30"))

# ---------- Esqueci minha senha ----------
MINUTOS_VALIDADE_CODIGO_SENHA = 15
TENTATIVAS_CODIGO_SENHA = 5  # errou 5 vezes: o código morre e é preciso pedir outro
# Código para confirmar um e-mail (cadastro ou troca de e-mail)
MINUTOS_VALIDADE_CODIGO_EMAIL = 30
# Link de exclusão de conta mandado pela página da web (/conta/excluir)
MINUTOS_VALIDADE_LINK_EXCLUSAO = 30
# Como o e-mail sai: "terminal" = só aparece no terminal da API (para estudar, sem
# conta em serviço de e-mail). Antes de lançar: um serviço como Resend ou Amazon SES.
EMAIL_MODO = os.getenv("EMAIL_MODO", "terminal")
# EMAIL_MODO="smtp": o e-mail sai por um serviço de envio (Brevo, Amazon SES,
# Resend, Gmail...). Todos aceitam SMTP, então não precisamos de biblioteca de
# nenhum deles. Os dados ficam no .env (a senha NUNCA vai para o código).
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORTA = int(os.getenv("SMTP_PORTA", "587"))
SMTP_USUARIO = os.getenv("SMTP_USUARIO", "")
SMTP_SENHA = os.getenv("SMTP_SENHA", "")
# Quem aparece como remetente. O domínio precisa estar verificado no serviço
# (registros SPF/DKIM), senão o e-mail cai no spam.
EMAIL_REMETENTE = os.getenv("EMAIL_REMETENTE", "")

# ---------- LGPD ----------
# Versão atual dos Termos de Uso e da Política de Privacidade.
# Mudou o texto dos documentos? Mude a versão: o aceite de cada pessoa fica
# registrado com a versão que ela leu.
VERSAO_TERMOS = "2026-12-17"  # cartão: taxa do cartão paga pelo cliente e regra do chargeback
# ---------- Marco Civil da Internet ----------
# Art. 15: registros de acesso guardados por (no mínimo) 6 meses.
# Por que 186 dias? Os 6 meses mais longos do calendário têm 184 dias (ex.: 1º/jul a 1º/jan).
# Com 186, nunca apagamos antes do prazo da lei; e, pela LGPD, não guardamos muito além dele.
DIAS_GUARDA_REGISTROS_ACESSO = 186

# ---------- Conclusão do pedido ----------
# Depois que o prestador diz "terminei", o cliente tem este prazo para confirmar
# ou contestar. Passou do prazo sem resposta: o pedido é concluído sozinho
# (protege o prestador de um cliente que some para não liberar o pagamento).
HORAS_PARA_CONFIRMAR = int(os.getenv("HORAS_PARA_CONFIRMAR", "48"))
# "Tirar da lista": o pedido terminado vai para o Histórico da pessoa e fica
# lá por este número de dias. Depois some do app (só para ela). O registro
# continua guardado no servidor: é prova para os dois lados (pagamento,
# avaliação, disputa) e o outro lado do pedido ainda pode precisar dele.
# No Histórico, a pessoa também pode "Excluir" na hora, sem esperar os 14 dias.
DIAS_NO_HISTORICO = 14
# Errou o código de início este número de vezes: um código NOVO é gerado
# (impede alguém de "chutar" os 10.000 códigos possíveis até acertar)
TENTATIVAS_CODIGO_INICIO = 5
# Contestar segura o pagamento do prestador: precisa de um motivo bem explicado
# e de fotos do problema (provas para a análise)
MOTIVO_MINIMO = 30
MOTIVO_MAXIMO = 2000
DENUNCIA_MINIMA = 20  # a denúncia precisa dizer o que aconteceu
JUSTIFICATIVA_MINIMA = 30  # a equipe também precisa explicar a decisão de uma disputa
MAXIMO_FOTOS_CONTESTACAO = 5
# Fotos que o cliente manda junto do pedido (ex.: o chuveiro queimado), para o profissional entender o trabalho
MAXIMO_FOTOS_PEDIDO = 3
ORCAMENTO_DESCRICAO_MINIMA = 10  # o orçamento precisa dizer o que inclui
ORCAMENTO_VALOR_MAXIMO = 100_000  # um limite para erro de digitação (um zero a mais)

# ---------- Pagamento ----------
# Taxa do Home In Work, em %, descontada do valor que o PRESTADOR recebe.
# Ex.: serviço de R$ 100,00 -> cliente paga 100,00, prestador recebe 96,50.
# Hoje é 3,5% (só cobre o custo do pagamento). Se um dia subir: mude aqui, mude o
# texto dos termos (textos_legais.py), suba VERSAO_TERMOS e avise os profissionais.
TAXA_PLATAFORMA_PERCENTUAL = Decimal(os.getenv("TAXA_PLATAFORMA_PERCENTUAL", "3.5"))
# LANÇAMENTO: taxa MENOR até esta data (inclusive), para atrair os primeiros
# prestadores. Ela só cobre o custo do intermediador (Asaas), sem lucro. Depois
# da data, vale a taxa normal acima. Os pedidos guardam a taxa do dia em que
# foram feitos, então mudar isto não mexe em pedido antigo.
# DESLIGADA por padrão (a taxa já é a menor). Para ligar uma promoção, defina a
# data no .env (ex.: TAXA_LANCAMENTO_ATE="2027-03-31").
_lancamento = os.getenv("TAXA_LANCAMENTO_ATE", "").strip()
TAXA_LANCAMENTO_ATE: date | None = date.fromisoformat(_lancamento) if _lancamento else None
TAXA_LANCAMENTO_PERCENTUAL = Decimal(os.getenv("TAXA_LANCAMENTO_PERCENTUAL", "3.5"))
# TAXA MÍNIMA por pedido, em reais (vale no lançamento e depois). Por quê? O
# intermediador cobra um valor FIXO por pagamento (ex.: Pix R$ 2,15; cartão
# R$ 0,49 + %). Em serviço barato, só a porcentagem não cobriria esse custo:
# 3,5% de R$ 40 = R$ 1,40. Com o mínimo, nenhum pagamento dá prejuízo.
TAXA_MINIMA = Decimal(os.getenv("TAXA_MINIMA", "2.50"))
# Qual intermediador de pagamento usar. "simulado" = de mentira, para estudar e testar
# sem conta em lugar nenhum. "asaas" = o Asaas de verdade (veja abaixo).
PROVEDOR_PAGAMENTO = os.getenv("PROVEDOR_PAGAMENTO", "simulado")

# ---------- Asaas ----------
# A chave da API do Asaas (painel do Asaas > Integrações). SECRETA: vai só no .env.
ASAAS_API_KEY = os.getenv("ASAAS_API_KEY", "")
# "sandbox" = ambiente de testes (dinheiro de mentira); "producao" = dinheiro de verdade.
# A chave de um não funciona no outro.
ASAAS_AMBIENTE = os.getenv("ASAAS_AMBIENTE", "sandbox")
ASAAS_URL = "https://api.asaas.com/v3" if ASAAS_AMBIENTE == "producao" else "https://api-sandbox.asaas.com/v3"
# O "token de autenticação" que você inventa ao cadastrar o webhook no painel do Asaas
# (32 a 255 caracteres, sem espaços). O Asaas manda ele em cada aviso: aviso sem ele é falso.
ASAAS_WEBHOOK_TOKEN = os.getenv("ASAAS_WEBHOOK_TOKEN", "")
# Quantos dias o cliente tem para pagar a cobrança
ASAAS_DIAS_PARA_PAGAR = int(os.getenv("ASAAS_DIAS_PARA_PAGAR", "3"))
# Como fica a opção "Pix ou boleto". "BOLETO" = boleto com QR Code Pix junto (a conta
# Asaas precisa de uma chave Pix cadastrada); "PIX" = só Pix. O CARTÃO é outra opção,
# com a taxa do cartão paga pelo cliente (veja CARTAO_* abaixo). "UNDEFINED" não vale
# mais: deixaria pagar no cartão pelo preço do Pix, e a taxa do cartão sairia da nossa.
FORMAS_DE_PAGAMENTO_ACEITAS = ("BOLETO", "PIX")
ASAAS_FORMA_DE_PAGAMENTO = os.getenv("ASAAS_FORMA_DE_PAGAMENTO", "BOLETO").strip().upper()

# ---------- Cartão de crédito e débito ----------
# LIGA E DESLIGA: "1" mostra a opção de cartão no app. Ligue quando a ANTECIPAÇÃO
# AUTOMÁTICA estiver liberada na conta Asaas (python -m app.cartao antecipacao ligar):
# sem ela, o dinheiro do crédito só cai ~32 dias depois e o profissional espera.
CARTAO_LIGADO = os.getenv("CARTAO_LIGADO", "0") == "1"
# A TAXA DO CARTÃO é paga pelo CLIENTE e cobre só o custo do Asaas: a porcentagem do
# cartão + a da antecipação + o valor fixo por cobrança. Ela não entra na conta dos
# 3,5% do Home In Work (que é só sobre o preço do serviço). Confira na sua conta Asaas
# (Menu > Taxas) e ajuste aqui se mudar.
CARTAO_PERCENTUAL = Decimal(os.getenv("CARTAO_PERCENTUAL", "2.99"))
CARTAO_ANTECIPACAO_PERCENTUAL = Decimal(os.getenv("CARTAO_ANTECIPACAO_PERCENTUAL", "1.25"))
CARTAO_TAXA_FIXA = Decimal(os.getenv("CARTAO_TAXA_FIXA", "0.49"))
# LIMITE por pedido no cartão, em reais (protege contra golpe com cartão roubado:
# um chargeback nunca vira um prejuízo grande). Acima disto, só Pix ou boleto.
CARTAO_LIMITE_POR_PEDIDO = Decimal(os.getenv("CARTAO_LIMITE_POR_PEDIDO", "300"))
# Segredo combinado com o intermediador para ASSINAR os avisos de pagamento (webhook).
# Quem não sabe o segredo não consegue fabricar um aviso de "pago". Em produção vem
# da variável de ambiente, nunca do código.
PAGAMENTO_WEBHOOK_SEGREDO = os.getenv("PAGAMENTO_WEBHOOK_SEGREDO", "segredo-de-desenvolvimento-troque")

# ---------- Notificações no celular (push) ----------
# Os avisos vão pelo serviço de push da Expo, que entrega na Apple (iPhone) e no
# Google (Android). "0" desliga o envio (os avisos continuam salvos e aparecem no app).
PUSH_ATIVO = os.getenv("PUSH_ATIVO", "1") == "1"
# Lembretes de horário (véspera e 1 hora antes do serviço): a API confere de
# minuto em minuto se há algum para mandar. 0 desliga (os testes desligam).
LEMBRETES_ATIVOS = os.getenv("LEMBRETES_ATIVOS", "1") == "1"
# Onde o limite de tentativas (app/limite.py) guarda as contagens:
# "banco" (padrão: vale para todos os processos da API) ou "memoria" (testes).
LIMITE_ARMAZEM = os.getenv("LIMITE_ARMAZEM", "banco")
LEMBRETES_INTERVALO_SEGUNDOS = int(os.getenv("LEMBRETES_INTERVALO_SEGUNDOS", "60"))
EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
# Opcional: se ligar a "segurança de push" no painel da Expo, coloque o token aqui
# (variável de ambiente, nunca no código)
EXPO_ACCESS_TOKEN = os.getenv("EXPO_ACCESS_TOKEN", "")

# Contato do Encarregado de Dados (art. 41). Troque pelo e-mail real antes de lançar.
CONTATO_ENCARREGADO = os.getenv("CONTATO_ENCARREGADO", "privacidade@homeinwork.com.br")

# ---------- Proxy (servidor na frente da API) ----------
# IPs ou redes dos proxies SEUS (nginx, balanceador...), separados por vírgula.
# Só deles a API aceita o cabeçalho X-Forwarded-For com o IP real do cliente.
# Sem proxy (API direto na internet): "nenhum". Veja app/protecao.py.
_PROXIES = os.getenv("PROXIES_CONFIAVEIS")
# Endereço público da API (ex.: https://api.homeinwork.com.br/), usado nos links
# que a API monta. Vazio = usa o endereço da própria requisição (desenvolvimento).
URL_PUBLICA_API = os.getenv("URL_PUBLICA_API", "")
PROXIES_CONFIAVEIS = [] if not _PROXIES or _PROXIES.strip().lower() == "nenhum" else _PROXIES.split(",")


# ---------- Onde as fotos ficam (veja app/armazem.py) ----------
# "pasta": pastas uploads/ e privado/ do disco (desenvolvimento, ou servidor com
# disco permanente). "s3": armazenamento na nuvem (Cloudflare R2, Amazon S3...).
ARMAZEM_FOTOS = os.getenv("ARMAZEM_FOTOS", "pasta")
S3_BALDE = os.getenv("S3_BALDE", "")            # nome do bucket (PRIVADO)
S3_ENDERECO = os.getenv("S3_ENDERECO", "")      # R2: https://<conta>.r2.cloudflarestorage.com; vazio = Amazon
S3_REGIAO = os.getenv("S3_REGIAO", "auto")      # R2 usa "auto"; Amazon: ex. "sa-east-1"
S3_CHAVE_ID = os.getenv("S3_CHAVE_ID", "")
S3_CHAVE_SECRETA = os.getenv("S3_CHAVE_SECRETA", "")

# ---------- Trava de produção ----------
SECRET_KEY_EXEMPLO = "chave-de-desenvolvimento-troque-em-producao"
SEGREDO_WEBHOOK_EXEMPLO = "segredo-de-desenvolvimento-troque"


def problemas_de_producao() -> list[str]:
    """
    O que impede a API de rodar em produção com segurança. Lista vazia = tudo certo.
    Esquecer de configurar a SECRET_KEY no servidor seria gravíssimo: qualquer um
    que leu este código (que é público no GitHub) conseguiria fabricar tokens e
    entrar em QUALQUER conta.
    """
    if AMBIENTE != "producao":
        return []
    problemas = []
    if SECRET_KEY == SECRET_KEY_EXEMPLO or len(SECRET_KEY) < 32:
        problemas.append("SECRET_KEY não configurada (ou curta demais: use 32+ caracteres aleatórios)")
    if PROVEDOR_PAGAMENTO == "simulado":
        problemas.append("PROVEDOR_PAGAMENTO ainda é o simulado (pagamento de mentira)")
    if PROVEDOR_PAGAMENTO == "asaas":
        if not ASAAS_API_KEY:
            problemas.append("ASAAS_API_KEY não configurada")
        if ASAAS_AMBIENTE != "producao":
            problemas.append("ASAAS_AMBIENTE ainda é o sandbox (pagamento de testes)")
        if len(ASAAS_WEBHOOK_TOKEN) < 32:
            problemas.append("ASAAS_WEBHOOK_TOKEN não configurado (32+ caracteres)")
        if ASAAS_FORMA_DE_PAGAMENTO not in FORMAS_DE_PAGAMENTO_ACEITAS:
            problemas.append("ASAAS_FORMA_DE_PAGAMENTO deve ser BOLETO ou PIX (o cartão é a opção CARTAO_LIGADO)")
    elif PAGAMENTO_WEBHOOK_SEGREDO == SEGREDO_WEBHOOK_EXEMPLO:
        problemas.append("PAGAMENTO_WEBHOOK_SEGREDO não configurado")
    if EMAIL_MODO == "terminal":
        problemas.append("EMAIL_MODO ainda é \"terminal\" (os e-mails não sairiam de verdade)")
    if EMAIL_MODO == "smtp":
        faltando = [nome for nome, valor in (
            ("SMTP_HOST", SMTP_HOST), ("SMTP_USUARIO", SMTP_USUARIO),
            ("SMTP_SENHA", SMTP_SENHA), ("EMAIL_REMETENTE", EMAIL_REMETENTE),
        ) if not valor]
        if faltando:
            problemas.append(f"EMAIL_MODO é smtp, mas falta configurar: {', '.join(faltando)}")
    if LIMITE_ARMAZEM != "banco":
        # Com vários processos, cada um contaria na própria memória: o limite afrouxa
        problemas.append("LIMITE_ARMAZEM não é \"banco\" (o limite de tentativas não valeria entre processos)")
    if ARMAZEM_FOTOS not in ("pasta", "s3"):
        problemas.append('ARMAZEM_FOTOS precisa ser "pasta" ou "s3"')
    if ARMAZEM_FOTOS == "s3":
        faltando = [nome for nome, valor in (
            ("S3_BALDE", S3_BALDE), ("S3_CHAVE_ID", S3_CHAVE_ID), ("S3_CHAVE_SECRETA", S3_CHAVE_SECRETA),
        ) if not valor]
        if faltando:
            problemas.append(f"ARMAZEM_FOTOS é s3, mas falta configurar: {', '.join(faltando)}")
    if _PROXIES is None:
        # Esquecer disto faria o registro do Marco Civil guardar o IP do proxy, não o do cliente
        problemas.append("PROXIES_CONFIAVEIS não configurado (IPs do seu proxy, ou \"nenhum\")")
    return problemas
