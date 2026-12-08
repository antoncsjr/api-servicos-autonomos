"""
Envio e remoção de imagens.

Dois tipos de foto, com regras de acesso DIFERENTES:
- PÚBLICAS (pasta uploads/): fotos de trabalhos e foto de perfil. Qualquer um
  vê, pelo endereço /uploads/<arquivo>. É a vitrine do prestador.
- PRIVADAS (pasta privado/): fotos de uma contestação. Mostram o interior da
  casa de alguém, então NÃO ficam num endereço público: só saem por uma rota
  que exige login e confere se a pessoa participa do pedido.

As regras de validação (tipo e tamanho) são as mesmas para as duas: escritas
uma vez só, uma correção vale para todas.
"""
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

PASTA_UPLOADS = Path("uploads")
PASTA_PRIVADA = Path("privado")
TIPOS_IMAGEM_PERMITIDOS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
TAMANHO_MAXIMO = 5 * 1024 * 1024  # 5 MB


async def ler_imagem(arquivo: UploadFile) -> tuple[bytes, str]:
    """Valida tipo e tamanho. Devolve (conteúdo, extensão). Nunca confie no arquivo enviado."""
    extensao = TIPOS_IMAGEM_PERMITIDOS.get(arquivo.content_type)
    if not extensao:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Envie uma imagem JPG, PNG ou WEBP")
    conteudo = await arquivo.read()
    if len(conteudo) > TAMANHO_MAXIMO:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Imagem maior que 5 MB")
    return conteudo, extensao


def _gravar(pasta: Path, conteudo: bytes, extensao: str) -> str:
    # Nome aleatório (uuid) em vez do nome original: evita nomes repetidos e
    # nomes maliciosos como "../../arquivo"
    pasta.mkdir(exist_ok=True)
    nome_arquivo = f"{uuid.uuid4().hex}{extensao}"
    (pasta / nome_arquivo).write_bytes(conteudo)
    return nome_arquivo


async def salvar_imagem(arquivo: UploadFile) -> str:
    """Foto PÚBLICA: grava em uploads/ e devolve o caminho público dela."""
    conteudo, extensao = await ler_imagem(arquivo)
    return f"/uploads/{_gravar(PASTA_UPLOADS, conteudo, extensao)}"


def salvar_imagem_privada(conteudo: bytes, extensao: str) -> str:
    """Foto PRIVADA (já validada por ler_imagem): grava em privado/ e devolve só o nome."""
    return _gravar(PASTA_PRIVADA, conteudo, extensao)


def caminho_privado(nome: str) -> Path:
    """Onde está a foto privada no disco. Path(...).name ignora qualquer pasta no nome."""
    return PASTA_PRIVADA / Path(nome).name


def apagar_imagem(caminho: str | None) -> None:
    """Apaga uma foto PÚBLICA do disco."""
    if caminho:
        (PASTA_UPLOADS / Path(caminho).name).unlink(missing_ok=True)


def apagar_imagem_privada(nome: str | None) -> None:
    if nome:
        caminho_privado(nome).unlink(missing_ok=True)
