"""
Privacidade e direitos do titular (LGPD - Lei nº 13.709/2018, art. 18).

"Titular" é a pessoa dona dos dados. A lei garante a ela, entre outros, o direito de:
  - saber quais dados são coletados e para quê (art. 9º)  -> GET  /privacidade
  - acessar os próprios dados (art. 18, II)               -> GET  /auth/me
  - corrigir dados incompletos ou errados (art. 18, III)  -> PATCH /me
  - portabilidade dos dados (art. 18, V)                  -> GET  /me/exportar
  - eliminação dos dados (art. 18, VI)                    -> POST /me/excluir-conta

Observação: isto cobre a parte TÉCNICA. A conformidade completa também exige
documentos (Termos, Política de Privacidade) e processos, com apoio jurídico.
"""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from app import arquivos, cidades, config, models, schemas, textos_legais
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.routers.pedidos import para_resposta
from app.routers.agenda import agenda_de
from app.routers.ganhos import conta_recebimento_de, para_repasse_resposta, repasses_de
from app.routers.seguranca import listar_bloqueios
from app.security import agora_utc, gerar_hash_senha, verificar_senha

router = APIRouter(tags=["Privacidade (LGPD)"])

STATUS_EM_ABERTO = [
    models.StatusPedido.PENDENTE,
    models.StatusPedido.ACEITO,
    models.StatusPedido.EM_ANDAMENTO,
    models.StatusPedido.AGUARDANDO_CONFIRMACAO,
    models.StatusPedido.EM_DISPUTA,
]


@router.get("/privacidade", response_model=schemas.InformacoesPrivacidade)
def informacoes_de_privacidade():
    """Transparência (art. 9º): o que coletamos, para quê e como exercer seus direitos."""
    return schemas.InformacoesPrivacidade(
        versao_termos=config.VERSAO_TERMOS,
        contato_encarregado=config.CONTATO_ENCARREGADO,
        dados_coletados=textos_legais.DADOS_COLETADOS,
        termos=textos_legais.REGRAS_DE_USO,
        seus_direitos={
            "acessar": "GET /auth/me",
            "corrigir": "PATCH /me",
            "exportar (portabilidade)": "GET /me/exportar",
            "excluir a conta": "POST /me/excluir-conta",
            "duvidas": f"Fale com o encarregado de dados: {config.CONTATO_ENCARREGADO}",
        },
    )


@router.patch("/me", response_model=schemas.UsuarioResposta)
def corrigir_meus_dados(
    dados: schemas.UsuarioAtualizar,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    # exclude_unset: só os campos que a pessoa ENVIOU (os outros não mudam)
    alteracoes = dados.model_dump(exclude_unset=True)

    # O e-mail NÃO se troca aqui: ele é a chave da conta (é para ele que vai o
    # "esqueci a senha"). Trocar exige a senha e um código (veja email_conta.py).
    # Mandar o MESMO e-mail (o formulário do app manda tudo) não é problema.
    novo_email = alteracoes.pop("email", None)
    if novo_email and novo_email != usuario.email:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Para trocar o e-mail, use \"Trocar e-mail\": pedimos sua senha e um código.",
        )

    # Mudou a cidade OU o estado? A combinação precisa existir na lista do IBGE.
    # O que não veio na requisição é o que já está salvo (ex.: trocou só a cidade).
    if "cidade" in alteracoes or "uf" in alteracoes:
        cidade = alteracoes.get("cidade", usuario.cidade)
        uf = alteracoes.get("uf", usuario.uf)
        if not cidade or not uf:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha o estado e a cidade.")
        try:
            alteracoes["cidade"] = cidades.validar(cidade, uf)  # guarda o nome oficial
        except ValueError as erro:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(erro)) from erro

    for campo, valor in alteracoes.items():
        setattr(usuario, campo, valor)
    db.commit()
    db.refresh(usuario)
    return usuario


