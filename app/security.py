"""
Segurança de senhas.

Hash é uma "impressão digital" da senha que não dá pra desfazer.
No login, a gente calcula o hash da senha digitada e compara com o salvo.
Assim, mesmo que alguém roube o banco, não descobre as senhas.
"""
import bcrypt


def gerar_hash_senha(senha: str) -> str:
    return bcrypt.hashpw(senha.encode(), bcrypt.gensalt()).decode()


def verificar_senha(senha: str, senha_hash: str) -> bool:
    return bcrypt.checkpw(senha.encode(), senha_hash.encode())
