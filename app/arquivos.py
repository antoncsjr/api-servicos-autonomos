"""
Envio e remoção de imagens (fotos de trabalhos e foto de perfil).

Fica num arquivo próprio porque dois lugares usam as mesmas regras: o upload
de fotos dos serviços e o da foto de perfil. Regra escrita uma vez só = uma
correção vale para os dois.
"""
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

PASTA_UPLOADS = Path("uploads")
TIPOS_IMAGEM_PERMITIDOS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
TAMANHO_MAXIMO = 5 * 1024 * 1024  # 5 MB


async def salvar_imagem(arquivo: UploadFile) -> str:
    """Valida a imagem, grava na pasta uploads/ e devolve o caminho público dela."""
    # Nunca confie no arquivo que o usuário manda: validamos tipo e tamanho
    extensao = TIPOS_IMAGEM_PERMITIDOS.get(arquivo.content_type)
    if not extensao:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Envie uma imagem JPG, PNG ou WEBP")
    conteudo = await arquivo.read()
    if len(conteudo) > TAMANHO_MAXIMO:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Imagem maior que 5 MB")

    # Geramos um nome aleatório (uuid) em vez de usar o nome original do arquivo,
    # para evitar nomes repetidos e nomes maliciosos como "../../arquivo".
    PASTA_UPLOADS.mkdir(exist_ok=True)
    nome_arquivo = f"{uuid.uuid4().hex}{extensao}"
    (PASTA_UPLOADS / nome_arquivo).write_bytes(conteudo)
    return f"/uploads/{nome_arquivo}"


def apagar_imagem(caminho: str | None) -> None:
    """Apaga o arquivo do disco. Path(...).name pega só o nome, ignorando pastas."""
    if caminho:
        (PASTA_UPLOADS / Path(caminho).name).unlink(missing_ok=True)