@router.get("/me/exportar", response_model=schemas.ExportacaoDados)
def exportar_meus_dados(
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    pedidos = db.scalars(
        select(models.Pedido)
        .where(or_(models.Pedido.cliente_id == usuario.id, models.Pedido.prestador_id == usuario.id))
        .order_by(models.Pedido.id)
    ).all()
    avaliacoes_feitas = db.scalars(
        select(models.Avaliacao).join(models.Avaliacao.pedido).where(models.Pedido.cliente_id == usuario.id)
    ).all()
    avaliacoes_recebidas = db.scalars(
        select(models.Avaliacao).join(models.Avaliacao.pedido).where(models.Pedido.prestador_id == usuario.id)
    ).all()
    sessoes_ativas = len(db.scalars(
        select(models.RefreshToken.id).where(
            models.RefreshToken.usuario_id == usuario.id,
            models.RefreshToken.revogado_em.is_(None),
            models.RefreshToken.expira_em > agora_utc(),
        )
    ).all())

    return schemas.ExportacaoDados(
        gerado_em=agora_utc(),
        perfil=usuario,
        consentimentos=usuario.consentimentos,
        servicos_oferecidos=usuario.servicos,
        # para_resposta: o código de início só vai para o cliente do pedido
        pedidos=[para_resposta(p, usuario) for p in pedidos],
        avaliacoes_feitas=avaliacoes_feitas,
        avaliacoes_recebidas=avaliacoes_recebidas,
        notas_recebidas_como_cliente=[
            schemas.NotaComoCliente(pedido_id=p.id, nota=p.nota_cliente, avaliado_em=p.cliente_avaliado_em)
            for p in db.scalars(
                select(models.Pedido).where(models.Pedido.cliente_id == usuario.id, models.Pedido.nota_cliente.is_not(None))
                .order_by(models.Pedido.id)
            )
        ],
        mensagens_enviadas=db.scalars(
            select(models.Mensagem).where(models.Mensagem.autor_id == usuario.id).order_by(models.Mensagem.id)
        ).all(),
        avisos_recebidos=db.scalars(
            select(models.Notificacao).where(models.Notificacao.usuario_id == usuario.id)
            .order_by(models.Notificacao.id)
        ).all(),
        celulares_com_notificacao=len(db.scalars(
            select(models.AparelhoPush.id).where(models.AparelhoPush.usuario_id == usuario.id)
        ).all()),
        denuncias_feitas=db.scalars(
            select(models.Denuncia).where(models.Denuncia.autor_id == usuario.id).order_by(models.Denuncia.id)
        ).all(),
        mensagens_para_a_equipe=db.scalars(
            select(models.Chamado).where(models.Chamado.usuario_id == usuario.id).order_by(models.Chamado.id)
        ).all(),
        bloqueios=listar_bloqueios(usuario, db),
        area_atendimento=schemas.AreaAtendimentoDados.model_construct(
            cidades=[schemas.CidadeUF.model_construct(cidade=a.cidade, uf=a.uf) for a in usuario.areas_atendimento],
            bairros_atendidos=usuario.bairros_atendidos,
        ),
        agenda=agenda_de(db, usuario.id),
        localizacao=schemas.LocalizacaoResposta(
            latitude=usuario.latitude, longitude=usuario.longitude, atualizada_em=usuario.localizacao_em,
        ),
        favoritos=[f.prestador for f in db.scalars(
            select(models.Favorito).where(models.Favorito.usuario_id == usuario.id).order_by(models.Favorito.id)
        )],
        conta_recebimento=conta_recebimento_de(usuario) if usuario.asaas_conta_id else None,
        repasses=[para_repasse_resposta(p) for p in repasses_de(db, usuario.id, limite=None)],
        sessoes_ativas=sessoes_ativas,
    )


@router.post("/me/excluir-conta", status_code=status.HTTP_204_NO_CONTENT)
def excluir_minha_conta(
    dados: schemas.ConfirmacaoSenha,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Exclui a conta ANONIMIZANDO os dados pessoais.

    Por que não apagar a linha do banco? Porque pedidos e avaliações também
    pertencem a OUTRA pessoa (o prestador precisa do histórico dele). Então
    apagamos tudo o que identifica você e deixamos só "Usuário removido".
    Dado anonimizado não é mais dado pessoal (LGPD, art. 12).

    Pedimos a senha de novo para evitar exclusão por engano ou por alguém
    que pegou o celular desbloqueado.
    """
    if not verificar_senha(dados.senha, usuario.senha_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Senha incorreta")

    anonimizar_conta(db, usuario)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def anonimizar_conta(db: Session, usuario: models.Usuario) -> None:
    """
    O trabalho da exclusão, sem a parte de provar quem é a pessoa: quem chama
    já conferiu (a senha, no app; o link mandado ao e-mail, na página da web).
    Recusa com 409 se houver pedido em aberto ou dinheiro a caminho.
    """
    tem_pedido_em_aberto = db.scalar(
        select(models.Pedido.id).where(
            or_(models.Pedido.cliente_id == usuario.id, models.Pedido.prestador_id == usuario.id),
            models.Pedido.status.in_(STATUS_EM_ABERTO),
        ).limit(1)
    )
    if tem_pedido_em_aberto:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Você tem pedidos em aberto. Conclua ou cancele antes de excluir a conta.",
        )
    # Dinheiro de serviço que ainda não chegou à conta de recebimento é da pessoa:
    # excluir agora deixaria o repasse sem dono. (O que já está na conta do Asaas
    # é dela lá, e não depende da conta aqui.)
    repasse_pendente = db.scalar(
        select(models.Pagamento.id).join(models.Pagamento.pedido).where(
            models.Pedido.prestador_id == usuario.id,
            or_(models.Pagamento.status == models.StatusPagamento.RETIDO,
                (models.Pagamento.status == models.StatusPagamento.LIBERADO)
                & (models.Pagamento.repasse_status != models.StatusRepasse.FEITO)),
        ).limit(1)
    )
    if repasse_pendente:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Ainda tem dinheiro de serviço a caminho da sua conta de recebimento. Espere ele chegar.",
        )

    # 1. Dados pessoais do cadastro
    usuario.nome = "Usuário removido"
    usuario.email = f"removido-{usuario.id}@anonimo.invalid"  # .invalid é um domínio que nunca existe
    usuario.senha_hash = gerar_hash_senha(secrets.token_urlsafe(32))  # ninguém mais consegue entrar
    usuario.telefone = None
    usuario.cidade = None
    usuario.uf = None
    usuario.bio = None
    usuario.bairros_atendidos = None
    usuario.latitude = None  # a localização aproximada também sai
    usuario.longitude = None
    usuario.localizacao_em = None
    usuario.areas_atendimento = []  # as cidades onde atendia também saem
    usuario.eh_admin = False  # conta excluída não continua na equipe
    usuario.verificado_em = None  # o selo era da pessoa, não da linha que sobra
    usuario.verificado_por_id = None
    usuario.anonimizado_em = agora_utc()
    usuario.email_confirmado_em = None
    # Os cadastros no Asaas (cliente e conta de recebimento) ficam lá pelo prazo
    # legal dele, e a conta de recebimento continua sendo da pessoa; aqui sai o vínculo
    usuario.asaas_cliente_id = None
    usuario.asaas_conta_id = None
    usuario.asaas_wallet_id = None
    usuario.recebimento_situacao = None
    db.execute(delete(models.CodigoEmail).where(models.CodigoEmail.usuario_id == usuario.id))
    # Mensagens ao "Fale com a gente": conversa pessoal com a equipe, sai junto
    db.execute(delete(models.Chamado).where(models.Chamado.usuario_id == usuario.id))

    # 2. Endereços e observações dos pedidos que a pessoa fez como cliente
    for pedido in db.scalars(select(models.Pedido).where(models.Pedido.cliente_id == usuario.id)):
        pedido.endereco = "[removido]"
        pedido.observacoes = None
        if pedido.cancelado_por == "cliente":
            pedido.motivo_cancelamento = None
        pedido.nota_cliente = None  # a reputação dela como cliente sai junto
        pedido.cliente_avaliado_em = None
        # Fotos de contestação mostram o interior da casa: arquivo + registro.
        # (Só chega aqui com o pedido já resolvido: em disputa, a conta não pode ser excluída.)
        for foto in [f for f in pedido.fotos_contestacao if f.lado == "cliente"]:
            arquivos.apagar_imagem_privada(foto.arquivo)
            db.delete(foto)
        # Fotos do que precisava ser feito: também mostram a casa
        for foto in list(pedido.fotos):
            arquivos.apagar_imagem_privada(foto.arquivo)
            db.delete(foto)

    # 2b. Nos pedidos em que a pessoa foi PRESTADORA: as fotos da resposta dela
    for pedido in db.scalars(select(models.Pedido).where(models.Pedido.prestador_id == usuario.id)):
        if pedido.cancelado_por == "prestador":
            pedido.motivo_cancelamento = None  # texto livre dele
        for foto in [f for f in pedido.fotos_contestacao if f.lado == "prestador"]:
            arquivos.apagar_imagem_privada(foto.arquivo)
            db.delete(foto)

    # 3. Fotos (podem mostrar a casa ou o rosto de alguém): arquivo + registro
    arquivos.apagar_imagem(usuario.foto_perfil)
    usuario.foto_perfil = None
    for servico in usuario.servicos:
        for foto in list(servico.fotos):
            arquivos.apagar_imagem(foto.caminho)
            db.delete(foto)

    # 4. Mensagens do chat: o texto pode ter dados pessoais (endereço, telefone...).
    # A mensagem continua existindo (a conversa da outra pessoa não fica "furada"),
    # mas sem o conteúdo.
    for mensagem in db.scalars(
        select(models.Mensagem).where(models.Mensagem.autor_id == usuario.id, models.Mensagem.foto.is_not(None))
    ):
        arquivos.apagar_imagem_privada(mensagem.foto)  # as fotos do chat mostram a casa de alguém
    db.execute(
        update(models.Mensagem)
        .where(models.Mensagem.autor_id == usuario.id)
        .values(texto="[mensagem apagada]", foto=None)
    )
    # 4b. Respostas que a pessoa deu, como profissional, às avaliações (texto livre)
    for avaliacao in db.scalars(
        select(models.Avaliacao).join(models.Avaliacao.pedido).where(models.Pedido.prestador_id == usuario.id)
    ):
        avaliacao.resposta = None

    # 5. Todas as sessões (refresh tokens) de todos os aparelhos
    db.execute(delete(models.RefreshToken).where(models.RefreshToken.usuario_id == usuario.id))
    db.execute(delete(models.RecuperacaoSenha).where(models.RecuperacaoSenha.usuario_id == usuario.id))

    # 6. Avisos e celulares que recebiam push: não servem mais para nada
    db.execute(delete(models.Notificacao).where(models.Notificacao.usuario_id == usuario.id))
    db.execute(delete(models.AparelhoPush).where(models.AparelhoPush.usuario_id == usuario.id))

    # 7. Bloqueios (feitos e recebidos): a conta não existe mais, não há o que bloquear.
    # As DENÚNCIAS ficam (feitas e recebidas): são registro de segurança para
    # proteger outras pessoas (LGPD, art. 7º, IX - legítimo interesse) e aparecem
    # para a equipe já com o nome "Usuário removido".
    # Agenda: horários e folgas não servem mais
    db.execute(delete(models.HorarioAtendimento).where(models.HorarioAtendimento.usuario_id == usuario.id))
    db.execute(delete(models.DiaAtendimento).where(models.DiaAtendimento.usuario_id == usuario.id))
    # Favoritos: os que a pessoa salvou e os em que ELA aparecia salva por outros
    db.execute(delete(models.Favorito).where(
        or_(models.Favorito.usuario_id == usuario.id, models.Favorito.prestador_id == usuario.id)
    ))
    db.execute(delete(models.Bloqueio).where(
        or_(models.Bloqueio.quem_bloqueou_id == usuario.id, models.Bloqueio.bloqueado_id == usuario.id)
    ))

    db.commit()
