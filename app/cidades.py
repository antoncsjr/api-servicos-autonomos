"""
Cidades PADRONIZADAS: a lista oficial de municípios do IBGE.

Por que uma lista, e não texto livre?
Com texto livre, "Sao Paulo", "são paulo" e "SP capital" virariam três cidades
diferentes, e quem procura um profissional "em São Paulo" não acharia os outros.
Com a lista, toda conta guarda o nome OFICIAL ("São Paulo"), sempre igual.

De onde vem: app/dados/municipios_ibge.json, gerado da API pública do IBGE
(servicodados.ibge.gov.br/api/v1/localidades/municipios). Cada linha é
[código IBGE, nome, UF]. O arquivo fica no projeto (e não é buscado no IBGE a
cada pedido) para a API não depender de outro site no ar para funcionar.
Município novo é raro (o último foi em 2025): basta gerar o arquivo de novo.
"""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

ARQUIVO = Path(__file__).parent / "dados" / "municipios_ibge.json"


def simplificar(texto: str) -> str:
    """
    Versão "para comparar" de um nome: sem acento, minúscula, e qualquer coisa
    que não seja letra ou número vira espaço.
    "São Paulo" -> "sao paulo" | "Alta Floresta D'Oeste" -> "alta floresta d oeste"
    """
    sem_acento = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acento.lower()).split())


@lru_cache  # lê o arquivo UMA vez só; depois fica na memória (são ~5.570 cidades)
def _carregar() -> dict[str, list[tuple[int, str]]]:
    """{"SP": [(3550308, "São Paulo"), ...], ...}"""
    por_uf: dict[str, list[tuple[int, str]]] = {}
    for codigo, nome, uf in json.loads(ARQUIVO.read_text(encoding="utf-8")):
        por_uf.setdefault(uf, []).append((codigo, nome))
    return por_uf


@lru_cache
def _indice() -> dict[tuple[str, str], str]:
    """{("SP", "sao paulo"): "São Paulo", ...}: acha o nome oficial na hora."""
    return {
        (uf, simplificar(nome)): nome
        for uf, cidades in _carregar().items()
        for _, nome in cidades
    }


def nome_oficial(cidade: str, uf: str) -> str | None:
    """O nome oficial da cidade naquele estado, ou None se não existir lá."""
    return _indice().get((uf.upper(), simplificar(cidade)))


def validar(cidade: str, uf: str) -> str:
    """Devolve o nome oficial ou dá erro (vira 422 com esta mensagem)."""
    oficial = nome_oficial(cidade, uf)
    if not oficial:
        raise ValueError(f"Não encontramos a cidade \"{cidade.strip()}\" em {uf}. Escolha uma cidade da lista.")
    return oficial


def para_filtro(cidade: str, uf: str | None) -> str:
    """
    O texto usado no filtro da busca/timeline. Com o estado, troca pelo nome
    oficial ("sao paulo" + SP -> "São Paulo"), que é como está salvo nas contas.
    Sem o estado (ou cidade fora da lista), usa o que veio, sem espaços sobrando.
    """
    return (uf and nome_oficial(cidade, uf)) or cidade.strip()


# As 5 grandes regiões do Brasil (IBGE) e os estados de cada uma.
# A busca do app filtra por região: "Nordeste" = qualquer um destes 9 estados.
REGIOES = {
    "norte": ("AC", "AP", "AM", "PA", "RO", "RR", "TO"),
    "nordeste": ("AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"),
    "centro_oeste": ("DF", "GO", "MT", "MS"),
    "sudeste": ("ES", "MG", "RJ", "SP"),
    "sul": ("PR", "RS", "SC"),
}


def filtro_de_regiao(cidade: str | None, uf: str | None, regiao: str | None = None):
    """
    Condição SQL "este profissional atende nesta região": mora lá OU marcou a
    cidade em "Onde atendo". Usada na busca e na timeline. None = sem filtro.

    regiao (ex.: "nordeste"): mora num estado da região OU atende em alguma
    cidade de um estado dela.
    """
    from sqlalchemy import and_, exists, or_  # aqui dentro: evita import circular com models

    from app import models

    cidade = (cidade or "").strip()
    if not cidade and not uf and not regiao:
        return None
    mora, atende = [], [models.AreaAtendimento.usuario_id == models.Usuario.id]
    if regiao:
        estados = REGIOES[regiao]
        mora.append(models.Usuario.uf.in_(estados))
        atende.append(models.AreaAtendimento.uf.in_(estados))
    if cidade:
        alvo = para_filtro(cidade, uf)
        mora.append(models.Usuario.cidade.ilike(alvo))
        atende.append(models.AreaAtendimento.cidade.ilike(alvo))
    if uf:
        mora.append(models.Usuario.uf == uf.upper())
        atende.append(models.AreaAtendimento.uf == uf.upper())
    return or_(and_(*mora), exists().where(*atende))


def listar(uf: str, busca: str | None = None) -> list[tuple[int, str]]:
    """Cidades do estado, em ordem alfabética. Com busca: só as que contêm o texto."""
    cidades = _carregar().get(uf.upper(), [])
    if busca and busca.strip():
        alvo = simplificar(busca)
        cidades = [c for c in cidades if alvo in simplificar(c[1])]
    return sorted(cidades, key=lambda c: simplificar(c[1]))
