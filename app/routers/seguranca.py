"""
Segurança entre as pessoas: denunciar e bloquear.

- POST   /usuarios/{id}/denunciar    -> avisa a equipe (o denunciado não fica sabendo)
- GET    /me/bloqueios               -> quem eu bloqueei
- PUT    /me/bloqueios/{usuario_id}  -> bloqueia (repetir não faz mal)
- DELETE /me/bloqueios/{usuario_id}  -> desbloqueia
- GET    /admin/denuncias            -> a equipe vê as denúncias (abertas primeiro)
- POST   /admin/denuncias/{id}/analisar -> a equipe registra o que fez

O bloqueio vale para os DOIS lados (veja ha_bloqueio): se a Ana bloqueou o
João, nem ela consegue pedir um serviço dele, nem ele a ela, e nenhum dos dois
manda mensagem para o outro. As outras etapas de um pedido que JÁ existe
(cancelar, contestar, confirmar) continuam funcionando: ninguém fica preso.
"""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import limite, models, schemas
from app.database import get_db
from app.dependencias import get_admin, get_usuario_atual
from app.security import agora_utc

router = APIRouter(tags=["Denúncias e bloqueios"])


def ha_bloqueio(db: Session, pessoa_a: int, pessoa_b: int) -> bool:
    """Alguma das duas bloqueou a outra? (a ordem não importa)"""
    B = models.Bloqueio
    return db.scalar(
        select(B.id).where(
            or_(
                (B.quem_bloqueou_id == pessoa_a) & (B.bloqueado_id == pessoa_b),
                (B.quem_bloqueou_id == pessoa_b) & (B.bloqueado_id == pessoa_a),
            )
        ).limit(1)
    ) is not None


def buscar_outra_pessoa(usuario_id: int, eu: models.Usuario, db: Session) -> models.Usuario:
    if usuario_id == eu.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Você não pode fazer isso com a sua própria conta")
    outra = db.get(models.Usuario, usuario_id)
    if outra is None or outra.anonimizado_em is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado")
    return outra


