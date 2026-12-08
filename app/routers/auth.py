"""
Autenticação: login, renovação do acesso (refresh), logout e "esqueci minha senha".

Como o app de celular usa:
  1. Login (e-mail + senha) -> recebe access_token (30 min) + refresh_token (30 dias).
  2. Usa o access_token em todas as requisições.
  3. Quando o access_token vence, chama /auth/refresh com o refresh_token e recebe
     um PAR NOVO. O usuário nem percebe e continua logado.
  4. No "Sair" do app, chama /auth/logout para cancelar o refresh_token.

ROTAÇÃO: cada refresh_token só pode ser usado UMA vez. Ao usar, ele é cancelado
e um novo é entregue. Se um token já usado aparecer de novo, é sinal de que foi
ROUBADO (o dono legítimo e o ladrão estão usando a mesma cópia). Nesse caso
cancelamos TODAS as sessões do usuário, por segurança.

Usamos o OAuth2PasswordRequestForm no login, que é o formato padrão (OAuth2).
Por causa desse padrão, o campo se chama "username", mas nele vai o E-MAIL.
"""
import hmac
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app import config, limite, models, notificacoes, schemas
from app.database import get_db
from app.email import enviar_email
from app.dependencias import get_usuario_atual
from app.security import (
    agora_utc, criar_token_acesso, gerar_hash_senha, gerar_refresh_token, hash_refresh_token,
    verificar_senha,
)

router = APIRouter(prefix="/auth", tags=["Autenticação"])

ERRO_REFRESH = HTTPException(
    status.HTTP_401_UNAUTHORIZED,
    "Sessão inválida ou expirada. Faça login novamente.",
    headers={"WWW-Authenticate": "Bearer"},
)


def emitir_tokens(usuario_id: int, db: Session) -> schemas.Token:
    """Cria um par novo (access + refresh) e guarda o hash do refresh no banco."""
    refresh_token = gerar_refresh_token()
    db.add(models.RefreshToken(
        usuario_id=usuario_id,
        token_hash=hash_refresh_token(refresh_token),
        expira_em=agora_utc() + timedelta(days=config.DIAS_EXPIRACAO_REFRESH),
    ))
    db.commit()
    usuario = db.get(models.Usuario, usuario_id)
    return schemas.Token(
        access_token=criar_token_acesso(usuario_id, usuario.sessao_versao),
        refresh_token=refresh_token,  # o texto puro só sai aqui, uma única vez
        expires_in=config.MINUTOS_EXPIRACAO_TOKEN * 60,
    )


def revogar_todas_as_sessoes(usuario_id: int, db: Session) -> None:
    db.execute(
        update(models.RefreshToken)
        .where(models.RefreshToken.usuario_id == usuario_id, models.RefreshToken.revogado_em.is_(None))
        .values(revogado_em=agora_utc())
    )
    db.commit()


@router.post("/login", response_model=schemas.Token)
def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    # Mesmo jeito do cadastro: "Ana@Teste.com" encontra a conta "ana@teste.com"
    email = schemas.normalizar_email(form.username)
    ip = limite.ip_de(request)
    # Antes de olhar a senha: esta conta (ou este aparelho) já errou demais?
    limite.verificar("login-email", email, limite.LOGIN_POR_EMAIL)
    limite.verificar("login-ip", ip, limite.LOGIN_POR_IP)
    usuario = db.scalar(select(models.Usuario).where(models.Usuario.email == email))

    # Mesma mensagem para "e-mail não existe" e "senha errada": assim um invasor
    # não consegue descobrir quais e-mails estão cadastrados.
    if not usuario or not verificar_senha(form.password, usuario.senha_hash):
        # Só os ERROS contam: quem acerta a senha de primeira nunca é barrado
        limite.registrar("login-email", email, limite.LOGIN_POR_EMAIL)
        limite.registrar("login-ip", ip, limite.LOGIN_POR_IP)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "E-mail ou senha incorretos",
            headers={"WWW-Authenticate": "Bearer"},
        )

    limite.zerar("login-email", email)  # acertou: os erros de antes deixam de contar
    request.state.usuario_id = usuario.id  # para o registro de acesso
    return emitir_tokens(usuario.id, db)


