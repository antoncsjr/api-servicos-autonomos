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
from decimal import Decimal

SECRET_KEY = os.getenv("SECRET_KEY", "chave-de-desenvolvimento-troque-em-producao")
ALGORITMO_JWT = "HS256"
MINUTOS_EXPIRACAO_TOKEN = int(os.getenv("MINUTOS_EXPIRACAO_TOKEN", "30"))
DIAS_EXPIRACAO_REFRESH = int(os.getenv("DIAS_EXPIRACAO_REFRESH", "30"))

# ---------- Esqueci minha senha ----------
MINUTOS_VALIDADE_CODIGO_SENHA = 15
TENTATIVAS_CODIGO_SENHA = 5  # errou 5 vezes: o código morre e é preciso pedir outro
# Como o e-mail sai: "terminal" = só aparece no terminal da API (para estudar, sem
# conta em serviço de e-mail). Antes de lançar: um serviço como Resend ou Amazon SES.
EMAIL_MODO = os.getenv("EMAIL_MODO", "terminal")

# ---------- LGPD ----------
# Versão atual dos Termos de Uso e da Política de Privacidade.
# Mudou o texto dos documentos? Mude a versão: o aceite de cada pessoa fica
# registrado com a versão que ela leu.
VERSAO_TERMOS = "2026-12-07"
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

# ---------- Pagamento ----------
# Taxa do Home In Work, em %, descontada do valor que o PRESTADOR recebe.
# Ex.: serviço de R$ 100,00 -> cliente paga 100,00, prestador recebe 95,00.
TAXA_PLATAFORMA_PERCENTUAL = Decimal(os.getenv("TAXA_PLATAFORMA_PERCENTUAL", "5"))
# Qual intermediador de pagamento usar. "simulado" = de mentira, para estudar e testar
# sem conta em lugar nenhum. Depois: "mercadopago" ou "asaas".
PROVEDOR_PAGAMENTO = os.getenv("PROVEDOR_PAGAMENTO", "simulado")
# Segredo combinado com o intermediador para ASSINAR os avisos de pagamento (webhook).
# Quem não sabe o segredo não consegue fabricar um aviso de "pago". Em produção vem
# da variável de ambiente, nunca do código.
PAGAMENTO_WEBHOOK_SEGREDO = os.getenv("PAGAMENTO_WEBHOOK_SEGREDO", "segredo-de-desenvolvimento-troque")

# ---------- Notificações no celular (push) ----------
# Os avisos vão pelo serviço de push da Expo, que entrega na Apple (iPhone) e no
# Google (Android). "0" desliga o envio (os avisos continuam salvos e aparecem no app).
PUSH_ATIVO = os.getenv("PUSH_ATIVO", "1") == "1"
EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
# Opcional: se ligar a "segurança de push" no painel da Expo, coloque o token aqui
# (variável de ambiente, nunca no código)
EXPO_ACCESS_TOKEN = os.getenv("EXPO_ACCESS_TOKEN", "")

# Contato do Encarregado de Dados (art. 41). Troque pelo e-mail real antes de lançar.
CONTATO_ENCARREGADO = os.getenv("CONTATO_ENCARREGADO", "privacidade@homeinwork.com.br")