# ---------- Denunciar ----------
@router.post(
    "/usuarios/{usuario_id}/denunciar", response_model=schemas.DenunciaFeita, status_code=status.HTTP_201_CREATED,
)
def denunciar(
    usuario_id: int,
    dados: schemas.DenunciaCriar,
    eu: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Qualquer pessoa logada pode denunciar outra (ex.: um perfil falso na busca,
    mesmo sem pedido). Para não virar "spam" de denúncias, cada pessoa tem no
    máximo UMA denúncia em aberto contra a mesma outra pessoa.
    """
    denunciado = buscar_outra_pessoa(usuario_id, eu, db)
    # Ninguém precisa denunciar 10 pessoas num dia: acima disso é abuso da ferramenta
    limite.consumir("denuncia", str(eu.id), limite.DENUNCIA_POR_USUARIO)

    if dados.pedido_id is not None:
        # O pedido informado precisa ser entre as DUAS pessoas (senão é 404, como sempre)
        pedido = db.get(models.Pedido, dados.pedido_id)
        if pedido is None or {pedido.cliente_id, pedido.prestador_id} != {eu.id, denunciado.id}:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido não encontrado entre vocês dois")

    em_aberto = db.scalar(
        select(models.Denuncia.id).where(
            models.Denuncia.autor_id == eu.id,
            models.Denuncia.denunciado_id == denunciado.id,
            models.Denuncia.analisada_em.is_(None),
        ).limit(1)
    )
    if em_aberto:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Você já denunciou esta pessoa e a equipe ainda está analisando. Obrigado por avisar!",
        )

    denuncia = models.Denuncia(autor_id=eu.id, denunciado_id=denunciado.id, **dados.model_dump())
    db.add(denuncia)
    db.commit()
    db.refresh(denuncia)
    # De propósito, NINGUÉM é avisado por push: nem o denunciado (sigilo),
    # nem a equipe (ela consulta a fila em /admin/denuncias).
    return denuncia


# ---------- Bloquear ----------
@router.get("/me/bloqueios", response_model=list[schemas.BloqueioResposta])
def meus_bloqueios(eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    return listar_bloqueios(eu, db)


def listar_bloqueios(eu: models.Usuario, db: Session) -> list[schemas.BloqueioResposta]:
    bloqueios = db.scalars(
        select(models.Bloqueio).where(models.Bloqueio.quem_bloqueou_id == eu.id).order_by(models.Bloqueio.id)
    ).all()
    return [
        schemas.BloqueioResposta(usuario_id=b.bloqueado_id, nome=b.bloqueado.nome, bloqueado_em=b.criado_em)
        for b in bloqueios
    ]


@router.put("/me/bloqueios/{usuario_id}", status_code=status.HTTP_204_NO_CONTENT)
def bloquear(usuario_id: int, eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    """PUT: "deixe bloqueado". Repetir não cria outro bloqueio nem dá erro."""
    outra = buscar_outra_pessoa(usuario_id, eu, db)
    ja_bloqueado = db.scalar(
        select(models.Bloqueio.id).where(
            models.Bloqueio.quem_bloqueou_id == eu.id, models.Bloqueio.bloqueado_id == outra.id,
        )
    )
    if not ja_bloqueado:
        db.add(models.Bloqueio(quem_bloqueou_id=eu.id, bloqueado_id=outra.id))
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/me/bloqueios/{usuario_id}", status_code=status.HTTP_204_NO_CONTENT)
def desbloquear(usuario_id: int, eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    """
    Só desfaz o bloqueio que EU fiz. Se a outra pessoa também me bloqueou, o
    dela continua valendo (cada um decide o seu).
    """
    bloqueio = db.scalar(
        select(models.Bloqueio).where(
            models.Bloqueio.quem_bloqueou_id == eu.id, models.Bloqueio.bloqueado_id == usuario_id,
        )
    )
    if bloqueio:
        db.delete(bloqueio)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- Equipe ----------
@router.get("/admin/denuncias", response_model=list[schemas.DenunciaParaEquipe], tags=["Equipe: denúncias"])
def denuncias_para_a_equipe(
    abertas: bool = True,
    admin: models.Usuario = Depends(get_admin),
    db: Session = Depends(get_db),
):
    """?abertas=true (padrão): só as que ninguém analisou, as mais antigas primeiro."""
    consulta = select(models.Denuncia)
    if abertas:
        consulta = consulta.where(models.Denuncia.analisada_em.is_(None))
    denuncias = db.scalars(consulta.order_by(models.Denuncia.criada_em, models.Denuncia.id)).all()

    # Quantas denúncias cada denunciado tem no total (uma consulta só, com GROUP BY)
    ids = {d.denunciado_id for d in denuncias}
    contagem = dict(db.execute(
        select(models.Denuncia.denunciado_id, func.count())
        .where(models.Denuncia.denunciado_id.in_(ids))
        .group_by(models.Denuncia.denunciado_id)
    ).all()) if ids else {}

    return [
        schemas.DenunciaParaEquipe.model_validate(d).model_copy(
            update={"denuncias_contra_essa_pessoa": contagem.get(d.denunciado_id, 0)},
        )
        for d in denuncias
    ]


@router.post(
    "/admin/denuncias/{denuncia_id}/analisar", response_model=schemas.DenunciaParaEquipe,
    tags=["Equipe: denúncias"],
)
def analisar_denuncia(
    denuncia_id: int,
    dados: schemas.AnaliseDenuncia,
    admin: models.Usuario = Depends(get_admin),
    db: Session = Depends(get_db),
):
    denuncia = db.get(models.Denuncia, denuncia_id)
    if denuncia is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Denúncia não encontrada")
    if admin.id in (denuncia.autor_id, denuncia.denunciado_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Você está envolvido nesta denúncia: outra pessoa da equipe precisa analisar")
    if denuncia.analisada_em is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta denúncia já foi analisada")
    denuncia.analisada_em = agora_utc()
    denuncia.analisada_por_id = admin.id
    denuncia.observacao_equipe = dados.observacao.strip()
    db.commit()
    db.refresh(denuncia)
    total = db.scalar(
        select(func.count(models.Denuncia.id)).where(models.Denuncia.denunciado_id == denuncia.denunciado_id)
    )
    return schemas.DenunciaParaEquipe.model_validate(denuncia).model_copy(
        update={"denuncias_contra_essa_pessoa": total},
    )
