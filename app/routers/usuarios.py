"""Endpoint de cadastro. O perfil público do prestador fica em prestadores.py."""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, limite, models, schemas
from app.database import get_db
from app.routers.email_conta import mandar_confirmacao_do_cadastro
from app.security import gerar_hash_senha

router = APIRouter(tags=["Usuários"])


@router.post("/usuarios", response_model=schemas.UsuarioResposta, status_code=status.HTTP_201_CREATED)
def cadastrar_usuario(dados: schemas.UsuarioCriar, request: Request, db: Session = Depends(get_db)):
    # Muitas contas novas do mesmo lugar em pouco tempo = robô criando contas falsas
    limite.consumir("cadastro", limite.ip_de(request), limite.CADASTRO_POR_IP)
    # Regra de negócio: não pode existir dois usuários com o mesmo e-mail
    ja_existe = db.scalar(select(models.Usuario).where(models.Usuario.email == dados.email))
    if ja_existe:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este e-mail já está cadastrado")

    # model_dump transforma o schema em dicionário. Tiramos a senha (vira hash) e
    # os aceites (viram registros na tabela de consentimentos).
    valores = dados.model_dump(exclude={"senha", "aceite_termos_e_privacidade", "declara_maior_de_18"})
    usuario = models.Usuario(**valores, senha_hash=gerar_hash_senha(dados.senha))
    usuario.consentimentos = [
        models.Consentimento(tipo=models.TipoConsentimento.TERMOS_E_PRIVACIDADE, versao=config.VERSAO_TERMOS),
        models.Consentimento(tipo=models.TipoConsentimento.DECLARACAO_MAIORIDADE, versao=config.VERSAO_TERMOS),
    ]

    db.add(usuario)
    db.commit()       # grava de verdade no banco
    db.refresh(usuario)  # recarrega para pegar o id e a data gerados pelo banco
    # Código para provar que o e-mail é mesmo da pessoa (POST /me/email/confirmar)
    mandar_confirmacao_do_cadastro(db, usuario)
    return usuario
