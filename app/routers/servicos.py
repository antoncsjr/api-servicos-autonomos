"""
Endpoints de serviços oferecidos pelos prestadores e das fotos de trabalhos.

Rotas de LEITURA (listar/buscar) são públicas: qualquer um pode ver os serviços.
Rotas de ESCRITA exigem login como prestador, e o prestador é descoberto pelo
token, nunca por um id enviado na requisição. Assim ninguém age em nome de outro.
"""
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.dependencias import get_prestador_atual

router = APIRouter(tags=["Serviços"])

PASTA_UPLOADS = Path("uploads")
TIPOS_IMAGEM_PERMITIDOS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
TAMANHO_MAXIMO = 5 * 1024 * 1024  # 5 MB


@router.post("/servicos", response_model=schemas.ServicoResposta, status_code=status.HTTP_201_CREATED)
def criar_servico(
    dados: schemas.ServicoCriar,
    prestador: models.Usuario = Depends(get_prestador_atual),
    db: Session = Depends(get_db),
):
    if not db.get(models.Categoria, dados.categoria_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoria não encontrada")

    servico = models.Servico(**dados.model_dump(), prestador_id=prestador.id)
    db.add(servico)
    db.commit()
    db.refresh(servico)
    return servico


@router.get("/servicos", response_model=list[schemas.ServicoResposta])
def listar_servicos(
    categoria_id: int | None = None,
    cidade: str | None = None,
    ordenar: Literal["recentes", "melhor_avaliados"] = "recentes",
    db: Session = Depends(get_db),
):
    """
    Busca de serviços. Todos os filtros são opcionais:
    /servicos?categoria_id=1&cidade=Recife&ordenar=melhor_avaliados
    """
    consulta = (
        select(models.Servico)
        .join(models.Servico.prestador)
        .where(models.Usuario.anonimizado_em.is_(None))  # some quem excluiu a conta
    )
    if categoria_id is not None:
        consulta = consulta.where(models.Servico.categoria_id == categoria_id)
    if cidade:
        consulta = consulta.where(models.Usuario.cidade.ilike(cidade))

    if ordenar == "melhor_avaliados":
        # nulls_last: prestadores ainda sem avaliação vão para o fim da lista
        consulta = consulta.order_by(
            models.Usuario.media_avaliacoes.desc().nulls_last(),
            models.Usuario.total_avaliacoes.desc(),  # desempate: quem tem mais avaliações
        )
    else:
        consulta = consulta.order_by(models.Servico.criado_em.desc(), models.Servico.id.desc())
    return db.scalars(consulta).all()


@router.get("/servicos/{servico_id}", response_model=schemas.ServicoResposta)
def buscar_servico(servico_id: int, db: Session = Depends(get_db)):
    return buscar_servico_disponivel(servico_id, db)


def buscar_servico_disponivel(servico_id: int, db: Session) -> models.Servico:
    """Serviço que existe E cujo prestador não excluiu a conta. Usado também nos pedidos."""
    servico = db.get(models.Servico, servico_id)
    if not servico or servico.prestador.anonimizado_em is not None:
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
    prestador: models.Usuario = Depends(get_prestador_atual),
    db: Session = Depends(get_db),
):
    servico = db.get(models.Servico, servico_id)
    if not servico:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serviço não encontrado")
    # Regra de "dono": só quem criou o serviço pode adicionar fotos nele
    if servico.prestador_id != prestador.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Este serviço não é seu")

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