@router.post("/refresh", response_model=schemas.Token)
def renovar_acesso(dados: schemas.RefreshTokenEntrada, db: Session = Depends(get_db)):
    """Troca um refresh_token válido por um par novo. O refresh_token usado deixa de valer."""
    registro = db.scalar(
        select(models.RefreshToken).where(
            models.RefreshToken.token_hash == hash_refresh_token(dados.refresh_token)
        )
    )
    if registro is None:
        raise ERRO_REFRESH

    if registro.revogado_em is not None:
        # Token JÁ USADO (ou de logout) sendo reaproveitado: possível roubo!
        revogar_todas_as_sessoes(registro.usuario_id, db)
        raise ERRO_REFRESH

    if registro.expira_em <= agora_utc():
        raise ERRO_REFRESH

    registro.revogado_em = agora_utc()  # rotação: este não vale mais
    return emitir_tokens(registro.usuario_id, db)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(dados: schemas.RefreshTokenEntrada, db: Session = Depends(get_db)):
    """
    Cancela o refresh_token deste aparelho. Responde 204 (sucesso, sem conteúdo)
    mesmo se o token não existir: sair duas vezes não é erro.
    """
    registro = db.scalar(
        select(models.RefreshToken).where(
            models.RefreshToken.token_hash == hash_refresh_token(dados.refresh_token)
        )
    )
    if registro and registro.revogado_em is None:
        registro.revogado_em = agora_utc()
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=schemas.UsuarioResposta)
def meus_dados(usuario: models.Usuario = Depends(get_usuario_atual)):
    """Devolve os dados de quem está logado. Ótimo para testar se o token funciona."""
    return usuario


@router.post("/trocar-senha", response_model=schemas.Token)
def trocar_senha(
    dados: schemas.TrocaSenha,
    usuario: models.Usuario = Depends(get_usuario_atual),
    db: Session = Depends(get_db),
):
    """
    Troca a senha e DERRUBA todas as sessões abertas (outros celulares, tablets...).
    Por quê? Muita gente troca a senha justamente porque desconfia que alguém
    entrou na conta: esse "alguém" precisa ser expulso na hora.

    Este aparelho continua logado: a resposta traz um par de tokens novo.
    """
    if not verificar_senha(dados.senha_atual, usuario.senha_hash):
        # 400 (e não 401): 401 significaria "sessão inválida", e o app tentaria
        # renovar o token ou mandaria a pessoa para o login sem motivo
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Senha atual incorreta")

    usuario.senha_hash = gerar_hash_senha(dados.nova_senha)
    usuario.sessao_versao += 1  # os access tokens antigos param de valer NA HORA
    # APAGAMOS as sessões antigas, em vez de só marcar como revogadas. Por quê?
    # Um token revogado que aparece de novo é tratado como ROUBO (veja /refresh) e
    # derruba TODAS as sessões. Aí, quando o aparelho do invasor tentasse renovar,
    # derrubaria também a sessão nova do dono! Apagado, o token só vira "inválido".
    db.execute(delete(models.RefreshToken).where(models.RefreshToken.usuario_id == usuario.id))
    # Os celulares que recebiam os avisos também saem (o de um invasor pararia de
    # receber). O app registra ESTE celular de novo logo depois de trocar a senha.
    db.execute(delete(models.AparelhoPush).where(models.AparelhoPush.usuario_id == usuario.id))
    db.commit()  # grava a senha nova e a limpeza das sessões juntas
    return emitir_tokens(usuario.id, db)


# ---------- Esqueci minha senha ----------
MENSAGEM_CODIGO_ENVIADO = (
    "Se este e-mail tiver conta no Home In Work, enviamos um código de 6 números. "
    "Ele vale por 15 minutos."
)
ERRO_CODIGO = HTTPException(status.HTTP_400_BAD_REQUEST, "Código inválido ou vencido. Peça um novo.")


def hash_codigo(usuario_id: int, codigo: str) -> str:
    """
    Por que HMAC com a SECRET_KEY, e não um hash simples?
    Só existem 1 milhão de códigos de 6 dígitos: quem roubasse o banco testaria
    todos em 1 segundo e acharia o código. Com a SECRET_KEY na receita, sem a
    chave não dá para testar nada. O id do usuário entra para que o mesmo código
    em duas contas gere hashes diferentes.
    """
    return hmac.new(config.SECRET_KEY.encode(), f"{usuario_id}:{codigo}".encode(), "sha256").hexdigest()


def apagar_sessoes_e_aparelhos(usuario_id: int, db: Session) -> None:
    """Derruba todas as sessões e para de mandar push para os celulares antigos."""
    db.execute(delete(models.RefreshToken).where(models.RefreshToken.usuario_id == usuario_id))
    db.execute(delete(models.AparelhoPush).where(models.AparelhoPush.usuario_id == usuario_id))


