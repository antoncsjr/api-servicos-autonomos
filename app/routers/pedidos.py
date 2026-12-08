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
"""
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app import config, models, notificacoes, schemas
from app.database import get_db
from app.dependencias import exigir_cadastro_completo, get_usuario_atual
from app.pagamentos import calcular_valores, esta_pago, sincronizar_pagamentos
from app.regras_pedido import (
    CLIENTE, PRESTADOR, ROTA_PROPRIA, Papel, SemPermissao, TransicaoInvalida, papel_no_pedido, validar_transicao,
)
from app.routers.servicos import buscar_servico_disponivel
from app.security import agora_utc

router = APIRouter(prefix="/pedidos", tags=["Pedidos"])


def gerar_codigo() -> str:
    """4 números aleatórios, ex.: "0427". secrets (e não random): impossível de prever."""
    return f"{secrets.randbelow(10_000):04d}"


def concluir_prazos_vencidos(db: Session) -> None:
    """
    Pedidos "aguardando confirmação" cujo prazo já passou viram "concluído".

    Por que aqui, e não num relógio que roda sozinho? Porque é simples e sempre
    certo: TODA rota de pedido chama esta função antes de responder, então
    ninguém nunca vê um pedido vencido como se ainda estivesse aguardando.
    (Também dá para rodar de hora em hora: python -m app.routers.pedidos)

    Um UPDATE só, direto no banco: rápido mesmo com muitos pedidos.

    "Mas GET não devia mudar nada?" A regra existe para que repetir um GET seja
    seguro. Aqui continua sendo: isto só aplica um prazo que JÁ venceu (não é uma
    ação de quem chamou), e rodar 1 ou 100 vezes dá o mesmo resultado.
    """
    agora = agora_utc()
    db.execute(
        update(models.Pedido)
        .where(
            models.Pedido.status == models.StatusPedido.AGUARDANDO_CONFIRMACAO,
            models.Pedido.prazo_confirmacao <= agora,
        )
        .values(status=models.StatusPedido.CONCLUIDO, concluido_em=agora, concluido_automaticamente=True)
    )
    db.commit()
    # Concluído pelo prazo também libera o pagamento ao prestador
    sincronizar_pagamentos(db)


def para_resposta(pedido: models.Pedido, usuario: models.Usuario) -> schemas.PedidoResposta:
    """
    Monta a resposta do pedido PARA ESTA PESSOA. A diferença: o código de início
    só vai para o cliente, e só depois que ele pagou. Para o prestador, sempre vazio.
    """
    resposta = schemas.PedidoResposta.model_validate(pedido)
    if usuario.id != pedido.cliente_id or not esta_pago(pedido):
        resposta.codigo_inicio = None
    return resposta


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
    # A taxa é calculada AGORA e fica gravada: o prestador vê exatamente
    # quanto vai receber antes de aceitar
    percentual, taxa, valor_prestador = calcular_valores(servico.preco)

    pedido = models.Pedido(
        **dados.model_dump(),
        cliente_id=cliente.id,
        prestador_id=servico.prestador_id,
        preco_no_pedido=servico.preco,  # congela o preço atual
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
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Todos os pedidos da pessoa: os que ela FEZ e os que ela RECEBEU (o app
    separa em "Contratei" e "Recebi" olhando quem é o cliente de cada um).
    Filtro opcional por status: /pedidos?status_pedido=pendente
    """
    concluir_prazos_vencidos(db)
    consulta = select(models.Pedido).where(
        or_(models.Pedido.cliente_id == usuario.id, models.Pedido.prestador_id == usuario.id)
    )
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

    agora = agora_utc()
    if novo == models.StatusPedido.ACEITO:
        pedido.codigo_inicio = gerar_codigo()  # aparece no app do cliente
    elif novo == models.StatusPedido.AGUARDANDO_CONFIRMACAO:
        pedido.finalizado_em = agora
        pedido.prazo_confirmacao = agora + timedelta(hours=config.HORAS_PARA_CONFIRMAR)
    elif novo == models.StatusPedido.CONCLUIDO:
        pedido.concluido_em = agora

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


@router.post("/{pedido_id}/contestar", response_model=schemas.PedidoResposta)
def contestar(
    pedido_id: int,
    dados: schemas.PedidoContestar,
    cliente: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    O cliente diz que o trabalho NÃO foi feito (ou ficou com problema).
    O pagamento fica retido. Os dois podem se acertar pelo chat; se não, a
    equipe analisa: horário do código, horário do "terminei", motivo e conversa.
    """
    pedido = buscar_pedido_do_usuario(pedido_id, cliente, db)
    exigir_papel(pedido, cliente, CLIENTE)
    if pedido.status != models.StatusPedido.AGUARDANDO_CONFIRMACAO:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Só dá para contestar enquanto o pedido aguarda a sua confirmação",
        )
    pedido.status = models.StatusPedido.EM_DISPUTA
    pedido.motivo_contestacao = dados.motivo
    pedido.contestado_em = agora_utc()
    db.commit()
    db.refresh(pedido)
    notificacoes.avisar(
        db, pedido.prestador, "servico_contestado", "Serviço contestado",
        f"{notificacoes.primeiro_nome(cliente)} contou um problema em \"{pedido.servico.titulo}\". Veja o motivo no app.",
        pedido,
    )
    return para_resposta(pedido, cliente)


if __name__ == "__main__":
    # Para rodar de tempos em tempos (ex.: agendador do Windows ou cron):
    #   python -m app.routers.pedidos
    from app.database import SessionLocal

    with SessionLocal() as sessao:
        concluir_prazos_vencidos(sessao)
    print("Prazos vencidos concluídos.")
