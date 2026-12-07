"""Endpoints de usuários (clientes e prestadores)."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.security import gerar_hash_senha

router = APIRouter(prefix="/usuarios", tags=["Usuários"])


@router.post("", response_model=schemas.UsuarioResposta, status_code=status.HTTP_201_CREATED)
def cadastrar_usuario(dados: schemas.UsuarioCriar, db: Session = Depends(get_db)):
    # Regra de negócio: não pode existir dois usuários com o mesmo e-mail
    ja_existe = db.scalar(select(models.Usuario).where(models.Usuario.email == dados.email))
    if ja_existe:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este e-mail já está cadastrado")

    # model_dump transforma o schema em dicionário; trocamos "senha" por "senha_hash"
    valores = dados.model_dump(exclude={"senha"})
    usuario = models.Usuario(**valores, senha_hash=gerar_hash_senha(dados.senha))

    db.add(usuario)
    db.commit()       # grava de verdade no banco
    db.refresh(usuario)  # recarrega para pegar o id e a data gerados pelo banco
    return usuario


@router.get("/{usuario_id}", response_model=schemas.UsuarioResposta)
def buscar_usuario(usuario_id: int, db: Session = Depends(get_db)):
    usuario = db.get(models.Usuario, usuario_id)
    if not usuario:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado")
    return usuario
