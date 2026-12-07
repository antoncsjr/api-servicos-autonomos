"""
Endpoints de categorias de serviço (ex.: Elétrica, Limpeza, Pintura).

Quem cria categoria? O próprio PRESTADOR, ao cadastrar um serviço que ainda
não tem categoria. Assim o app cresce junto com os profissionais, sem depender
de alguém da equipe cadastrar tudo antes.

O cuidado é não virar bagunça: "Pintura", "pintura" e "Pintúra" são a MESMA
categoria. Se já existe uma parecida, devolvemos a que existe em vez de criar outra.
"""
import unicodedata

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.dependencias import get_prestador_atual

router = APIRouter(prefix="/categorias", tags=["Categorias"])


def chave_de_comparacao(nome: str) -> str:
    """
    "Elétrica" -> "eletrica". Tira acentos e ignora maiúsculas, só para COMPARAR
    (o nome salvo continua com acento).

    Como tira o acento: NFKD "separa" a letra do acento ("é" vira "e" + "´"),
    e depois jogamos fora os pedacinhos que são só acento (combining).
    """
    separado = unicodedata.normalize("NFKD", nome)
    sem_acento = "".join(c for c in separado if not unicodedata.combining(c))
    return " ".join(sem_acento.casefold().split())


@router.get("", response_model=list[schemas.CategoriaResposta])
def listar_categorias(db: Session = Depends(get_db)):
    return db.scalars(select(models.Categoria).order_by(models.Categoria.nome)).all()


@router.post(
    "",
    response_model=schemas.CategoriaResposta,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Já existia uma categoria com esse nome: ela é devolvida"}},
)
def criar_categoria(
    dados: schemas.CategoriaCriar,
    response: Response,
    # Só prestador logado: cliente não cadastra serviço, então não precisa criar categoria
    _prestador: models.Usuario = Depends(get_prestador_atual),
    db: Session = Depends(get_db),
):
    # A tabela de categorias é pequena (dezenas de linhas), então dá para
    # comparar todas aqui no Python sem pesar.
    chave = chave_de_comparacao(dados.nome)
    for existente in db.scalars(select(models.Categoria)):
        if chave_de_comparacao(existente.nome) == chave:
            # 200 (e não 201): nada foi criado, só devolvemos a que já existia.
            # Para o app tanto faz: ele recebe o id e segue o cadastro do serviço.
            response.status_code = status.HTTP_200_OK
            return existente

    categoria = models.Categoria(nome=dados.nome)
    db.add(categoria)
    db.commit()
    db.refresh(categoria)
    return categoria
