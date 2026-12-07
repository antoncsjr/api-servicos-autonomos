"""
Timeline da tela de Início: "o que os prestadores da sua cidade fizeram recentemente".

Cada item é um SERVIÇO que ganhou foto de trabalho, do mais recente para o mais antigo.
Por que agrupar por serviço e não mostrar foto por foto? Se um prestador postar
10 fotos de uma vez, a timeline viraria só dele. Agrupando, ele aparece uma vez,
com as fotos todas no mesmo cartão.

Pública como a busca: ver trabalhos não exige login (o app manda a cidade de quem
está logado, mas qualquer um poderia ver a vitrine de uma cidade).
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import cidades, models, schemas
from app.database import get_db

router = APIRouter(tags=["Timeline"])


@router.get("/timeline", response_model=list[schemas.ItemTimeline])
def timeline(
    cidade: str | None = Query(None, description="Só trabalhos de prestadores desta cidade"),
    uf: str | None = Query(None, min_length=2, max_length=2, description="E deste estado. Ex.: PE"),
    limite: int = Query(20, ge=1, le=50, description="Quantos itens por página"),
    pagina: int = Query(1, ge=1, description="Página 1 = os mais recentes"),
    db: Session = Depends(get_db),
):
    """
    Exemplo: /timeline?cidade=Recife&pagina=1

    Paginação: o app pede a página 1 ao abrir e a 2, 3... quando a pessoa rola até
    o fim. Assim o celular não baixa a timeline inteira de uma vez.
    """
    # Subconsulta: para cada serviço, a data da foto mais NOVA. Em SQL:
    #   SELECT servico_id, MAX(enviada_em) AS ultima FROM fotos_trabalho GROUP BY servico_id
    ultima = func.max(models.FotoTrabalho.enviada_em).label("ultima")
    fotos_por_servico = (
        select(models.FotoTrabalho.servico_id, ultima)
        .group_by(models.FotoTrabalho.servico_id)
        .subquery()
    )

    consulta = (
        select(models.Servico, fotos_por_servico.c.ultima)
        # JOIN com a subconsulta: serviço SEM foto fica de fora (não tem o que mostrar)
        .join(fotos_por_servico, fotos_por_servico.c.servico_id == models.Servico.id)
        .join(models.Servico.prestador)
        .where(
            models.Servico.ativo.is_(True),
            models.Usuario.anonimizado_em.is_(None),
        )
        .order_by(fotos_por_servico.c.ultima.desc(), models.Servico.id.desc())
        .limit(limite)
        .offset((pagina - 1) * limite)  # página 2 pula os 20 primeiros, e assim por diante
    )
    if cidade and cidade.strip():
        consulta = consulta.where(models.Usuario.cidade.ilike(cidades.para_filtro(cidade, uf)))
    if uf:
        consulta = consulta.where(models.Usuario.uf == uf.upper())

    return [
        schemas.ItemTimeline(
            servico=schemas.ServicoResposta.model_validate(servico),  # objeto do banco -> schema
            ultima_foto_em=ultima_foto,
        )
        for servico, ultima_foto in db.execute(consulta).all()
    ]
