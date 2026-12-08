"""
Quem faz parte da EQUIPE do Home In Work (administradores).

Não existe rota da API para virar administrador, de propósito: se existisse,
bastaria uma falha nela para qualquer pessoa se promover. Isto só roda NO
SERVIDOR, por quem tem acesso a ele:

    python -m app.equipe promover ana@teste.com
    python -m app.equipe remover ana@teste.com
    python -m app.equipe listar

A pessoa precisa ter uma conta normal antes (cadastro pelo app).
"""
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.schemas import normalizar_email


class ContaNaoEncontrada(Exception):
    pass


def definir_admin(db: Session, email: str, eh_admin: bool) -> models.Usuario:
    usuario = db.scalar(select(models.Usuario).where(models.Usuario.email == normalizar_email(email)))
    if usuario is None or usuario.anonimizado_em is not None:
        raise ContaNaoEncontrada(f"Nenhuma conta ativa com o e-mail {email}")
    usuario.eh_admin = eh_admin
    db.commit()
    return usuario


def listar_admins(db: Session) -> list[models.Usuario]:
    return db.scalars(select(models.Usuario).where(models.Usuario.eh_admin.is_(True)).order_by(models.Usuario.id)).all()


def main(argumentos: list[str]) -> int:
    from app.database import SessionLocal  # aqui dentro: os testes usam outro banco

    comando = argumentos[0] if argumentos else ""
    with SessionLocal() as db:
        if comando == "listar":
            admins = listar_admins(db)
            print("\n".join(f"{u.id}: {u.nome} <{u.email}>" for u in admins) or "Nenhum administrador.")
            return 0
        if comando in ("promover", "remover") and len(argumentos) == 2:
            try:
                usuario = definir_admin(db, argumentos[1], eh_admin=comando == "promover")
            except ContaNaoEncontrada as erro:
                print(erro)
                return 1
            situacao = "agora é" if usuario.eh_admin else "não é mais"
            print(f"{usuario.nome} {situacao} da equipe.")
            return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
