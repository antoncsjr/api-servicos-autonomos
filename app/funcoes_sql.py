"""
Funções SQL que a busca usa, para o PostgreSQL.

No SQLite, a API "ensina" ao banco duas funções feitas em Python toda vez que
abre uma conexão (veja database.py). O PostgreSQL não roda Python: lá as mesmas
funções são criadas DENTRO do banco, escritas em SQL, uma vez só:
  - pela migration que as criou (no servidor);
  - por create_all, logo depois de criar as tabelas (nos testes).

sem_acento(texto): "João" -> "joao". A tabela de letras abaixo foi GERADA a partir
da sem_acento do Python (database.py), para os dois bancos acharem exatamente as
mesmas coisas. As letras depois do fim da tabela "para" são apagadas (ex.: "ß"),
como o Python também faz. (O PostgreSQL tem a extensão unaccent, mas nem toda
hospedagem deixa instalar extensões: SQL puro funciona em qualquer uma.)

distancia_km(lat1, lon1, lat2, lon2): a mesma fórmula de Haversine de distancia.py.
"""
from sqlalchemy import text

# Letras com acento (e, no fim, as que são apagadas)
LETRAS_DE = "ÀÁÂÃÄÅÇÈÉÊËÌÍÎÏÑÒÓÔÕÖÙÚÛÜÝàáâãäåçèéêëìíîïñòóôõöùúûüýÿĀāĂăĄąĆćĈĉĊċČčĎďĒēĔĕĖėĘęĚěĜĝĞğĠġĢģĤĥĨĩĪīĬĭĮįİĴĵĶķĹĺĻļĽľŃńŅņŇňŌōŎŏŐőŔŕŖŗŘřŚśŜŝŞşŠšŢţŤťŨũŪūŬŭŮůŰűŲųŴŵŶŷŸŹźŻżŽžÆÐØÞßæðøþĐđĦħıĲĳĸĿŀŁłŉŊŋŒœŦŧſ"
# O que cada uma vira (já minúscula)
LETRAS_PARA = "aaaaaaceeeeiiiinooooouuuuyaaaaaaceeeeiiiinooooouuuuyyaaaaaaccccccccddeeeeeeeeeegggggggghhiiiiiiiiijjkkllllllnnnnnnoooooorrrrrrssssssssttttuuuuuuuuuuuuwwyyyzzzzzz"

SEM_ACENTO = f"""
CREATE OR REPLACE FUNCTION sem_acento(texto text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT lower(translate(texto, '{LETRAS_DE}', '{LETRAS_PARA}'))
$$
"""

# least(1, ...): um arredondamento do computador não pode passar de 1 no asin
DISTANCIA_KM = """
CREATE OR REPLACE FUNCTION distancia_km(lat1 float8, lon1 float8, lat2 float8, lon2 float8)
RETURNS float8 LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT 2 * 6371.0 * asin(least(1.0, sqrt(
        power(sin(radians(lat2 - lat1) / 2), 2)
        + cos(radians(lat1)) * cos(radians(lat2)) * power(sin(radians(lon2 - lon1) / 2), 2)
    )))
$$
"""

FUNCOES = (SEM_ACENTO, DISTANCIA_KM)


def criar_funcoes(conexao) -> None:
    """Cria (ou atualiza) as funções. Só faz algo no PostgreSQL."""
    if conexao.dialect.name != "postgresql":
        return
    for funcao in FUNCOES:
        conexao.execute(text(funcao))


def apagar_funcoes(conexao) -> None:
    if conexao.dialect.name != "postgresql":
        return
    conexao.execute(text("DROP FUNCTION IF EXISTS sem_acento(text)"))
    conexao.execute(text("DROP FUNCTION IF EXISTS distancia_km(float8, float8, float8, float8)"))
