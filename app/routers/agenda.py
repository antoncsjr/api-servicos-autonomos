"""
Agenda do profissional (as regras ficam em app/agenda.py).

- GET/PUT /me/agenda                    -> o profissional vê e monta a agenda dele
- GET     /prestadores/{id}/horarios-livres -> o cliente vê os horários livres (público)
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import agenda, models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.routers.prestadores import buscar_prestador_publico

router = APIRouter(tags=["Agenda"])


def agenda_de(db: Session, usuario_id: int) -> schemas.AgendaDados:
    faixas = db.scalars(
        select(models.HorarioAtendimento)
        .where(models.HorarioAtendimento.usuario_id == usuario_id)
        .order_by(models.HorarioAtendimento.hora_inicio)
    ).all()
    # Só os dias de hoje em diante: os passados não interessam mais
    dias = db.scalars(
        select(models.DiaAtendimento.data)
        .where(models.DiaAtendimento.usuario_id == usuario_id, models.DiaAtendimento.data >= datetime.now().date())
        .order_by(models.DiaAtendimento.data)
    ).all()
    return schemas.AgendaDados(faixas=[schemas.FaixaAgenda.model_validate(f) for f in faixas], dias=dias)


@router.get("/me/agenda", response_model=schemas.AgendaDados, tags=["Minha conta"])
def minha_agenda(eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    return agenda_de(db, eu.id)


@router.put("/me/agenda", response_model=schemas.AgendaDados, tags=["Minha conta"])
def salvar_agenda(
    dados: schemas.AgendaDados,
    eu: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    PUT = substitui a agenda inteira. Mandar "faixas" vazia DESLIGA a agenda:
    o cliente volta a poder escolher qualquer horário.
    Pedidos já feitos não mudam: a agenda vale para os pedidos NOVOS.
    """
    hoje = datetime.now().date()
    limite = hoje + timedelta(days=agenda.DIAS_MAXIMOS_NA_AGENDA)
    if any(dia > limite for dia in dados.dias):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Dá para marcar dias até {agenda.DIAS_MAXIMOS_NA_AGENDA} dias para a frente.",
        )
    db.execute(delete(models.HorarioAtendimento).where(models.HorarioAtendimento.usuario_id == eu.id))
    db.execute(delete(models.DiaAtendimento).where(models.DiaAtendimento.usuario_id == eu.id))
    for faixa in dados.faixas:
        db.add(models.HorarioAtendimento(usuario_id=eu.id, hora_inicio=faixa.inicio, hora_fim=faixa.fim))
    # Dias que já passaram não têm uso: só os de hoje em diante são guardados
    for dia in dados.dias:
        if dia >= hoje:
            db.add(models.DiaAtendimento(usuario_id=eu.id, data=dia))
    db.commit()
    return agenda_de(db, eu.id)


@router.get("/prestadores/{prestador_id}/horarios-livres", response_model=schemas.HorariosLivres, tags=["Perfil do prestador"])
def horarios_livres(prestador_id: int, db: Session = Depends(get_db)):
    """
    Os horários livres dos próximos 60 dias (a partir de amanhã), só nos dias
    que o profissional marcou no calendário.
    Pública, como o perfil: mostra só "livre", nunca de quem é o pedido que ocupa.
    """
    prestador = buscar_prestador_publico(prestador_id, db)
    if not agenda.tem_agenda(db, prestador.id):
        return schemas.HorariosLivres(tem_agenda=False, dias=[])
    return schemas.HorariosLivres(
        tem_agenda=True,
        dias=[schemas.DiaLivre(data=dia, horas=horas) for dia, horas in agenda.horarios_livres(db, prestador.id)],
    )
