"""Endpoints de categorias de serviço (ex.: Elétrica, Limpeza, Pintura)."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db

router = APIRouter(prefix="/categorias", tags=["Categorias"])


@router.get("", response_model=list[schemas.CategoriaResposta])
def listar_categorias(db: Session = Depends(get_db)):
    return db.scalars(select(models.Categoria).order_by(models.Categoria.nome)).all()


@router.post("", response_model=schemas.CategoriaResposta, status_code=status.HTTP_201_CREATED)
def criar_categoria(dados: schemas.CategoriaCriar, db: Session = Depends(get_db)):
    # TODO (próxima etapa): só um administrador deveria poder criar categorias
    ja_existe = db.scalar(select(models.Categoria).where(models.Categoria.nome == dados.nome))
    if ja_existe:
        raise HTTPException(status.HTTP_409_CONFLICT, "Categoria já existe")

    categoria = models.Categoria(nome=dados.nome)
    db.add(categoria)
    db.commit()
    db.refresh(categoria)
    return categoria
