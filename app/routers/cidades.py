"""
Lista de cidades de um estado (IBGE), para o app mostrar na hora de escolher.

Pública (sem login): o cadastro precisa dela ANTES de a conta existir.
Não tem dado pessoal nenhum: é a mesma lista que o IBGE publica.
"""
from fastapi import APIRouter, Query

from app import cidades, schemas

router = APIRouter(tags=["Cidades"])


@router.get("/cidades", response_model=list[schemas.CidadeResposta])
def listar_cidades(
    uf: schemas.UF = Query(description="Sigla do estado. Ex.: SP"),
    q: str | None = Query(None, max_length=60, description="Parte do nome, sem precisar de acento. Ex.: sao"),
):
    """
    Exemplos: /cidades?uf=SP (as 645 de São Paulo) | /cidades?uf=SP&q=campinas
    O app baixa a lista do estado uma vez e filtra no celular enquanto a pessoa digita.
    """
    return [schemas.CidadeResposta(id=codigo, nome=nome, uf=uf) for codigo, nome in cidades.listar(uf, q)]
