"""
Endpoints de pedidos: o cliente solicita um serviço e o prestador responde.

Todas as rotas exigem login. Cada pessoa só enxerga os pedidos em que
ela participa (como cliente ou como prestador).

O passo a passo justo (veja app/regras_pedido.py e app/pagamentos.py):
  1. Prestador aceita        -> o cliente paga (o dinheiro fica RETIDO) e só
                                então o app dele mostra um código de 4 números
  2. Prestador chega no local -> POST /pedidos/{id}/iniciar com o código
  3. Prestador termina        -> PATCH status "aguardando_confirmacao"
  4. Cliente confirma         -> PATCH status "concluido"
     ou contesta              -> POST /pedidos/{id}/contestar com o motivo
     ou não responde no prazo -> concluído sozinho

Combinar o horário: o cliente SUGERE o começo; o prestador pode propor outro
(POST /pedidos/{id}/horario, com a duração) e o cliente aceita ou recusa
(POST /pedidos/{id}/horario/responder). Se o trabalho passar do previsto,
o prestador avisa e estende o tempo (POST /pedidos/{id}/estender).
"""
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, object_session

from app import agenda, arquivos, config, html_publico, models, notificacoes, recibos, schemas
from app.database import get_db
from app.dependencias import exigir_cadastro_completo, get_usuario_atual
from app.pagamentos import calcular_valores, esta_pago, provedor_atual, sincronizar_pagamentos
from app.regras_pedido import (
    CLIENTE, PRESTADOR, ROTA_PROPRIA, Papel, SemPermissao, TransicaoInvalida, papel_no_pedido, validar_transicao,
)
from app.routers.seguranca import ha_bloqueio
from app.routers.servicos import buscar_servico_disponivel
from app.security import agora_utc

router = APIRouter(prefix="/pedidos", tags=["Pedidos"])


def gerar_codigo() -> str:
    """4 números aleatórios, ex.: "0427". secrets (e não random): impossível de prever."""
    return f"{secrets.randbelow(10_000):04d}"


def concluir_prazos_vencidos(db: Session) -> None:
    """
    Pedidos "aguardando confirmação" cujo prazo já passou viram "concluído",
    e os dois lados recebem um aviso (antes ninguém ficava sabendo).

    Quem chama: o RELÓGIO da API (app/lembretes.py, de minuto em minuto) e,
    por garantia, TODA rota de pedido antes de responder. Assim ninguém nunca
    vê um pedido vencido como se ainda estivesse aguardando, mesmo que o
    relógio esteja desligado. (Também dá para rodar na mão: python -m app.routers.pedidos)

    Cada pedido é concluído com um UPDATE "só se AINDA estiver aguardando":
    se o relógio e uma requisição chegarem juntos, só um conclui e só esse avisa.

    "Mas GET não devia mudar nada?" A regra existe para que repetir um GET seja
    seguro. Aqui continua sendo: isto só aplica um prazo que JÁ venceu (não é uma
    ação de quem chamou), e rodar 1 ou 100 vezes dá o mesmo resultado.
    """
    agora = agora_utc()
    vencidos = db.scalars(
        select(models.Pedido.id).where(
            models.Pedido.status == models.StatusPedido.AGUARDANDO_CONFIRMACAO,
            models.Pedido.prazo_confirmacao <= agora,
        )
    ).all()
    concluidos = []
    for pedido_id in vencidos:
        resultado = db.execute(
            update(models.Pedido)
            .where(models.Pedido.id == pedido_id,
                   models.Pedido.status == models.StatusPedido.AGUARDANDO_CONFIRMACAO)
            .values(status=models.StatusPedido.CONCLUIDO, concluido_em=agora, concluido_automaticamente=True)
        )
        if resultado.rowcount == 1:
            concluidos.append(pedido_id)
    db.commit()
    # Concluído pelo prazo também libera o pagamento ao prestador
    sincronizar_pagamentos(db)
    for pedido_id in concluidos:
        notificacoes.avisar_conclusao_pelo_prazo(db, db.get(models.Pedido, pedido_id))


def para_resposta(pedido: models.Pedido, usuario: models.Usuario) -> schemas.PedidoResposta:
    """
    Monta a resposta do pedido PARA ESTA PESSOA. A diferença: o código de início
    só vai para o cliente, e só depois que ele pagou. Para o prestador, sempre vazio.
    E "arquivado_em" é o DESTA pessoa (cada lado tem o seu Histórico).
    """
    resposta = schemas.PedidoResposta.model_validate(pedido)
    if usuario.id != pedido.cliente_id or not esta_pago(pedido):
        resposta.codigo_inicio = None
    resposta.arquivado_em = (
        pedido.arquivado_cliente_em if usuario.id == pedido.cliente_id else pedido.arquivado_prestador_em
    )
    if usuario.id == pedido.prestador_id:
        # O profissional vê como outros profissionais avaliaram este cliente
        resposta.reputacao_cliente = reputacao_do_cliente(object_session(pedido), pedido.cliente_id)
    else:
        resposta.nota_cliente = None  # o cliente não vê a nota que recebeu em cada pedido
    resposta.recibo_disponivel = recibos.recibo_disponivel(pedido)
    return resposta


