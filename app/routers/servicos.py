"""
Endpoints de serviços oferecidos pelos prestadores e das fotos de trabalhos.

ATENÇÃO: por enquanto o prestador é informado pelo id na URL.
Na próxima etapa (login com JWT) a API vai descobrir sozinha QUEM está logado,
e um prestador não vai conseguir criar serviço em nome de outro.
"""
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db

router = APIRouter(tags=["Serviços"])

PASTA_UPLOADS = Path("uploads")
TIPOS_IMAGEM_PERMITIDOS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
TAMANHO_MAXIMO = 5 * 1024 * 1024  # 5 MB


@router.post(
    "/prestadores/{prestador_id}/servicos",
    response_model=schemas.ServicoResposta,
    status_code=status.HTTP_201_CREATED,
)
def criar_servico(prestador_id: int, dados: schemas.ServicoCriar, db: Session = Depends(get_db)):
    prestador = db.get(models.Usuario, prestador_id)
    if not prestador:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prestador não encontrado")
    if prestador.tipo != models.TipoUsuario.PRESTADOR:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Apenas prestadores podem cadastrar serviços")
    if not db.get(models.Categoria, dados.categoria_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoria não encontrada")

    servico = models.Servico(**dados.model_dump(), prestador_id=prestador_id)
    db.add(servico)
    db.commit()
    db.refresh(servico)
    return servico


@router.get("/servicos", response_model=list[schemas.ServicoResposta])
def listar_servicos(
    categoria_id: int | None = None,
    cidade: str | None = None,
    db: Session = Depends(get_db),
):
    """Busca de serviços. Os filtros são opcionais: /servicos?categoria_id=1&cidade=Recife"""
    consulta = select(models.Servico).join(models.Servico.prestador)
    if categoria_id is not None:
        consulta = consulta.where(models.Servico.categoria_id == categoria_id)
    if cidade:
        consulta = consulta.where(models.Usuario.cidade.ilike(cidade))
    return db.scalars(consulta.order_by(models.Servico.criado_em.desc())).all()


@router.get("/servicos/{servico_id}", response_model=schemas.ServicoResposta)
def buscar_servico(servico_id: int, db: Session = Depends(get_db)):
    servico = db.get(models.Servico, servico_id)
    if not servico:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serviço não encontrado")
    return servico


@router.post(
    "/servicos/{servico_id}/fotos",
    response_model=schemas.FotoResposta,
    status_code=status.HTTP_201_CREATED,
)
async def enviar_foto(
    servico_id: int,
    arquivo: UploadFile = File(..., description="Imagem JPG, PNG ou WEBP de até 5 MB"),
    legenda: str | None = Form(None),
    db: Session = Depends(get_db),
):
    servico = db.get(models.Servico, servico_id)
    if not servico:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serviço não encontrado")

    # Nunca confie no arquivo que o usuário manda: validamos tipo e tamanho
    extensao = TIPOS_IMAGEM_PERMITIDOS.get(arquivo.content_type)
    if not extensao:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Envie uma imagem JPG, PNG ou WEBP")
    conteudo = await arquivo.read()
    if len(conteudo) > TAMANHO_MAXIMO:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Imagem maior que 5 MB")

    # Geramos um nome aleatório (uuid) em vez de usar o nome original do arquivo,
    # para evitar nomes repetidos e nomes maliciosos como "../../arquivo".
    PASTA_UPLOADS.mkdir(exist_ok=True)
    nome_arquivo = f"{uuid.uuid4().hex}{extensao}"
    (PASTA_UPLOADS / nome_arquivo).write_bytes(conteudo)

    foto = models.FotoTrabalho(caminho=f"/uploads/{nome_arquivo}", legenda=legenda, servico_id=servico_id)
    db.add(foto)
    db.commit()
    db.refresh(foto)
    return foto
