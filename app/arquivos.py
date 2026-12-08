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

POR QUE A FOTO É "REDESENHADA" (Pillow) ANTES DE SER GUARDADA?
1. O tipo que o celular diz ("image/png") é só um rótulo: qualquer um pode mandar
   um arquivo qualquer com esse rótulo. Abrindo com o Pillow, só passa o que é
   imagem DE VERDADE.
2. Fotos de celular carregam metadados (EXIF), entre eles o GPS de onde foram
   tiradas. Numa foto pública de um trabalho feito na casa do cliente, isso
   entregaria o endereço dele para qualquer um (LGPD). Redesenhando a imagem só
   com os pixels, os metadados ficam para trás.
3. Imagens "bomba" (um arquivo pequeno que vira bilhões de pixels ao abrir)
   derrubariam o servidor: há um limite de pixels.
"""
import io
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from PIL import Image, ImageOps, UnidentifiedImageError

PASTA_UPLOADS = Path("uploads")
PASTA_PRIVADA = Path("privado")
TIPOS_IMAGEM_PERMITIDOS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
# Formato que o Pillow reconhece no conteúdo -> extensão gravada
FORMATOS_PILLOW = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
TAMANHO_MAXIMO = 5 * 1024 * 1024  # 5 MB
PIXELS_MAXIMOS = 40_000_000  # ~ uma foto de 40 megapixels; acima disso é suspeito
LADO_MAXIMO = 2560  # fotos maiores são reduzidas: ninguém precisa de 8000 px num celular
_PEDACO = 64 * 1024

# Acima deste número de pixels o Pillow se recusa a abrir (proteção contra "bomba")
Image.MAX_IMAGE_PIXELS = PIXELS_MAXIMOS

_NAO_E_IMAGEM = "Envie uma imagem JPG, PNG ou WEBP"


async def _ler_com_limite(arquivo: UploadFile) -> bytes:
    """Lê aos pedaços e PARA assim que passar do limite (não guarda 1 GB na memória)."""
    partes, total = [], 0
    while pedaco := await arquivo.read(_PEDACO):
        total += len(pedaco)
        if total > TAMANHO_MAXIMO:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Imagem maior que 5 MB")
        partes.append(pedaco)
    return b"".join(partes)


def _limpar_imagem(conteudo: bytes) -> tuple[bytes, str]:
    """Abre, confere e redesenha a imagem SEM metadados. Roda fora do loop (é pesado)."""
    try:
        with Image.open(io.BytesIO(conteudo)) as imagem:
            formato = imagem.format
            if formato not in FORMATOS_PILLOW:
                raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, _NAO_E_IMAGEM)
            # Gira a foto de acordo com o EXIF ANTES de jogar o EXIF fora
            # (senão a foto tirada "de pé" apareceria deitada)
            imagem = ImageOps.exif_transpose(imagem)
            imagem.thumbnail((LADO_MAXIMO, LADO_MAXIMO))
            saida = io.BytesIO()
            if formato == "JPEG":
                if imagem.mode not in ("RGB", "L"):
                    imagem = imagem.convert("RGB")
                imagem.save(saida, "JPEG", quality=88, optimize=True)
            elif formato == "PNG":
                imagem.save(saida, "PNG", optimize=True)
            else:
                imagem.save(saida, "WEBP", quality=88)
            # save() sem exif=/pnginfo= não copia metadados: sai só a imagem
            return saida.getvalue(), FORMATOS_PILLOW[formato]
    except HTTPException:
        raise
    except Image.DecompressionBombError:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Imagem com resolução grande demais")
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        # Arquivo corrompido ou que só FINGE ser imagem
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, _NAO_E_IMAGEM)


async def ler_imagem(arquivo: UploadFile) -> tuple[bytes, str]:
    """Valida e limpa a imagem. Devolve (conteúdo limpo, extensão). Nunca confie no arquivo enviado."""
    if arquivo.content_type not in TIPOS_IMAGEM_PERMITIDOS:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, _NAO_E_IMAGEM)
    conteudo = await _ler_com_limite(arquivo)
    return await run_in_threadpool(_limpar_imagem, conteudo)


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
