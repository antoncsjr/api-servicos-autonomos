"""
Onde as fotos ficam guardadas (o "armazém").

Dois jeitos, escolhidos pela variável ARMAZEM_FOTOS:

- "pasta" (padrão): nas pastas uploads/ (públicas) e privado/ (privadas) do
  próprio computador. Ótimo para desenvolver. Num servidor, só serve se o disco
  for PERMANENTE: muitas hospedagens apagam o disco a cada atualização, e as
  fotos sumiriam junto.

- "s3": num armazenamento de arquivos na nuvem que fala a "língua do S3" (a da
  Amazon, que virou padrão): Amazon S3, Cloudflare R2, Backblaze B2... As fotos
  sobrevivem a qualquer atualização do servidor, e vários servidores enxergam
  as mesmas fotos.

O resto da API não sabe qual dos dois está em uso: ela só chama gravar, ler,
apagar e listar. As regras de acesso continuam na API: o balde (bucket) deve
ser PRIVADO, porque as fotos privadas (pedido, chat, disputa) mostram a casa de
alguém. Quem entrega as fotos é sempre a API, depois de conferir quem pediu.

Os tipos de foto são "publico" e "privado".
"""
from pathlib import Path

from app import config

TIPOS = ("publico", "privado")


class ArmazemPasta:
    """Fotos em pastas do disco. As pastas são lidas na hora (os testes trocam por pastas temporárias)."""

    def __init__(self, pasta_publica: Path | None = None, pasta_privada: Path | None = None):
        self._pastas = {"publico": pasta_publica, "privado": pasta_privada}

    def _pasta(self, tipo: str) -> Path:
        from app import arquivos  # as pastas padrão moram em arquivos.py
        escolhida = self._pastas[tipo]
        if escolhida is not None:
            return escolhida
        return arquivos.PASTA_UPLOADS if tipo == "publico" else arquivos.PASTA_PRIVADA

    def gravar(self, tipo: str, nome: str, conteudo: bytes) -> None:
        pasta = self._pasta(tipo)
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / nome).write_bytes(conteudo)

    def ler(self, tipo: str, nome: str) -> bytes | None:
        caminho = self._pasta(tipo) / nome
        return caminho.read_bytes() if caminho.is_file() else None

    def apagar(self, tipo: str, nome: str) -> None:
        (self._pasta(tipo) / nome).unlink(missing_ok=True)

    def listar(self, tipo: str) -> list[str]:
        pasta = self._pasta(tipo)
        return sorted(p.name for p in pasta.iterdir() if p.is_file()) if pasta.is_dir() else []


class ArmazemS3:
    """
    Fotos num balde (bucket) S3. Cada foto vira um "objeto" com o nome
    publico/<arquivo> ou privado/<arquivo>.
    """

    def __init__(self, balde: str, cliente=None):
        self.balde = balde
        self._cliente = cliente

    @property
    def cliente(self):
        if self._cliente is None:
            # Importado só aqui: quem usa o modo "pasta" nem precisa ter o boto3
            import boto3
            from botocore.config import Config

            self._cliente = boto3.client(
                "s3",
                endpoint_url=config.S3_ENDERECO or None,  # vazio = Amazon S3
                region_name=config.S3_REGIAO,
                aws_access_key_id=config.S3_CHAVE_ID,
                aws_secret_access_key=config.S3_CHAVE_SECRETA,
                # Sem isto, uma nuvem lenta prenderia a requisição por minutos
                config=Config(connect_timeout=5, read_timeout=20, retries={"max_attempts": 3}),
            )
        return self._cliente

    @staticmethod
    def _chave(tipo: str, nome: str) -> str:
        return f"{tipo}/{nome}"

    def gravar(self, tipo: str, nome: str, conteudo: bytes) -> None:
        self.cliente.put_object(Bucket=self.balde, Key=self._chave(tipo, nome), Body=conteudo)

    def ler(self, tipo: str, nome: str) -> bytes | None:
        try:
            resposta = self.cliente.get_object(Bucket=self.balde, Key=self._chave(tipo, nome))
        except self.cliente.exceptions.NoSuchKey:
            return None
        return resposta["Body"].read()

    def apagar(self, tipo: str, nome: str) -> None:
        # No S3, apagar o que não existe não dá erro (igual ao missing_ok da pasta)
        self.cliente.delete_object(Bucket=self.balde, Key=self._chave(tipo, nome))

    def listar(self, tipo: str) -> list[str]:
        nomes = []
        paginas = self.cliente.get_paginator("list_objects_v2").paginate(Bucket=self.balde, Prefix=f"{tipo}/")
        for pagina in paginas:
            nomes += [objeto["Key"].removeprefix(f"{tipo}/") for objeto in pagina.get("Contents", [])]
        return sorted(nomes)


_armazem_s3: ArmazemS3 | None = None


def armazem_atual() -> ArmazemPasta | ArmazemS3:
    """O armazém escolhido em ARMAZEM_FOTOS. O do S3 é criado uma vez e reaproveitado."""
    global _armazem_s3
    if config.ARMAZEM_FOTOS == "s3":
        if _armazem_s3 is None or _armazem_s3.balde != config.S3_BALDE:
            _armazem_s3 = ArmazemS3(config.S3_BALDE)
        return _armazem_s3
    return ArmazemPasta()
