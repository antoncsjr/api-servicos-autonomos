"""
Favoritos: o cliente salva os profissionais de que gostou ("coração" no perfil).

Só a própria pessoa vê os favoritos dela. O profissional NÃO é avisado (como
salvar um contato). Quem excluiu a conta some da lista sozinho.
"""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual

router = APIRouter(prefix="/me/favoritos", tags=["Favoritos"])


@router.get("", response_model=list[schemas.PrestadorResumo])
def meus_favoritos(eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    """Do salvo mais recentemente para o mais antigo."""
    return db.scalars(
        select(models.Usuario)
        .join(models.Favorito, models.Favorito.prestador_id == models.Usuario.id)
        .where(models.Favorito.usuario_id == eu.id, models.Usuario.anonimizado_em.is_(None))
        .order_by(models.Favorito.id.desc())
    ).all()


@router.put("/{prestador_id}", status_code=status.HTTP_204_NO_CONTENT)
def favoritar(prestador_id: int, eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    """
    PUT (e não POST): "deixe este profissional como favorito". Chamar duas vezes
    dá o mesmo resultado (idempotente), então um toque duplo no coração não é erro.
    """
    if prestador_id == eu.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Você não pode favoritar a si mesmo")
    prestador = db.get(models.Usuario, prestador_id)
    if prestador is None or prestador.anonimizado_em is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profissional não encontrado")
    ja = db.scalar(select(models.Favorito).where(
        models.Favorito.usuario_id == eu.id, models.Favorito.prestador_id == prestador_id,
    ))
    if ja is None:
        db.add(models.Favorito(usuario_id=eu.id, prestador_id=prestador_id))
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{prestador_id}", status_code=status.HTTP_204_NO_CONTENT)
def desfavoritar(prestador_id: int, eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    favorito = db.scalar(select(models.Favorito).where(
        models.Favorito.usuario_id == eu.id, models.Favorito.prestador_id == prestador_id,
    ))
    if favorito:
        db.delete(favorito)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
