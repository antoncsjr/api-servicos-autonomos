"""
Endpoints de serviços oferecidos pelos prestadores e das fotos de trabalhos.

Rotas de LEITURA (listar/buscar) são públicas: qualquer um pode ver os serviços.
Rotas de ESCRITA exigem login como prestador, e o prestador é descoberto pelo
token, nunca por um id enviado na requisição. Assim ninguém age em nome de outro.
"""
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import arquivos, cidades, models, moderacao, schemas
from app.database import get_db, sem_acento
from app.distancia import arredondar, distancia_km
from app.dependencias import exigir_cadastro_completo, get_usuario_atual
from app.security import agora_utc

router = APIRouter(tags=["Serviços"])


@router.post("/servicos", response_model=schemas.ServicoResposta, status_code=status.HTTP_201_CREATED)
def criar_servico(
    dados: schemas.ServicoCriar,
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    # Sem cidade/estado, o serviço não apareceria em nenhuma busca por região
    exigir_cadastro_completo(prestador, "anunciar um serviço")
    if not db.get(models.Categoria, dados.categoria_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoria não encontrada")

    servico = models.Servico(**dados.model_dump(), prestador_id=prestador.id)
    db.add(servico)
    db.commit()
    db.refresh(servico)
    return servico


def contem(coluna, palavra: str):
    """
    "A coluna contém a palavra", sem ligar para maiúsculas NEM para acentos
    ("joao" acha "João"; "eletrica" acha "Elétrica"). Veja sem_acento em database.py.
    Escapamos % e _ porque no LIKE eles são "curingas": sem isso, buscar "100%"
    viraria "100 seguido de qualquer coisa".
    """
    palavra = sem_acento(palavra)
    escapada = palavra.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return func.sem_acento(coluna).like(f"%{escapada}%", escape="\\")


@router.get("/servicos", response_model=list[schemas.ServicoResposta])
def listar_servicos(
    q: str | None = Query(None, max_length=100, description="Palavras-chave. Ex.: pintura parede"),
    categoria_id: int | None = None,
    cidade: str | None = None,
    uf: str | None = Query(None, min_length=2, max_length=2, description="Sigla do estado. Ex.: PE"),
    regiao: Literal["norte", "nordeste", "centro_oeste", "sudeste", "sul"] | None = Query(
        None, description="Região do Brasil (IBGE): todos os estados dela",
    ),
    preco_min: Decimal | None = Query(None, ge=0, description="Preço mínimo, em reais"),
    preco_max: Decimal | None = Query(None, ge=0, description="Preço máximo, em reais"),
    nota_minima: float | None = Query(None, ge=1, le=5, description="Só prestadores com média a partir desta"),
    verificados: bool = Query(False, description="true = só profissionais com o selo de verificado"),
    perto_lat: float | None = Query(None, ge=-90, le=90, description="Perto de mim: latitude de quem busca"),
    perto_lon: float | None = Query(None, ge=-180, le=180, description="Perto de mim: longitude de quem busca"),
    raio_km: float | None = Query(None, gt=0, le=200, description="Perto de mim: até quantos km"),
    ordenar: Literal[
        "recentes", "melhor_avaliados", "mais_avaliados", "menor_preco", "maior_preco", "mais_perto",
    ] = "recentes",
    limite: int = Query(20, ge=1, le=50, description="Quantos serviços por página"),
    pagina: int = Query(1, ge=1, description="Página 1 = os primeiros"),
    db: Session = Depends(get_db),
):
    """
    Busca de serviços. Todos os filtros são opcionais:
    /servicos?q=pintura&cidade=Recife&uf=PE&ordenar=melhor_avaliados&pagina=2

    Paginação (como na timeline): vêm no máximo 20 por vez. O app pede a página 2,
    3... quando a pessoa rola até o fim. Veio MENOS que o limite? Acabou a lista.

    Palavras-chave (q): CADA palavra precisa aparecer em algum lugar do serviço
    (título, descrição, categoria ou nome do prestador). Assim dá para achar
    pelo NOME do profissional ("joão") ou pelo serviço ("chuveiro"). Assim "pintura parede"
    acha "Pintura de parede", mas não acha "Pintura de carro".

    Perto de mim (perto_lat + perto_lon + raio_km, sempre os três juntos): só
    profissionais que ATIVARAM a localização e estão até raio_km de distância.
    Cada resultado vem com distancia_km. A posição de quem busca NÃO é guardada
    (nem no registro de acessos, que só tem data, IP e porta).
    """
    perto = (perto_lat, perto_lon, raio_km)
    if any(v is not None for v in perto) and None in perto:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Para buscar perto de você, envie perto_lat, perto_lon e raio_km",
        )
    busca_por_distancia = raio_km is not None
    if ordenar == "mais_perto" and not busca_por_distancia:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Para ordenar por distância, ative a busca perto de você",
        )
    if busca_por_distancia:
        # Arredondamos também quem busca: a conta usa a mesma precisão de ~1 km
        perto_lat, perto_lon = arredondar(perto_lat), arredondar(perto_lon)

    consulta = (
        select(models.Servico)
        .join(models.Servico.prestador)
        .join(models.Servico.categoria)
        .where(
            models.Usuario.anonimizado_em.is_(None),  # some quem excluiu a conta
            models.Servico.ativo.is_(True),  # some o que o prestador desativou
        )
    )
    for palavra in (q or "").split():
        consulta = consulta.where(or_(
            contem(models.Servico.titulo, palavra),
            contem(models.Servico.descricao, palavra),
            contem(models.Categoria.nome, palavra),
            contem(models.Usuario.nome, palavra),
        ))
    if categoria_id is not None:
        consulta = consulta.where(models.Servico.categoria_id == categoria_id)
    # Quem MORA na cidade ou marcou que ATENDE nela (app/cidades.py)
    onde = cidades.filtro_de_regiao(cidade, uf, regiao)
    if onde is not None:
        consulta = consulta.where(onde)
    if preco_min is not None:
        consulta = consulta.where(models.Servico.preco >= preco_min)
    if preco_max is not None:
        consulta = consulta.where(models.Servico.preco <= preco_max)
    if nota_minima is not None:
        # Quem ainda não tem avaliação (média vazia) fica de fora deste filtro
        consulta = consulta.where(models.Usuario.media_avaliacoes >= nota_minima)

    if verificados:
        consulta = consulta.where(models.Usuario.verificado_em.is_not(None))

    # A conta da distância é feita DENTRO do banco (função registrada em database.py),
    # para o filtro e a ordem funcionarem junto com a paginação
    distancia = func.distancia_km(models.Usuario.latitude, models.Usuario.longitude, perto_lat, perto_lon)
    if busca_por_distancia:
        consulta = consulta.where(models.Usuario.latitude.is_not(None), distancia <= raio_km)

    if ordenar == "mais_perto":
        consulta = consulta.order_by(distancia.asc(), models.Servico.id.desc())
    elif ordenar == "menor_preco":
        consulta = consulta.order_by(models.Servico.preco.asc(), models.Servico.id.desc())
    elif ordenar == "maior_preco":
        consulta = consulta.order_by(models.Servico.preco.desc(), models.Servico.id.desc())
    elif ordenar == "mais_avaliados":
        consulta = consulta.order_by(
            models.Usuario.total_avaliacoes.desc(),
            models.Usuario.media_avaliacoes.desc().nulls_last(),
            models.Servico.id.desc(),
        )
    elif ordenar == "melhor_avaliados":
        # nulls_last: prestadores ainda sem avaliação vão para o fim da lista
        consulta = consulta.order_by(
            models.Usuario.media_avaliacoes.desc().nulls_last(),
            models.Usuario.total_avaliacoes.desc(),  # desempate: quem tem mais avaliações
            # Último desempate pelo id: com paginação, a ordem PRECISA ser sempre a
            # mesma, senão um serviço poderia aparecer em duas páginas (ou em nenhuma)
            models.Servico.id.desc(),
        )
    else:
        consulta = consulta.order_by(models.Servico.criado_em.desc(), models.Servico.id.desc())
    consulta = consulta.limit(limite).offset((pagina - 1) * limite)
    servicos = db.scalars(consulta).all()
    if busca_por_distancia:
        # Só para a resposta (não é coluna do banco). Arredondado: "a 3,2 km"
        for servico in servicos:
            p = servico.prestador
            servico.distancia_km = round(distancia_km(p.latitude, p.longitude, perto_lat, perto_lon), 1)
    return servicos