@router.post("/esqueci-senha", status_code=status.HTTP_202_ACCEPTED)
def esqueci_senha(dados: schemas.EsqueciSenha, request: Request, db: Session = Depends(get_db)):
    """
    Manda um código de 6 números para o e-mail da conta.

    A resposta é SEMPRE a mesma, exista ou não a conta: senão, qualquer um
    descobriria quem tem cadastro digitando e-mails aqui.
    """
    limite.consumir("recuperacao-email", dados.email, limite.RECUPERACAO_POR_EMAIL)
    limite.consumir("recuperacao-ip", limite.ip_de(request), limite.RECUPERACAO_POR_IP)

    usuario = db.scalar(select(models.Usuario).where(models.Usuario.email == dados.email))
    if usuario and usuario.anonimizado_em is None:
        # Pediu de novo? Os códigos antigos param de valer: só o último funciona
        db.execute(
            update(models.RecuperacaoSenha)
            .where(models.RecuperacaoSenha.usuario_id == usuario.id, models.RecuperacaoSenha.usado_em.is_(None))
            .values(usado_em=agora_utc())
        )
        codigo = f"{secrets.randbelow(1_000_000):06d}"  # secrets: sorteio seguro, de 000000 a 999999
        db.add(models.RecuperacaoSenha(
            usuario_id=usuario.id,
            codigo_hash=hash_codigo(usuario.id, codigo),
            expira_em=agora_utc() + timedelta(minutes=config.MINUTOS_VALIDADE_CODIGO_SENHA),
        ))
        db.commit()
        enviar_email(
            usuario.email,
            "Seu código para criar uma senha nova",
            f"Olá, {notificacoes.primeiro_nome(usuario)}!\n\n"
            f"Seu código é: {codigo}\n\n"
            f"Ele vale por {config.MINUTOS_VALIDADE_CODIGO_SENHA} minutos. "
            "Se não foi você que pediu, ignore este e-mail: sua senha continua a mesma.",
        )
    return {"mensagem": MENSAGEM_CODIGO_ENVIADO}


@router.post("/redefinir-senha", response_model=schemas.Token)
def redefinir_senha(dados: schemas.RedefinirSenha, db: Session = Depends(get_db)):
    """
    Confere o código e troca a senha. Como na troca de senha logado, TODAS as
    sessões caem (se alguém estava na conta, sai). A resposta já traz os tokens:
    a pessoa entra direto, sem precisar digitar a senha nova de novo.
    """
    limite.verificar("codigo-senha", dados.email, limite.CODIGO_RECUPERACAO_POR_EMAIL)
    usuario = db.scalar(select(models.Usuario).where(models.Usuario.email == dados.email))
    pedido = None
    if usuario:
        pedido = db.scalar(
            select(models.RecuperacaoSenha)
            .where(
                models.RecuperacaoSenha.usuario_id == usuario.id,
                models.RecuperacaoSenha.usado_em.is_(None),
                models.RecuperacaoSenha.expira_em > agora_utc(),
            )
            .order_by(models.RecuperacaoSenha.id.desc())
            .limit(1)
        )
    if pedido is None:
        limite.registrar("codigo-senha", dados.email, limite.CODIGO_RECUPERACAO_POR_EMAIL)
        raise ERRO_CODIGO

    # compare_digest: compara sem "vazar" pelo tempo de resposta quantos caracteres bateram
    if not hmac.compare_digest(pedido.codigo_hash, hash_codigo(usuario.id, dados.codigo)):
        limite.registrar("codigo-senha", dados.email, limite.CODIGO_RECUPERACAO_POR_EMAIL)
        pedido.tentativas += 1
        if pedido.tentativas >= config.TENTATIVAS_CODIGO_SENHA:
            pedido.usado_em = agora_utc()  # chutes demais: este código morre
        db.commit()
        raise ERRO_CODIGO

    pedido.usado_em = agora_utc()
    usuario.senha_hash = gerar_hash_senha(dados.nova_senha)
    usuario.sessao_versao += 1  # quem estava na conta com um token antigo sai na hora
    db.commit()
    limite.zerar("codigo-senha", dados.email)
    limite.zerar("login-email", dados.email)  # quem errou a senha antes pode entrar agora

    # Aviso de segurança nos celulares de ANTES (e salvo no app). Sem dados pessoais.
    notificacoes.avisar(
        db, usuario, "senha_redefinida", "Sua senha foi alterada",
        "Se não foi você, fale com a gente pelo app agora mesmo.",
    )
    apagar_sessoes_e_aparelhos(usuario.id, db)
    db.commit()
    return emitir_tokens(usuario.id, db)