def reputacao_do_cliente(db: Session, cliente_id: int) -> schemas.ReputacaoCliente:
    media, total = db.execute(
        select(func.avg(models.Pedido.nota_cliente), func.count(models.Pedido.nota_cliente))
        .where(models.Pedido.cliente_id == cliente_id, models.Pedido.nota_cliente.is_not(None))
    ).one()
    return schemas.ReputacaoCliente(media=round(float(media), 1) if media is not None else None, total=total)


# Só pedido TERMINADO pode sair da lista: um pedido em andamento precisa
# continuar à vista, senão a pessoa esquece de responder ou de comparecer.
STATUS_TERMINADOS = (models.StatusPedido.CONCLUIDO, models.StatusPedido.RECUSADO, models.StatusPedido.CANCELADO)


def buscar_pedido_do_usuario(pedido_id: int, usuario: models.Usuario, db: Session) -> models.Pedido:
    """
    Busca o pedido, mas só se o usuário participar dele.
    Se não participar, respondemos 404 (e não 403) de propósito: assim ninguém
    consegue nem descobrir se o pedido de número X existe.
    """
    concluir_prazos_vencidos(db)
    pedido = db.get(models.Pedido, pedido_id)
    if not pedido or usuario.id not in (pedido.cliente_id, pedido.prestador_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pedido não encontrado")
    return pedido


def papel(pedido: models.Pedido, usuario: models.Usuario) -> Papel:
    """Cliente ou prestador NESTE pedido (quem não participa nem chega aqui: deu 404 antes)."""
    return papel_no_pedido(usuario.id, pedido.cliente_id, pedido.prestador_id)


def exigir_papel(pedido: models.Pedido, usuario: models.Usuario, esperado: Papel) -> None:
    if papel(pedido, usuario) != esperado:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Apenas o {esperado.value} deste pedido pode fazer isso")


MENSAGEM_SEM_CONTA_RECEBIMENTO = "Para aceitar pedidos, abra sua conta de recebimento na aba Ganhos."


def exigir_conta_recebimento(prestador: models.Usuario) -> None:
    """
    Com o Asaas ligado, o dinheiro do serviço vai para a conta de recebimento do
    profissional. Sem ela, ele não aceita nem orça: o cliente pagaria e o
    repasse não teria para onde ir. (Recusar e cancelar continuam livres.)
    """
    if provedor_atual().exige_conta_recebimento and not prestador.asaas_wallet_id:
        raise HTTPException(status.HTTP_409_CONFLICT, MENSAGEM_SEM_CONTA_RECEBIMENTO)


@router.post("", response_model=schemas.PedidoResposta, status_code=status.HTTP_201_CREATED)
def criar_pedido(
    dados: schemas.PedidoCriar,
    cliente: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Qualquer pessoa pode contratar. Quem pede vira o CLIENTE deste pedido."""
    # O prestador precisa saber de que cidade/estado vem o pedido para decidir se aceita
    exigir_cadastro_completo(cliente, "fazer um pedido")
    servico = buscar_servico_disponivel(dados.servico_id, db)
    # Com conta única, a pessoa poderia pedir o próprio serviço (e se dar avaliações 5 estrelas!)
    if servico.prestador_id == cliente.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Você não pode contratar o seu próprio serviço")
    # Bloqueio (de qualquer um dos dois lados): não dá para contratar. A mensagem
    # não diz QUEM bloqueou, para não expor a decisão da outra pessoa.
    if ha_bloqueio(db, cliente.id, servico.prestador_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Não é possível fazer pedidos para este profissional.")
    # A taxa é calculada AGORA e fica gravada: o prestador vê exatamente
    # quanto vai receber antes de aceitar
    percentual, taxa, valor_prestador = calcular_valores(servico.preco)

    # O pedido RESERVA o horário assim que é feito (mesmo antes da resposta):
    # outro cliente não consegue pedir o mesmo horário. Recusou ou cancelou,
    # o horário fica livre de novo. A trava garante que, se dois clientes
    # pedirem ao mesmo tempo, só o primeiro consegue.
    with agenda.trava_da_agenda(servico.prestador_id):
        # Só nos horários livres da agenda (e o trabalho precisa CABER inteiro:
        # um serviço de dia inteiro não começa às 16h). Dia que o profissional
        # não marcou no calendário = ele não atende: sem dias marcados, sem pedidos.
        if not agenda.horario_disponivel(db, servico.prestador_id, dados.data_desejada, servico.duracao_minutos):
            if not agenda.tem_dias_abertos(db, servico.prestador_id):
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "Este profissional ainda não abriu horários na agenda. Tente de novo em alguns dias.",
                )
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Este horário não está livre na agenda do profissional. Escolha outro horário.",
            )

        pedido = models.Pedido(
            **dados.model_dump(),
            cliente_id=cliente.id,
            prestador_id=servico.prestador_id,
            preco_no_pedido=servico.preco,  # congela o preço atual
            duracao_minutos=servico.duracao_minutos,  # e a duração (None = a combinar)
            taxa_percentual=percentual,
            valor_taxa=taxa,
            valor_prestador=valor_prestador,
            status=models.StatusPedido.PENDENTE,
        )
        db.add(pedido)
        db.commit()
    db.refresh(pedido)
    notificacoes.avisar(
        db, pedido.prestador, "novo_pedido", "Novo pedido!",
        f"{notificacoes.primeiro_nome(cliente)} quer contratar \"{servico.titulo}\". Responda pelo app.", pedido,
    )
    return para_resposta(pedido, cliente)


@router.get("", response_model=list[schemas.PedidoResposta])
def listar_meus_pedidos(
    status_pedido: models.StatusPedido | None = None,
    historico: bool = False,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Os pedidos da pessoa: os que ela FEZ e os que ela RECEBEU (o app
    separa em "Contratei" e "Recebi" olhando quem é o cliente de cada um).
    Filtro opcional por status: /pedidos?status_pedido=pendente

    Sem "historico": a lista normal, sem os que a pessoa tirou da lista.
    Com ?historico=true: só os que ela tirou da lista nos últimos
    DIAS_NO_HISTORICO dias (os mais velhos já não aparecem no app).
    """
    concluir_prazos_vencidos(db)
    como_cliente = models.Pedido.cliente_id == usuario.id
    como_prestador = models.Pedido.prestador_id == usuario.id
    if historico:
        desde = agora_utc() - timedelta(days=config.DIAS_NO_HISTORICO)
        # Os que a pessoa excluiu do Histórico não voltam mais
        consulta = select(models.Pedido).where(or_(
            como_cliente & (models.Pedido.arquivado_cliente_em >= desde)
            & models.Pedido.excluido_cliente_em.is_(None),
            como_prestador & (models.Pedido.arquivado_prestador_em >= desde)
            & models.Pedido.excluido_prestador_em.is_(None),
        ))
    else:
        consulta = select(models.Pedido).where(or_(
            como_cliente & models.Pedido.arquivado_cliente_em.is_(None),
            como_prestador & models.Pedido.arquivado_prestador_em.is_(None),
        ))
    if status_pedido:
        consulta = consulta.where(models.Pedido.status == status_pedido)
    pedidos = db.scalars(consulta.order_by(models.Pedido.criado_em.desc())).all()
    return [para_resposta(p, usuario) for p in pedidos]


@router.get("/{pedido_id}", response_model=schemas.PedidoResposta)
def ver_pedido(
    pedido_id: int,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    return para_resposta(buscar_pedido_do_usuario(pedido_id, usuario, db), usuario)


@router.get("/{pedido_id}/recibo", response_class=HTMLResponse)
def ver_recibo(
    pedido_id: int,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O recibo do serviço, em HTML (o app transforma em PDF no celular).
    Só o cliente e o profissional do pedido, e só depois de concluído e liberado
    (veja app/recibos.py).
    """
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)
    if not recibos.recibo_disponivel(pedido):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "O recibo fica pronto quando o serviço é concluído e o pagamento é liberado ao profissional",
        )
    corpo = recibos.montar_html(pedido, para_o_prestador=usuario.id == pedido.prestador_id)
    return html_publico.pagina(
        f"Recibo {recibos.numero_do_recibo(pedido)}", corpo,
        cabeca_extra=f"<style>{recibos.ESTILO_RECIBO}</style>",
        # Tem dados pessoais: nada de guardar em cache compartilhado
        cache="private, no-store",
    )


@router.post("/{pedido_id}/arquivar", response_model=schemas.PedidoResposta)
def arquivar_pedido(
    pedido_id: int,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    "Tirar da lista": o pedido terminado sai da aba Serviços e vai para o
    Histórico DESTA pessoa (o outro lado não é afetado). Fica no Histórico por
    DIAS_NO_HISTORICO dias e depois some do app. Nada é apagado do servidor.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)
    if pedido.status not in STATUS_TERMINADOS:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Só dá para tirar da lista um pedido concluído, recusado ou cancelado."
        )
    agora = agora_utc()
    if usuario.id == pedido.cliente_id:
        pedido.arquivado_cliente_em = pedido.arquivado_cliente_em or agora
    else:
        pedido.arquivado_prestador_em = pedido.arquivado_prestador_em or agora
    db.commit()
    db.refresh(pedido)
    return para_resposta(pedido, usuario)


@router.delete("/{pedido_id}/historico", status_code=status.HTTP_204_NO_CONTENT)
def excluir_do_historico(
    pedido_id: int,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    "Excluir" no Histórico: o pedido some do app DESTA pessoa na hora, sem
    esperar os DIAS_NO_HISTORICO dias. O outro lado não é afetado, e o registro
    continua guardado no servidor (pagamento, avaliação e disputa são provas).
    Só vale para pedido que já está no Histórico (tirado da lista antes).
    """
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)
    sou_cliente = usuario.id == pedido.cliente_id
    arquivado = pedido.arquivado_cliente_em if sou_cliente else pedido.arquivado_prestador_em
    if arquivado is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para excluir um pedido que está no Histórico.")
    agora = agora_utc()
    if sou_cliente:
        pedido.excluido_cliente_em = pedido.excluido_cliente_em or agora
    else:
        pedido.excluido_prestador_em = pedido.excluido_prestador_em or agora
    db.commit()


@router.post("/{pedido_id}/desarquivar", response_model=schemas.PedidoResposta)
def desarquivar_pedido(
    pedido_id: int,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Tirou da lista sem querer: devolve o pedido para a lista normal."""
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)
    excluido = pedido.excluido_cliente_em if usuario.id == pedido.cliente_id else pedido.excluido_prestador_em
    if excluido is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este pedido foi excluído do seu Histórico.")
    if usuario.id == pedido.cliente_id:
        pedido.arquivado_cliente_em = None
    else:
        pedido.arquivado_prestador_em = None
    db.commit()
    db.refresh(pedido)
    return para_resposta(pedido, usuario)


@router.patch("/{pedido_id}/status", response_model=schemas.PedidoResposta)
def mudar_status(
    pedido_id: int,
    dados: schemas.PedidoMudarStatus,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Aceitar, recusar, cancelar, dizer "terminei", confirmar a conclusão
    ou devolver o pagamento. As regras de quem pode o quê estão em app/regras_pedido.py.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)
    novo = dados.status

    # Traduzimos as exceções da regra de negócio para respostas HTTP
    try:
        validar_transicao(pedido.status, novo, papel(pedido, usuario))
    except TransicaoInvalida as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro))
    except SemPermissao as erro:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(erro))
    if novo in ROTA_PROPRIA:
        raise HTTPException(status.HTTP_409_CONFLICT, ROTA_PROPRIA[novo])
    motivo = (dados.motivo or "").strip() or None
    quem = papel(pedido, usuario)
    desistindo = novo in (models.StatusPedido.RECUSADO, models.StatusPedido.CANCELADO)
    # O profissional desistindo de um pedido JÁ ACEITO: o cliente se organizou
    # para recebê-lo, então ele precisa explicar (aparece no pedido do cliente)
    if (novo == models.StatusPedido.CANCELADO and quem == PRESTADOR
            and pedido.status == models.StatusPedido.ACEITO and (not motivo or len(motivo) < 5)):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Conte ao cliente por que você precisa cancelar.",
        )
    # Um pedido feito ANTES do bloqueio não pode mais ser aceito: o prestador
    # iria até a casa de quem não quer contato (ou vice-versa). Recusar e cancelar continuam.
    if novo == models.StatusPedido.ACEITO and ha_bloqueio(db, pedido.cliente_id, pedido.prestador_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Não é possível aceitar este pedido. Recuse-o pelo app.")
    if novo == models.StatusPedido.ACEITO:
        # Com orçamento, quem "aceita" é o CLIENTE (aceitando o valor proposto)
        if pedido.orcamento_enviado_em and pedido.orcamento_aceito is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Você mandou um orçamento: espere o cliente responder.")
        if horario_esperando_resposta(pedido):
            raise HTTPException(status.HTTP_409_CONFLICT, "Você propôs outro horário: espere o cliente responder.")
        if pedido.servico.unidade_preco == models.UnidadePreco.SOB_ORCAMENTO:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Este serviço é sob orçamento: mande o valor pelo app e espere o cliente aceitar.",
            )
        exigir_conta_recebimento(pedido.prestador)

    agora = agora_utc()
    if novo == models.StatusPedido.ACEITO:
        pedido.codigo_inicio = gerar_codigo()  # aparece no app do cliente
    elif novo == models.StatusPedido.AGUARDANDO_CONFIRMACAO:
        pedido.finalizado_em = agora
        pedido.prazo_confirmacao = agora + timedelta(hours=config.HORAS_PARA_CONFIRMAR)
    elif novo == models.StatusPedido.CONCLUIDO:
        pedido.concluido_em = agora
    if desistindo:
        pedido.cancelado_por = quem.value
        pedido.motivo_cancelamento = motivo

    pedido.status = novo
    db.commit()
    # Concluído -> libera o dinheiro; cancelado -> devolve (ou anula a cobrança)
    sincronizar_pagamentos(db)
    db.refresh(pedido)
    notificacoes.avisar_mudanca_de_status(db, pedido, usuario)  # avisa a OUTRA pessoa
    return para_resposta(pedido, usuario)


@router.post("/{pedido_id}/iniciar", response_model=schemas.PedidoResposta)
def iniciar_com_codigo(
    pedido_id: int,
    dados: schemas.PedidoIniciar,
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O prestador chegou na casa: pede ao cliente o código do app e digita aqui.
    Código certo = prova de que ele esteve lá, com data e hora registradas.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, prestador, db)
    exigir_papel(pedido, prestador, PRESTADOR)
    if pedido.status != models.StatusPedido.ACEITO:
        raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para iniciar um pedido aceito")
    if not esta_pago(pedido):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "O cliente ainda não pagou. Aguarde a confirmação do pagamento antes de ir ao local.",
        )

    # compare_digest: compara sem "vazar" pelo tempo de resposta quantos números acertou
    if not secrets.compare_digest(dados.codigo, pedido.codigo_inicio or ""):
        pedido.tentativas_codigo += 1
        if pedido.tentativas_codigo >= config.TENTATIVAS_CODIGO_INICIO:
            # Muitos erros: pode ser alguém chutando. Troca o código.
            pedido.codigo_inicio = gerar_codigo()
            pedido.tentativas_codigo = 0
            db.commit()
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Código errado muitas vezes. Por segurança, um código novo foi gerado: "
                "peça ao cliente o código que aparece agora no app dele.",
            )
        db.commit()
        restantes = config.TENTATIVAS_CODIGO_INICIO - pedido.tentativas_codigo
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Código errado. Tentativas restantes: {restantes}")

    pedido.status = models.StatusPedido.EM_ANDAMENTO
    pedido.iniciado_em = agora_utc()
    pedido.tentativas_codigo = 0
    db.commit()
    db.refresh(pedido)
    notificacoes.avisar(
        db, pedido.cliente, "servico_iniciado", "Serviço iniciado",
        f"{notificacoes.primeiro_nome(prestador)} começou \"{pedido.servico.titulo}\".", pedido,
    )
    return para_resposta(pedido, prestador)


async def conferir_texto_e_fotos(
    texto: str, fotos: list[UploadFile], minimo_fotos: int, pedido_de_mais_texto: str,
) -> tuple[str, list[tuple[bytes, str]]]:
    """
    Regras da contestação E da resposta (as mesmas para os dois lados):
    - texto bem explicado ("  ruim  " não serve);
    - fotos válidas, no máximo 5. Conferimos TODAS antes de gravar qualquer uma:
      se a 3ª for inválida, nenhuma fica perdida no disco.
    Devolve o texto arrumado e as imagens já lidas (conteúdo, extensão).
    """
    texto = " ".join(texto.split())
    if len(texto) < config.MOTIVO_MINIMO:
        faltam = config.MOTIVO_MINIMO - len(texto)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{pedido_de_mais_texto} (faltam {faltam} caracteres).")
    if len(texto) > config.MOTIVO_MAXIMO:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, f"O texto pode ter no máximo {config.MOTIVO_MAXIMO} caracteres.",
        )

    fotos = [f for f in fotos if f.filename]  # o app às vezes manda campo vazio
    if len(fotos) < minimo_fotos:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Envie pelo menos 1 foto que mostre o problema. Ela é a prova para a análise.",
        )
    if len(fotos) > config.MAXIMO_FOTOS_CONTESTACAO:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, f"Envie no máximo {config.MAXIMO_FOTOS_CONTESTACAO} fotos.",
        )
    return texto, [await arquivos.ler_imagem(foto) for foto in fotos]


async def guardar_fotos(pedido: models.Pedido, imagens: list[tuple[bytes, str]], lado: str) -> None:
    for conteudo, extensao in imagens:
        pedido.fotos_contestacao.append(
            models.FotoContestacao(arquivo=await arquivos.salvar_imagem_privada(conteudo, extensao), lado=lado)
        )


@router.post("/{pedido_id}/contestar", response_model=schemas.PedidoResposta)
async def contestar(
    pedido_id: int,
    # Formulário com arquivos (multipart), e não JSON: junto do texto vão as FOTOS.
    # default "" / []: assim, se faltar algo, respondemos com uma mensagem clara
    # (em vez do "Field required" genérico do FastAPI)
    motivo: str = Form("", description=f"O que deu errado, com detalhes (mínimo {config.MOTIVO_MINIMO} caracteres)"),
    fotos: list[UploadFile] = File([], description=f"De 1 a {config.MAXIMO_FOTOS_CONTESTACAO} fotos do problema"),
    cliente: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O cliente diz que o trabalho NÃO foi feito (ou ficou com problema).

    Contestar segura o pagamento do prestador, então não pode ser "de graça":
    - o MOTIVO precisa ser bem explicado (o que, onde, como ficou);
    - pelo menos UMA FOTO mostrando o problema é obrigatória.
    As fotos são PRIVADAS: só o cliente e o prestador deste pedido as veem.

    O pagamento fica retido. Os dois podem se acertar pelo chat; se não, a equipe
    analisa: horário do código, horário do "terminei", motivo, fotos e conversa.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, cliente, db)
    exigir_papel(pedido, cliente, CLIENTE)
    if pedido.status != models.StatusPedido.AGUARDANDO_CONFIRMACAO:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Só dá para contestar enquanto o pedido aguarda a sua confirmação",
        )

    motivo, imagens = await conferir_texto_e_fotos(
        motivo, fotos, minimo_fotos=1,
        pedido_de_mais_texto="Explique melhor o problema: o que não foi feito ou ficou errado, e como está agora",
    )
    await guardar_fotos(pedido, imagens, lado="cliente")
    pedido.status = models.StatusPedido.EM_DISPUTA
    pedido.motivo_contestacao = motivo
    pedido.contestado_em = agora_utc()
    db.commit()
    db.refresh(pedido)
    notificacoes.avisar(
        db, pedido.prestador, "servico_contestado", "Serviço contestado",
        f"{notificacoes.primeiro_nome(cliente)} contou um problema em \"{pedido.servico.titulo}\". "
        "Veja o motivo e as fotos no app.",
        pedido,
    )
    return para_resposta(pedido, cliente)


@router.post("/{pedido_id}/responder-contestacao", response_model=schemas.PedidoResposta)
async def responder_contestacao(
    pedido_id: int,
    resposta: str = Form("", description=f"A versão do prestador (mínimo {config.MOTIVO_MINIMO} caracteres)"),
    fotos: list[UploadFile] = File([], description=f"Até {config.MAXIMO_FOTOS_CONTESTACAO} fotos (opcional)"),
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O OUTRO LADO: o prestador explica a versão dele (ex.: "o vazamento é de outro
    cano, fora do que foi combinado") e pode mandar fotos do serviço pronto.

    Uma resposta só, e ela não muda depois: assim nenhum dos dois "reescreve a
    história" no meio da análise. Para conversar, existe o chat.
    Fotos são opcionais aqui: o prestador pode não ter mais acesso ao local.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, prestador, db)
    exigir_papel(pedido, prestador, PRESTADOR)
    if pedido.status != models.StatusPedido.EM_DISPUTA:
        raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para responder enquanto o pedido está em disputa")
    if pedido.respondido_em is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Você já respondeu a esta contestação. Use o chat para conversar.")

    resposta, imagens = await conferir_texto_e_fotos(
        resposta, fotos, minimo_fotos=0,
        pedido_de_mais_texto="Explique melhor a sua versão: o que foi feito e por que está certo",
    )
    await guardar_fotos(pedido, imagens, lado="prestador")
    pedido.resposta_contestacao = resposta
    pedido.respondido_em = agora_utc()
    db.commit()
    db.refresh(pedido)
    notificacoes.avisar(
        db, pedido.cliente, "contestacao_respondida", "Contestação respondida",
        f"{notificacoes.primeiro_nome(prestador)} respondeu sobre \"{pedido.servico.titulo}\". Veja no app.",
        pedido,
    )
    return para_resposta(pedido, prestador)


# ---------- Fotos do pedido (o que precisa ser feito) ----------
@router.post("/{pedido_id}/fotos", response_model=schemas.PedidoResposta)
async def mandar_fotos_do_pedido(
    pedido_id: int,
    fotos: list[UploadFile] = File([], description=f"Até {config.MAXIMO_FOTOS_PEDIDO} fotos no total"),
    cliente: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O cliente mostra o que precisa ser feito. Vem DEPOIS de criar o pedido (o
    pedido é JSON; as fotos, multipart), e só antes do serviço começar.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, cliente, db)
    exigir_papel(pedido, cliente, CLIENTE)
    if pedido.status not in (models.StatusPedido.PENDENTE, models.StatusPedido.ACEITO):
        raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para mandar fotos antes do serviço começar")
    fotos = [f for f in fotos if f.filename]
    if not fotos:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha pelo menos uma foto.")
    if len(pedido.fotos) + len(fotos) > config.MAXIMO_FOTOS_PEDIDO:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, f"O pedido pode ter no máximo {config.MAXIMO_FOTOS_PEDIDO} fotos.",
        )
    # Confere TODAS antes de gravar: se a 2ª for inválida, nenhuma fica no disco
    imagens = [await arquivos.ler_imagem(f) for f in fotos]
    for conteudo, extensao in imagens:
        pedido.fotos.append(models.FotoPedido(arquivo=await arquivos.salvar_imagem_privada(conteudo, extensao)))
    db.commit()
    db.refresh(pedido)
    return para_resposta(pedido, cliente)


@router.get("/{pedido_id}/fotos/{foto_id}", response_class=Response)
def ver_foto_do_pedido(
    pedido_id: int,
    foto_id: int,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """Só o cliente e o profissional do pedido (os outros recebem 404)."""
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)
    foto = db.get(models.FotoPedido, foto_id)
    if foto is None or foto.pedido_id != pedido.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto não encontrada")
    return arquivos.entregar_foto("privado", foto.arquivo, cache="private, max-age=3600")


@router.get("/{pedido_id}/contestacao/fotos/{foto_id}", response_class=Response)
def ver_foto_da_contestacao(
    pedido_id: int,
    foto_id: int,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Entrega UMA foto da contestação. Diferente das fotos de trabalho (públicas),
    esta exige login e só funciona para o cliente e o prestador do pedido.
    Quem não participa recebe 404, como em todas as rotas de pedido.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, usuario, db)
    foto = db.get(models.FotoContestacao, foto_id)
    if foto is None or foto.pedido_id != pedido.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Foto não encontrada")
    # "private": o celular pode guardar em cache, mas nenhum servidor no meio do caminho
    return arquivos.entregar_foto("privado", foto.arquivo, cache="private, max-age=3600")


if __name__ == "__main__":
    # Para rodar de tempos em tempos (ex.: agendador do Windows ou cron):
    #   python -m app.routers.pedidos
    from app.database import SessionLocal

    with SessionLocal() as sessao:
        concluir_prazos_vencidos(sessao)
    print("Prazos vencidos concluídos.")


# ---------- Orçamento ----------
@router.post("/{pedido_id}/orcamento", response_model=schemas.PedidoResposta)
def enviar_orcamento(
    pedido_id: int,
    dados: schemas.OrcamentoEnviar,
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O profissional propõe um valor para ESTE pedido (o cliente descreveu o que
    precisa nas observações e no chat). Mandar de novo SUBSTITUI o anterior:
    serve para ajustar o preço depois de uma recusa ou de uma conversa.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, prestador, db)
    exigir_papel(pedido, prestador, PRESTADOR)
    if pedido.status != models.StatusPedido.PENDENTE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para mandar orçamento enquanto o pedido está pendente")
    if ha_bloqueio(db, pedido.cliente_id, pedido.prestador_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Não é possível mandar orçamento para este pedido.")
    exigir_conta_recebimento(prestador)

    pedido.orcamento_valor = dados.valor
    pedido.orcamento_descricao = dados.descricao
    pedido.orcamento_enviado_em = agora_utc()
    pedido.orcamento_aceito = None  # um orçamento novo espera resposta de novo
    pedido.orcamento_respondido_em = None
    db.commit()
    db.refresh(pedido)
    # Sem o valor no aviso: o push passa pelos servidores da Apple/Google
    notificacoes.avisar(
        db, pedido.cliente, "orcamento_recebido", "Orçamento recebido",
        f"{notificacoes.primeiro_nome(prestador)} mandou o orçamento de \"{pedido.servico.titulo}\". Veja no app.",
        pedido,
    )
    return para_resposta(pedido, prestador)


@router.post("/{pedido_id}/orcamento/responder", response_model=schemas.PedidoResposta)
def responder_orcamento(
    pedido_id: int,
    dados: schemas.OrcamentoResposta,
    cliente: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Aceitar: o preço do pedido passa a ser o do orçamento (com a taxa recalculada)
    e o pedido fica ACEITO, pronto para o pagamento.
    Recusar: o pedido continua pendente; o profissional pode mandar outro valor
    ou recusar o pedido.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, cliente, db)
    exigir_papel(pedido, cliente, CLIENTE)
    if pedido.status != models.StatusPedido.PENDENTE or pedido.orcamento_enviado_em is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Não há orçamento esperando resposta neste pedido")
    if pedido.orcamento_aceito is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Você já respondeu este orçamento")

    pedido.orcamento_aceito = dados.aceitar
    pedido.orcamento_respondido_em = agora_utc()
    if dados.aceitar:
        if ha_bloqueio(db, pedido.cliente_id, pedido.prestador_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Não é possível aceitar este orçamento.")
        # Mantém o percentual que valia quando o pedido foi feito (o prestador já viu)
        percentual, taxa, valor_prestador = calcular_valores(pedido.orcamento_valor, pedido.taxa_percentual)
        pedido.preco_no_pedido = pedido.orcamento_valor
        pedido.valor_taxa = taxa
        pedido.valor_prestador = valor_prestador
        pedido.status = models.StatusPedido.ACEITO
        pedido.codigo_inicio = gerar_codigo()
        tipo, titulo, texto = (
            "orcamento_aceito", "Orçamento aceito!",
            "{quem} aceitou o orçamento de \"{servico}\". Assim que pagar, o pedido está confirmado.",
        )
    else:
        tipo, titulo, texto = (
            "orcamento_recusado", "Orçamento recusado",
            "{quem} não aceitou o orçamento de \"{servico}\". Converse pelo chat ou mande outro valor.",
        )
    db.commit()
    db.refresh(pedido)
    notificacoes.avisar(
        db, pedido.prestador, tipo, titulo,
        texto.format(quem=notificacoes.primeiro_nome(cliente), servico=pedido.servico.titulo), pedido,
    )
    return para_resposta(pedido, cliente)


# ---------- Combinar o horário ----------
# Só dá para mexer no horário antes do trabalho começar (pendente ou aceito).
STATUS_COM_HORARIO_ABERTO = (models.StatusPedido.PENDENTE, models.StatusPedido.ACEITO)


def horario_esperando_resposta(pedido: models.Pedido) -> bool:
    return pedido.horario_proposto_em is not None and pedido.horario_aceito is None


def texto_data(quando: datetime) -> str:
    """15/01 às 14:00 (sem endereço nem valores: vai no push)."""
    return quando.strftime("%d/%m às %H:%M")


@router.post("/{pedido_id}/horario", response_model=schemas.PedidoResposta)
def propor_horario(
    pedido_id: int,
    dados: schemas.HorarioPropor,
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O profissional propõe outro dia/hora e quanto tempo o trabalho leva
    (ex.: o cliente pediu às 14h, mas a pintura leva o dia inteiro: "pode ser
    terça às 8h, 8 horas?"). Mandar de novo SUBSTITUI a proposta anterior.
    O pedido só muda quando o cliente aceitar.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, prestador, db)
    exigir_papel(pedido, prestador, PRESTADOR)
    if pedido.status not in STATUS_COM_HORARIO_ABERTO:
        raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para combinar o horário antes do trabalho começar")
    if ha_bloqueio(db, pedido.cliente_id, pedido.prestador_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Não é possível propor horário para este pedido.")
    if dados.data.date() > (datetime.now() + timedelta(days=agenda.DIAS_MAXIMOS_NA_AGENDA)).date():
        raise HTTPException(status.HTTP_409_CONFLICT, "Proponha um horário dentro dos próximos 3 meses")
    if dados.data.hour * 60 + dados.data.minute + dados.duracao_minutos > 24 * 60:
        raise HTTPException(status.HTTP_409_CONFLICT, "O trabalho precisa terminar no mesmo dia")
    if agenda.choca_com_outro_pedido(db, pedido.prestador_id, dados.data, dados.duracao_minutos, pedido.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Esse horário bate com outro pedido seu. Escolha outro.")

    pedido.horario_proposto = dados.data
    pedido.duracao_proposta = dados.duracao_minutos
    pedido.horario_proposto_em = agora_utc()
    pedido.horario_aceito = None  # uma proposta nova espera resposta de novo
    pedido.horario_respondido_em = None
    db.commit()
    db.refresh(pedido)
    notificacoes.avisar(
        db, pedido.cliente, "horario_proposto", "Novo horário proposto",
        f"{notificacoes.primeiro_nome(prestador)} propôs {texto_data(dados.data)} para "
        f"\"{pedido.servico.titulo}\". Responda pelo app.",
        pedido,
    )
    return para_resposta(pedido, prestador)


@router.post("/{pedido_id}/horario/responder", response_model=schemas.PedidoResposta)
def responder_horario(
    pedido_id: int,
    dados: schemas.HorarioResposta,
    cliente: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Aceitar: o pedido passa a valer no horário e com a duração propostos.
    Recusar: continua o horário de antes; os dois conversam pelo chat e o
    profissional pode propor outro (ou recusar o pedido).
    """
    pedido = buscar_pedido_do_usuario(pedido_id, cliente, db)
    exigir_papel(pedido, cliente, CLIENTE)
    if pedido.status not in STATUS_COM_HORARIO_ABERTO or not horario_esperando_resposta(pedido):
        raise HTTPException(status.HTTP_409_CONFLICT, "Não há horário proposto esperando resposta neste pedido")

    if dados.aceitar:
        if ha_bloqueio(db, pedido.cliente_id, pedido.prestador_id):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Não é possível aceitar este horário.")
        if pedido.horario_proposto <= datetime.now():
            raise HTTPException(status.HTTP_409_CONFLICT, "Esse horário já passou. Peça outro ao profissional.")
        # Entre a proposta e a resposta, outro cliente pode ter pegado o horário.
        # Mesma trava do pedido novo: conferir e reservar de uma vez só.
        with agenda.trava_da_agenda(pedido.prestador_id):
            if agenda.choca_com_outro_pedido(
                db, pedido.prestador_id, pedido.horario_proposto, pedido.duracao_proposta, pedido.id,
            ):
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    "Esse horário acabou de ser ocupado. Peça outro ao profissional pelo chat.",
                )
            pedido.data_desejada = pedido.horario_proposto
            pedido.duracao_minutos = pedido.duracao_proposta
            # Horário novo: os lembretes valem de novo para ele
            pedido.lembrete_vespera_em = None
            pedido.lembrete_uma_hora_em = None
            pedido.horario_aceito = True
            pedido.horario_respondido_em = agora_utc()
            db.commit()
        tipo, titulo, texto = (
            "horario_aceito", "Horário combinado!",
            "{quem} aceitou o novo horário de \"{servico}\".",
        )
    else:
        tipo, titulo, texto = (
            "horario_recusado", "Horário recusado",
            "{quem} não aceitou o novo horário de \"{servico}\". Combinem pelo chat.",
        )
    pedido.horario_aceito = dados.aceitar
    pedido.horario_respondido_em = agora_utc()
    db.commit()
    db.refresh(pedido)
    notificacoes.avisar(
        db, pedido.prestador, tipo, titulo,
        texto.format(quem=notificacoes.primeiro_nome(cliente), servico=pedido.servico.titulo), pedido,
    )
    return para_resposta(pedido, cliente)


@router.post("/{pedido_id}/estender", response_model=schemas.PedidoResposta)
def estender_tempo(
    pedido_id: int,
    dados: schemas.TempoEstender,
    prestador: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O trabalho vai levar mais do que o previsto: o profissional avisa quanto
    tempo a mais. A agenda dele fica ocupada por esse tempo (ninguém marca em
    cima) e o cliente recebe um aviso. O preço NÃO muda por aqui.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, prestador, db)
    exigir_papel(pedido, prestador, PRESTADOR)
    if pedido.status not in (models.StatusPedido.ACEITO, models.StatusPedido.EM_ANDAMENTO):
        raise HTTPException(status.HTTP_409_CONFLICT, "Só dá para estender um pedido aceito ou em andamento")
    nova = agenda.duracao_de(pedido.duracao_minutos) + dados.minutos
    if nova > agenda.DURACAO_MAXIMA:
        raise HTTPException(status.HTTP_409_CONFLICT, "Um pedido pode ocupar no máximo 12 horas")
    with agenda.trava_da_agenda(pedido.prestador_id):
        if agenda.choca_com_outro_pedido(db, pedido.prestador_id, pedido.data_desejada, nova, pedido.id):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Mais tempo bateria em outro pedido seu. Combine com o outro cliente antes.",
            )
        pedido.duracao_minutos = nova
        db.commit()
    db.refresh(pedido)
    notificacoes.avisar(
        db, pedido.cliente, "tempo_estendido", "O serviço vai levar mais tempo",
        f"{notificacoes.primeiro_nome(prestador)} avisou que \"{pedido.servico.titulo}\" "
        "vai levar mais tempo que o previsto. Veja no app.",
        pedido,
    )
    return para_resposta(pedido, prestador)
