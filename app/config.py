"""
Configurações da aplicação.

A SECRET_KEY é a "chave" usada para assinar os tokens JWT. Quem tem essa chave
consegue fabricar tokens falsos, então em produção ela NUNCA fica no código:
vem de uma variável de ambiente. O valor padrão abaixo serve só para estudo.
"""
import os

SECRET_KEY = os.getenv("SECRET_KEY", "chave-de-desenvolvimento-troque-em-producao")
ALGORITMO_JWT = "HS256"
MINUTOS_EXPIRACAO_TOKEN = int(os.getenv("MINUTOS_EXPIRACAO_TOKEN", "60"))
