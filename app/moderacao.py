"""
Filtro de palavras ofensivas nos textos PÚBLICOS (nome, bio, anúncio, legenda de
foto do portfólio, avaliação e resposta à avaliação).

Por quê? A App Store (diretriz 1.2) exige, em app onde as pessoas publicam texto:
filtro de conteúdo ofensivo + denúncia + bloqueio + contato. Os três últimos o app
já tinha; este é o filtro.

Como funciona: o texto é "normalizado" (sem acento, minúsculo, "p0rr4" vira
"porra", "merdaaaa" vira "merda") e cortado em palavras. Se alguma palavra
estiver na lista, o texto é recusado com uma mensagem pedindo para reescrever.

O que ele NÃO faz (de propósito):
- Não olha o chat: a conversa é privada entre cliente e profissional, e lá vale a
  denúncia. Barrar palavrão numa conversa particular atrapalha mais do que ajuda.
- Não procura PEDAÇOS de palavra: "cu" não barra "custo", "puta" não barra
  "computador". Só a palavra inteira.
- Não pega tudo: quem quiser ofender acha um jeito. O filtro tira o grosso; o resto
  chega pela denúncia e a equipe decide.

Para mudar a lista: edite PALAVRAS abaixo (sem acento, minúsculas) e rode os testes.
"""
import re
import unicodedata

# Palavrões, xingamentos e abreviações comuns. Ficam de fora palavras com outro
# sentido comum (ex.: "rola", "pica" de pica-pau, "veado" o animal, "piranha" o peixe).
PALAVRAS = {
    "arrombado", "arrombada", "babaca", "bosta", "buceta", "boceta", "cacete", "caralho", "corno", "corna",
    "cu", "cuzao", "cuzona", "desgracado", "desgracada", "escroto", "escrota", "foda", "fodase", "foder",
    "fodido", "fodida", "fudido", "fudida", "idiota", "imbecil", "merda", "otario", "otaria", "porra",
    "punheta", "puta", "puto", "putaria", "retardado", "retardada", "vadia", "vagabundo", "vagabunda",
    "viado", "xoxota",
    # Abreviações
    "fdp", "pqp", "vsf", "tnc", "krl", "crl",
}

# Números e símbolos usados para disfarçar letras
_DISFARCES = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})
_LETRA_REPETIDA = re.compile(r"(.)\1+")
_PALAVRA = re.compile(r"[a-z]+")


def _encolher(palavra: str) -> str:
    """"porraaa" e "porra" viram a mesma coisa: "pora". Letras repetidas contam uma vez."""
    return _LETRA_REPETIDA.sub(r"\1", palavra)


_PROIBIDAS = {_encolher(p) for p in PALAVRAS}


def _palavras(texto: str) -> list[str]:
    sem_acento = unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().lower()
    # Os disfarces só valem DENTRO de uma palavra ("p0rr4"), não em números soltos ("R$ 50")
    pedacos = re.findall(r"[a-z0-9@$]+", sem_acento)
    return [
        _encolher(palavra)
        for pedaco in pedacos if re.search(r"[a-z]", pedaco)
        for palavra in _PALAVRA.findall(pedaco.translate(_DISFARCES))
    ]


def tem_ofensa(texto: str | None) -> bool:
    if not texto:
        return False
    for palavra in _palavras(texto):
        # Plural: "otarios" -> "otario"
        if palavra in _PROIBIDAS or (palavra.endswith("s") and palavra[:-1] in _PROIBIDAS):
            return True
    return False


MENSAGEM = "Esse texto tem palavras ofensivas. Reescreva sem elas, por favor."


def sem_ofensa(texto: str | None) -> str | None:
    """Para usar nos validadores do Pydantic: devolve o texto, ou recusa."""
    if tem_ofensa(texto):
        raise ValueError(MENSAGEM)
    return texto