@router.get("/servicos/{servico_id}", response_model=schemas.ServicoResposta)
def buscar_servico(servico_id: int, db: Session = Depends(get_db)):
    return buscar_servico_disponivel(servico_id, db)


def buscar_servico_disponivel(servico_id: int, db: Session) -> models.Servico:
    """
    Serviço que pode ser visto e contratado: existe, está ativo e o prestador
    não excluiu a conta. Usado também na criação de pedidos.
    """
    servico = db.get(models.Servico, servico_id)
    if not servico or not servico.ativo or servico.prestador.anonimizado_em is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serviço não encontrado")
    return servico


def buscar_servico_do_prestador(servico_id: int, prestador: models.Usuario, db: Session) -> models.Servico:
    """
    Serviço que o prestador logado pode ALTERAR (regra de "dono").
    Aqui o serviço pode estar desativado: é assim que o dono consegue reativar.
    """
    servico = db.get(models.Servico, servico_id)
    # Excluído = não existe mais para ninguém, nem para o dono (não dá para reativar)
    if not servico or servico.excluido_em is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Serviço não encontrado")
    if servico.prestador_id != prestador.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Este serviço não é seu")
    return servico


@router.patch("/servicos/{servico_id}", response_model=schemas.ServicoResposta)
def editar_servico(
    servico_id: int,
    dados: schemas.ServicoAtualizar,
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Muda só o que for enviado. Ex.: {"preco": "90.00"} ou {"ativo": false}.

    Mudar o preço NÃO afeta pedidos já feitos: cada pedido guardou o preço
    da época em preco_no_pedido.
    """
    servico = buscar_servico_do_prestador(servico_id, prestador, db)
    # exclude_unset: só os campos que o prestador ENVIOU (os outros não mudam)
    alteracoes = dados.model_dump(exclude_unset=True)

    if "categoria_id" in alteracoes and not db.get(models.Categoria, alteracoes["categoria_id"]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Categoria não encontrada")

    for campo, valor in alteracoes.items():
        setattr(servico, campo, valor)
    db.commit()
    db.refresh(servico)
    return servico


# Pedidos que ainda estão "vivos": enquanto existir um destes, o anúncio fica
STATUS_EM_ABERTO = (
    models.StatusPedido.PENDENTE,
    models.StatusPedido.ACEITO,
    models.StatusPedido.EM_ANDAMENTO,
    models.StatusPedido.AGUARDANDO_CONFIRMACAO,
    models.StatusPedido.EM_DISPUTA,
)


@router.delete("/servicos/{servico_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_servico(
    servico_id: int,
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Exclui o anúncio. Diferente de PAUSAR, não tem volta.

    - Com pedido em aberto (pendente, aceito, em andamento...): recusa (409).
      O cliente desse pedido conta com o serviço; primeiro é preciso terminar
      ou recusar o pedido.
    - Sem NENHUM pedido: apaga de verdade (com as fotos).
    - Com pedidos antigos: as fotos são apagadas e o anúncio é marcado como
      excluído. Ele some de tudo, mas os pedidos antigos continuam mostrando
      o título (o histórico e as provas dos dois lados não podem quebrar).
    """
    servico = buscar_servico_do_prestador(servico_id, prestador, db)

    em_aberto = db.scalar(
        select(func.count(models.Pedido.id)).where(
            models.Pedido.servico_id == servico.id, models.Pedido.status.in_(STATUS_EM_ABERTO)
        )
    )
    if em_aberto:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Este anúncio tem pedidos em andamento. Termine ou recuse esses pedidos antes de excluir. "
            "Enquanto isso, você pode pausar o anúncio.",
        )

    caminhos = [foto.caminho for foto in servico.fotos]
    teve_pedidos = db.scalar(select(func.count(models.Pedido.id)).where(models.Pedido.servico_id == servico.id))
    if teve_pedidos:
        servico.fotos.clear()  # delete-orphan: apaga as fotos do banco
        servico.ativo = False
        servico.excluido_em = agora_utc()
    else:
        db.delete(servico)
    db.commit()
    # Os arquivos só saem do disco depois que o banco confirmou a exclusão
    for caminho in caminhos:
        arquivos.apagar_imagem(caminho)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/servicos/{servico_id}/fotos",
    response_model=schemas.FotoResposta,
    status_code=status.HTTP_201_CREATED,
)
async def enviar_foto(
    servico_id: int,
    arquivo: UploadFile = File(..., description="Imagem JPG, PNG ou WEBP de até 5 MB"),
    legenda: str | None = Form(None),
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    # Regra de "dono": só quem criou o serviço pode adicionar fotos nele
    buscar_servico_do_prestador(servico_id, prestador, db)
    if moderacao.tem_ofensa(legenda):  # a legenda aparece no portfólio público
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, moderacao.MENSAGEM)

    caminho = await arquivos.salvar_imagem(arquivo)  # valida tipo e tamanho e grava
    foto = models.FotoTrabalho(caminho=caminho, legenda=legenda, servico_id=servico_id)
    db.add(foto)
    db.commit()
    db.refresh(foto)
    return foto


@router.delete("/servicos/{servico_id}/fotos/{foto_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar_foto(
    servico_id: int,
    foto_id: int,
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Foto pode ser apagada de verdade (diferente do serviço): nenhum pedido
    depende dela. Apagamos o registro no banco E o arquivo no disco.
    """
    buscar_servico_do_prestador(servico_id, prestador, db)
    foto = db.get(models.FotoTrabalho, foto_id)
    # Conferimos se a foto é DESTE serviço: sem isso, daria para apagar a foto
    # de outro prestador trocando só o número da foto na URL
    if not foto or foto.servico_id != servico_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto não encontrada")

    db.delete(foto)
    db.commit()
    arquivos.apagar_imagem(foto.caminho)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
