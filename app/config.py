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

SECRET_KEY = os.getenv("SECRET_KEY", "chave-de-desenvolvimento-troque-em-producao")
ALGORITMO_JWT = "HS256"
MINUTOS_EXPIRACAO_TOKEN = int(os.getenv("MINUTOS_EXPIRACAO_TOKEN", "30"))
DIAS_EXPIRACAO_REFRESH = int(os.getenv("DIAS_EXPIRACAO_REFRESH", "30"))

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

# Contato do Encarregado de Dados (art. 41). Troque pelo e-mail real antes de lançar.
CONTATO_ENCARREGADO = os.getenv("CONTATO_ENCARREGADO", "privacidade@homeinwork.com.br")
