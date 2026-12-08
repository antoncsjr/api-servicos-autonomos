"""
Carteira do prestador (as regras ficam em app/carteira.py).

- GET    /me/carteira      -> saldo para sacar, quanto está a receber e os saques
- PUT    /me/carteira/pix  -> cadastra ou troca a chave Pix (pede a senha)
- DELETE /me/carteira/pix  -> tira a chave
- POST   /me/saques        -> saca da carteira para a chave Pix

Como o dinheiro chega na carteira: o cliente paga (fica RETIDO), o serviço é
confirmado e o pagamento é LIBERADO. A partir daí o prestador saca quando quiser.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import carteira, config, models, notificacoes, schemas
from app.database import get_db
from app.dependencias import get_usuario_atual
from app.pagamentos import ErroProvedor, atualizar_saques_pendentes, provedor_atual
from app.security import agora_utc, verificar_senha

router = APIRouter(tags=["Carteira"])

SAQUES_NA_LISTA = 50


def para_saque_resposta(saque: models.Saque) -> schemas.SaqueResposta:
    return schemas.SaqueResposta(
        id=saque.id, valor=saque.valor, status=saque.status, pix_tipo=saque.pix_tipo,
        chave_mascarada=carteira.mascarar(saque.pix_tipo, saque.pix_chave) or "",
        motivo_falha=saque.motivo_falha, criado_em=saque.criado_em, pago_em=saque.pago_em,
    )


def carteira_de(db: Session, eu: models.Usuario) -> schemas.CarteiraResposta:
    saques = db.scalars(
        select(models.Saque).where(models.Saque.usuario_id == eu.id)
        .order_by(models.Saque.id.desc()).limit(SAQUES_NA_LISTA)
    ).all()
    pix = None
    if eu.pix_chave:
        pix = schemas.PixResposta(tipo=eu.pix_tipo, chave_mascarada=carteira.mascarar(eu.pix_tipo, eu.pix_chave))
    return schemas.CarteiraResposta(
        saldo_disponivel=carteira.saldo_disponivel(db, eu.id),
        a_receber=carteira.a_receber(db, eu.id),
        total_sacado=carteira.total_sacado(db, eu.id),
        saque_minimo=config.SAQUE_MINIMO,
        pix=pix,
        saques=[para_saque_resposta(s) for s in saques],
    )


@router.get("/me/carteira", response_model=schemas.CarteiraResposta)
def minha_carteira(eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    # Saque ainda "enviando"? Pergunta ao intermediador se o Pix já caiu
    atualizar_saques_pendentes(db, eu.id)
    return carteira_de(db, eu)


@router.put("/me/carteira/pix", response_model=schemas.CarteiraResposta)
def salvar_chave_pix(
    dados: schemas.PixDados,
    eu: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Pede a senha de novo: quem pegasse o celular desbloqueado (ou um token
    roubado) poderia trocar a chave e mandar o dinheiro para outra pessoa.
    E a pessoa recebe um aviso, para perceber se não foi ela.
    """
    if not verificar_senha(dados.senha, eu.senha_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Senha incorreta")
    if carteira.tem_saque_em_andamento(db, eu.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Espere o saque em andamento terminar para trocar a chave.")
    trocou = eu.pix_chave is not None
    eu.pix_tipo = dados.tipo
    eu.pix_chave = dados.chave
    db.commit()
    if trocou:
        notificacoes.avisar(
            db, eu, "pix_alterado", "Chave Pix alterada",
            "A chave Pix da sua carteira foi alterada. Se não foi você, troque sua senha agora.",
        )
    return carteira_de(db, eu)


@router.delete("/me/carteira/pix", response_model=schemas.CarteiraResposta)
def remover_chave_pix(eu: models.Usuario = Depends(get_usuario_atual), db: Session = Depends(get_db)):
    if carteira.tem_saque_em_andamento(db, eu.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Espere o saque em andamento terminar.")
    eu.pix_tipo = None
    eu.pix_chave = None
    db.commit()
    return carteira_de(db, eu)


@router.post("/me/saques", response_model=schemas.CarteiraResposta, status_code=status.HTTP_201_CREATED)
def sacar(
    dados: schemas.SaqueCriar,
    eu: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Saca da carteira para a chave Pix cadastrada. O valor é conferido AQUI,
    contra o saldo calculado dos pagamentos reais: o app não decide quanto
    a pessoa tem.
    """
    if not eu.pix_chave:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cadastre uma chave Pix antes de sacar.")
    with carteira.trava_do_usuario(eu.id):
        # No PostgreSQL, trava a linha da pessoa até o fim (vários servidores ao mesmo tempo)
        db.execute(select(models.Usuario.id).where(models.Usuario.id == eu.id).with_for_update())
        if carteira.tem_saque_em_andamento(db, eu.id):
            raise HTTPException(status.HTTP_409_CONFLICT, "Você já tem um saque em andamento. Espere ele terminar.")
        saldo = carteira.saldo_disponivel(db, eu.id)
        if dados.valor > saldo:
            raise HTTPException(status.HTTP_409_CONFLICT, "Saldo insuficiente.")
        # Mínimo por saque, mas quem tem menos que o mínimo pode sacar tudo
        if dados.valor < config.SAQUE_MINIMO and dados.valor != saldo:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"O saque mínimo é R$ {config.SAQUE_MINIMO:.2f}".replace(".", ",") + " (ou o saldo inteiro).",
            )

        provedor = provedor_atual()
        saque = models.Saque(
            usuario_id=eu.id, valor=dados.valor, pix_tipo=eu.pix_tipo, pix_chave=eu.pix_chave,
            provedor=provedor.nome, status=models.StatusSaque.SOLICITADO,
        )
        db.add(saque)
        db.flush()  # grava antes de chamar o intermediador: o saldo já fica descontado
        try:
            id_externo, ja_caiu = provedor.transferir(saque)
        except ErroProvedor as erro:
            if erro.incerto:
                # Não sabemos se o Pix saiu: o saque fica "enviando" (o saldo continua
                # descontado e não dá para sacar de novo) até a equipe conferir no intermediador
                saque.motivo_falha = "Conferindo com o intermediador"
                db.commit()
                raise HTTPException(
                    status.HTTP_502_BAD_GATEWAY,
                    "Não tivemos a confirmação do Pix. Seu saque está em análise; não precisa pedir de novo.",
                )
            # O Pix não saiu: o saque fica como FALHOU e o valor volta para a carteira
            saque.status = models.StatusSaque.FALHOU
            saque.motivo_falha = str(erro)[:200]
            db.commit()
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"O Pix não pôde ser enviado: {erro}")
        saque.id_externo = id_externo
        if ja_caiu:
            saque.status = models.StatusSaque.PAGO
            saque.pago_em = agora_utc()
        db.commit()

    # Sem o valor no aviso: o push passa pelos servidores da Apple/Google
    notificacoes.avisar(
        db, eu, "saque_enviado", "Saque enviado",
        "O Pix do seu saque foi enviado para a chave cadastrada. Veja na sua carteira.",
    )
    return carteira_de(db, eu)
