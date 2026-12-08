"""
Agenda do profissional (as regras ficam em app/agenda.py).

- GET/PUT /me/agenda                    -> o profissional vê e monta a agenda dele
- GET     /prestadores/{id}/horarios-livres -> o cliente vê os horários livres (público)
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import agenda, models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.routers.prestadores import buscar_prestador_publico

router = APIRouter(tags=["Agenda"])


def agenda_de(db: Session, usuario_id: int) -> schemas.AgendaDados:
    padrao = db.scalar(
        select(models.HorarioAtendimento).where(models.HorarioAtendimento.usuario_id == usuario_id).limit(1)
    )
    # Só os dias de hoje em diante: os passados não interessam mais
    dias = db.scalars(
        select(models.DiaAtendimento)
        .where(models.DiaAtendimento.usuario_id == usuario_id, models.DiaAtendimento.data >= datetime.now().date())
        .order_by(models.DiaAtendimento.data)
    ).all()
    return schemas.AgendaDados(
        padrao=schemas.HorarioDoDia.model_validate(padrao) if padrao else None,
        dias=[schemas.DiaDaAgenda.model_validate(d) for d in dias],
    )


@router.get("/me/agenda", response_model=schemas.AgendaDados, tags=["Minha conta"])
def minha_agenda(eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    return agenda_de(db, eu.id)


def _colunas(horario: schemas.HorarioDoDia) -> dict:
    return {
        "inicio_min": horario.inicio, "fim_min": horario.fim,
        "pausa_inicio_min": horario.pausa_inicio, "pausa_fim_min": horario.pausa_fim,
    }


@router.put("/me/agenda", response_model=schemas.AgendaDados, tags=["Minha conta"])
def salvar_agenda(
    dados: schemas.AgendaDados,
    eu: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    PUT = substitui a agenda inteira. Mandar "padrao" vazio DESLIGA a agenda:
    o cliente volta a poder escolher qualquer horário.
    Pedidos já feitos não mudam: a agenda vale para os pedidos NOVOS.
    """
    hoje = datetime.now().date()
    limite = hoje + timedelta(days=agenda.DIAS_MAXIMOS_NA_AGENDA)
    if any(dia.data > limite for dia in dados.dias):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Dá para marcar dias até {agenda.DIAS_MAXIMOS_NA_AGENDA} dias para a frente.",
        )
    db.execute(delete(models.HorarioAtendimento).where(models.HorarioAtendimento.usuario_id == eu.id))
    db.execute(delete(models.DiaAtendimento).where(models.DiaAtendimento.usuario_id == eu.id))
    if dados.padrao is not None:
        db.add(models.HorarioAtendimento(usuario_id=eu.id, **_colunas(dados.padrao)))
    # Dias que já passaram não têm uso: só os de hoje em diante são guardados
    for dia in dados.dias:
        if dia.data >= hoje:
            db.add(models.DiaAtendimento(usuario_id=eu.id, data=dia.data, **_colunas(dia)))
    db.commit()
    return agenda_de(db, eu.id)


@router.get("/prestadores/{prestador_id}/horarios-livres", response_model=schemas.HorariosLivres, tags=["Perfil do prestador"])
def horarios_livres(
    prestador_id: int,
    servico_id: int | None = Query(None, description="O anúncio escolhido: só aparecem os horários em que ele cabe"),
    db: Session = Depends(get_db),
):
    """
    Os horários livres dos próximos 60 dias (a partir de amanhã), só nos dias
    que o profissional marcou no calendário, de 30 em 30 minutos ("08:00", "08:30"...).
    Com servico_id, só os começos em que o trabalho CABE INTEIRO (ex.: um
    serviço de dia inteiro só pode começar de manhã cedo).
    Pública, como o perfil: mostra só "livre", nunca de quem é o pedido que ocupa.
    """
    prestador = buscar_prestador_publico(prestador_id, db)
    duracao = None
    if servico_id is not None:
        servico = db.get(models.Servico, servico_id)
        if not servico or servico.prestador_id != prestador.id or not servico.ativo or servico.excluido_em:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Serviço não encontrado")
        duracao = servico.duracao_minutos
    if not agenda.tem_agenda(db, prestador.id):
        # Sem agenda, o cliente escolhe a hora; mas as que já foram pedidas
        # (esperando resposta ou aceitas) vêm marcadas como reservadas
        return schemas.HorariosLivres(
            tem_agenda=False,
            dias=[],
            reservados=[
                schemas.DiaLivre(data=dia, horarios=[agenda.texto_hora(m) for m in minutos])
                for dia, minutos in agenda.horarios_reservados(db, prestador.id, duracao)
            ],
        )
    return schemas.HorariosLivres(
        tem_agenda=True,
        dias=[
            schemas.DiaLivre(data=dia, horarios=[agenda.texto_hora(m) for m in minutos])
            for dia, minutos in agenda.horarios_livres(db, prestador.id, duracao)
        ],
    )
