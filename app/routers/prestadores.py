"""
Perfil do prestador: a "vitrine" dele no app.

- GET    /prestadores/{id}  -> perfil completo, público (é o que o cliente vê)
- PUT    /me/foto-perfil    -> qualquer usuário (cliente ou prestador) envia ou troca a foto
- DELETE /me/foto-perfil    -> remove a foto
- GET    /me/servicos       -> o prestador vê TODOS os serviços dele, inclusive os desativados
- GET/PUT/DELETE /me/localizacao -> liga/desliga a busca "perto de mim" para o perfil
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import arquivos, models, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.distancia import arredondar
from app.security import agora_utc

router = APIRouter(tags=["Perfil do prestador"])

QUANTIDADE_ULTIMAS_AVALIACOES = 5


def buscar_prestador_publico(prestador_id: int, db: Session) -> models.Usuario:
    """
    Prestador que pode aparecer publicamente: quem oferece pelo menos um serviço.
    Quem só contrata não tem vitrine, e quem excluiu a conta (LGPD) some do app:
    os dois casos dão 404.
    """
    usuario = db.get(models.Usuario, prestador_id)
    if (
        not usuario
        or not usuario.oferece_servicos
        or usuario.anonimizado_em is not None
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prestador não encontrado")
    return usuario


def contar_pontos_fortes(prestador_id: int, db: Session) -> list[schemas.ContagemPontoForte]:
    """
    Quantas vezes cada ponto forte foi marcado, com GROUP BY. Em SQL:
      SELECT ponto_forte, COUNT(*) AS quantidade
      FROM avaliacao_pontos_fortes
      JOIN avaliacoes ON ... JOIN pedidos ON ...
      WHERE pedidos.prestador_id = :prestador_id
      GROUP BY ponto_forte
      ORDER BY quantidade DESC
    """
    quantidade = func.count().label("quantidade")
    contagem = db.execute(
        select(models.AvaliacaoPontoForte.ponto_forte, quantidade)
        .join(models.AvaliacaoPontoForte.avaliacao)
        .join(models.Avaliacao.pedido)
        .where(models.Pedido.prestador_id == prestador_id)
        .group_by(models.AvaliacaoPontoForte.ponto_forte)
        .order_by(quantidade.desc(), models.AvaliacaoPontoForte.ponto_forte)
    ).all()
    return [schemas.ContagemPontoForte(ponto_forte=ponto, quantidade=qtd) for ponto, qtd in contagem]


def contar_visita(db: Session, prestador_id: int) -> None:
    """+1 na contagem de hoje. Só o número: quem visitou não é guardado."""
    hoje = datetime.now().date()
    visita = db.scalar(select(models.VisitaPerfil).where(
        models.VisitaPerfil.prestador_id == prestador_id, models.VisitaPerfil.dia == hoje,
    ))
    if visita is None:
        db.add(models.VisitaPerfil(prestador_id=prestador_id, dia=hoje, total=1))
    else:
        visita.total += 1
    try:
        db.commit()
    except IntegrityError:
        # Duas visitas no MESMO instante criaram o dia juntas: uma só conta. Sem drama.
        db.rollback()


@router.get("/prestadores/{prestador_id}", response_model=schemas.PerfilPrestador)
def perfil_do_prestador(prestador_id: int, contar: bool = True, db: Session = Depends(get_db)):
    """Tudo o que a tela de perfil do app mostra, numa chamada só.

    contar=false: o app manda quando o PRÓPRIO profissional abre o perfil dele
    ("Ver meu perfil público"), para não inflar as visitas do painel.
    """
    prestador = buscar_prestador_publico(prestador_id, db)
    if contar:
        contar_visita(db, prestador.id)

    servicos_ativos = db.scalars(
        select(models.Servico)
        .where(models.Servico.prestador_id == prestador.id, models.Servico.ativo.is_(True))
        .order_by(models.Servico.criado_em.desc(), models.Servico.id.desc())
    ).all()

    # .limit(5): o banco já devolve só as 5 mais recentes, em vez de carregar
    # todas e jogar fora o resto no Python
    ultimas_avaliacoes = db.scalars(
        select(models.Avaliacao)
        .join(models.Avaliacao.pedido)
        .where(models.Pedido.prestador_id == prestador.id)
        .order_by(models.Avaliacao.criado_em.desc(), models.Avaliacao.id.desc())
        .limit(QUANTIDADE_ULTIMAS_AVALIACOES)
    ).all()

    # Desistências: pedidos que ele ACEITOU e depois cancelou (o cliente ficou sem
    # o serviço). Recusar um pedido novo não conta: dizer "não posso" logo de
    # cara é honesto. Só os últimos 12 meses, para um imprevisto antigo não
    # marcar o profissional para sempre.
    desistencias = db.scalar(
        select(func.count(models.Pedido.id)).where(
            models.Pedido.prestador_id == prestador.id,
            models.Pedido.status == models.StatusPedido.CANCELADO,
            models.Pedido.cancelado_por == "prestador",
            models.Pedido.atualizado_em >= agora_utc() - timedelta(days=365),
        )
    )

    # Montamos a resposta juntando os dados do prestador com o que buscamos à parte
    return schemas.PerfilPrestador(
        id=prestador.id,
        nome=prestador.nome,
        cidade=prestador.cidade,
        uf=prestador.uf,
        bio=prestador.bio,
        foto_perfil=prestador.foto_perfil,
        criado_em=prestador.criado_em,
        media_avaliacoes=prestador.media_avaliacoes,
        total_avaliacoes=prestador.total_avaliacoes,
        servicos_concluidos=prestador.servicos_concluidos,
        desistencias_12_meses=desistencias,
        pontos_fortes=contar_pontos_fortes(prestador.id, db),
        atende_em=[schemas.CidadeUF.model_construct(cidade=a.cidade, uf=a.uf) for a in prestador.areas_atendimento],
        bairros_atendidos=prestador.bairros_atendidos,
        verificado=prestador.verificado,
        servicos=[schemas.ServicoNoPerfil.model_validate(s) for s in servicos_ativos],
        ultimas_avaliacoes=[schemas.AvaliacaoResposta.model_validate(a) for a in ultimas_avaliacoes],
    )


# Foto de perfil: vale para TODOS (cliente e prestador). O cliente também tem
# o próprio perfil no app, e o prestador gosta de ver o rosto de quem está contratando.
@router.put("/me/foto-perfil", response_model=schemas.UsuarioResposta, tags=["Minha conta"])
async def enviar_foto_perfil(
    arquivo: UploadFile = File(..., description="Imagem JPG, PNG ou WEBP de até 5 MB"),
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    PUT (e não POST) porque SUBSTITUI: cada pessoa tem uma foto só.
    Mandar de novo troca a foto, e a antiga é apagada do disco.
    """
    novo_caminho = await arquivos.salvar_imagem(arquivo)
    caminho_antigo = usuario.foto_perfil

    usuario.foto_perfil = novo_caminho
    db.commit()
    # Só apagamos a antiga DEPOIS de gravar a nova no banco: se algo der errado
    # no meio do caminho, a pessoa não fica sem foto nenhuma.
    arquivos.apagar_imagem(caminho_antigo)
    db.refresh(usuario)
    return usuario


