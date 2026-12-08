"""
Regras de senha.

1. Mínimo de 8 caracteres.
2. Máximo de 72 BYTES: o bcrypt (que guarda o hash da senha) só olha os 72
   primeiros bytes. Uma senha de 100 letras teria as 28 últimas IGNORADAS, e a
   pessoa acharia que está mais protegida do que está. Bytes, não letras:
   "ç", "ã" e emojis ocupam mais de 1 byte.
3. Nada de senha da lista das mais usadas ("12345678", "senha123"...): são as
   primeiras que um robô testa. Fonte: listas públicas de senhas vazadas, com
   as variações brasileiras mais comuns.
"""
MINIMO = 8
MAXIMO_BYTES = 72

SENHAS_COMUNS = {
    "12345678", "123456789", "1234567890", "12345678910", "87654321", "11111111", "00000000",
    "123123123", "12341234", "11223344", "1q2w3e4r", "1q2w3e4r5t", "qwertyui", "qwerty123",
    "asdfghjk", "zxcvbnm1", "abcd1234", "abc12345", "a1b2c3d4", "aa123456", "password",
    "password1", "password123", "passw0rd", "iloveyou", "sunshine", "princess", "football",
    "baseball", "welcome1", "admin123", "administrador", "letmein1", "trustno1", "dragon12",
    "senha123", "senha1234", "senha12345", "senha123456", "minhasenha", "minhasenha123",
    "mudar123", "trocar123", "alterar123", "brasil123", "brasil2026", "flamengo", "flamengo1",
    "corinthians", "palmeiras", "saopaulo", "vasco123", "gremio123", "botafogo", "cruzeiro",
    "santos123", "sport123", "nautico1", "santacruz", "recife123", "teamo123", "teamo1234",
    "euteamo1", "amor1234", "amorzinho", "familia1", "familia123", "jesus123", "deusefiel",
    "deus1234", "gabriel1", "gabriel123", "mariana1", "beatriz1", "lucas123", "pedro123",
    "matheus1", "rafael123", "felipe123", "juliana1", "camila123", "fernanda", "123mudar",
    "homeinwork", "homeinwork1", "homeinwork123", "qwertyuiop", "asdfghjkl", "abcdefgh",
    "abcdef12", "q1w2e3r4", "123qweasd", "1qaz2wsx", "zaq12wsx", "batman12", "superman",
    "pokemon1", "naruto123", "michael1", "charlie1", "monkey12", "shadow12", "master12",
}


def problema_da_senha(senha: str) -> str | None:
    """Devolve o motivo de a senha não servir, ou None se ela está boa."""
    if len(senha) < MINIMO:
        return f"A senha precisa ter pelo menos {MINIMO} caracteres."
    if len(senha.encode("utf-8")) > MAXIMO_BYTES:
        return "A senha é longa demais (máximo de 72 caracteres simples)."
    if senha.lower() in SENHAS_COMUNS or len(set(senha)) <= 2:
        return "Essa senha é muito comum e fácil de adivinhar. Escolha outra."
    return None
