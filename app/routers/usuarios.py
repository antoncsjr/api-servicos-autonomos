"""Endpoints de cadastro e de perfil público."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config, models, schemas
from app.database import get_db
from app.security import gerar_hash_senha

router = APIRouter(tags=["Usuários"])


@router.post("/usuarios", response_model=schemas.UsuarioResposta, status_code=status.HTTP_201_CREATED)
def cadastrar_usuario(dados: schemas.UsuarioCriar, db: Session = Depends(get_db)):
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
    return usuario


@router.get("/prestadores/{prestador_id}", response_model=schemas.PerfilPublico)
def perfil_do_prestador(prestador_id: int, db: Session = Depends(get_db)):
    """
    Perfil PÚBLICO de um prestador (sem e-mail e telefone).
    Clientes não têm perfil público: só aparecem para quem tem pedido com eles.
    """
    usuario = db.get(models.Usuario, prestador_id)
    if (
        not usuario
        or usuario.tipo != models.TipoUsuario.PRESTADOR
        or usuario.anonimizado_em is not None
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prestador não encontrado")
    return usuario