@router.delete("/me/foto-perfil", status_code=status.HTTP_204_NO_CONTENT, tags=["Minha conta"])
def remover_foto_perfil(
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    arquivos.apagar_imagem(usuario.foto_perfil)
    usuario.foto_perfil = None
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me/servicos", response_model=list[schemas.ServicoResposta])
def meus_servicos(
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Tela "Meus serviços" do prestador: mostra também os desativados, para ele poder reativar."""
    return db.scalars(
        select(models.Servico)
        .where(models.Servico.prestador_id == prestador.id, models.Servico.excluido_em.is_(None))
        .order_by(models.Servico.criado_em.desc(), models.Servico.id.desc())
    ).all()


# ---------- Onde atendo ----------
def area_de(usuario: models.Usuario) -> schemas.AreaAtendimentoDados:
    # model_construct: os dados já vêm validados do banco, não precisa conferir no IBGE de novo
    return schemas.AreaAtendimentoDados.model_construct(
        cidades=[schemas.CidadeUF.model_construct(cidade=a.cidade, uf=a.uf) for a in usuario.areas_atendimento],
        bairros_atendidos=usuario.bairros_atendidos,
    )


@router.get("/me/area-atendimento", response_model=schemas.AreaAtendimentoDados, tags=["Minha conta"])
def minha_area_de_atendimento(usuario: models.Usuario = Depends(get_usuario_atual)):
    return area_de(usuario)


@router.put("/me/area-atendimento", response_model=schemas.AreaAtendimentoDados, tags=["Minha conta"])
def definir_area_de_atendimento(
    dados: schemas.AreaAtendimentoDados,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    PUT = SUBSTITUI a lista inteira (o app manda sempre a lista completa).
    A cidade onde a pessoa mora já conta sozinha: se vier na lista, é ignorada.
    Cidades repetidas também viram uma só.
    """
    # As que já existiam são REAPROVEITADAS: apagar e criar de novo a mesma
    # cidade no mesmo salvamento bateria na regra "cidade única por pessoa"
    existentes = {(a.cidade, a.uf): a for a in usuario.areas_atendimento}
    vistas = {(usuario.cidade, usuario.uf)}
    novas = []
    for item in dados.cidades:
        chave = (item.cidade, item.uf)
        if chave not in vistas:
            vistas.add(chave)
            novas.append(existentes.get(chave) or models.AreaAtendimento(cidade=item.cidade, uf=item.uf))
    # "delete-orphan": as que saíram da lista são apagadas do banco sozinhas
    usuario.areas_atendimento = novas
    usuario.bairros_atendidos = dados.bairros_atendidos
    db.commit()
    db.refresh(usuario)
    return area_de(usuario)


# ---------- Localização (busca "perto de mim") ----------
def localizacao_de(usuario: models.Usuario) -> schemas.LocalizacaoResposta:
    return schemas.LocalizacaoResposta(
        latitude=usuario.latitude, longitude=usuario.longitude, atualizada_em=usuario.localizacao_em,
    )


@router.get("/me/localizacao", response_model=schemas.LocalizacaoResposta, tags=["Minha conta"])
def minha_localizacao(usuario: models.Usuario = Depends(get_usuario_atual)):
    return localizacao_de(usuario)


@router.put("/me/localizacao", response_model=schemas.LocalizacaoResposta, tags=["Minha conta"])
def definir_minha_localizacao(
    dados: schemas.LocalizacaoDados,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O profissional ATIVA a busca por distância: o app manda a posição do GPS
    (só quando a pessoa toca no botão, nunca sozinho, nem em segundo plano).

    Guardamos ARREDONDADA a ~1 km (app/distancia.py): mesmo que alguém descubra
    o valor, ele aponta para uma área do bairro, não para a casa.
    """
    usuario.latitude = arredondar(dados.latitude)
    usuario.longitude = arredondar(dados.longitude)
    usuario.localizacao_em = agora_utc()
    db.commit()
    return localizacao_de(usuario)


@router.delete("/me/localizacao", status_code=status.HTTP_204_NO_CONTENT, tags=["Minha conta"])
def apagar_minha_localizacao(
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Desliga: a localização é APAGADA (não fica guardada "escondida") e o perfil sai da busca por distância."""
    usuario.latitude = None
    usuario.longitude = None
    usuario.localizacao_em = None
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
