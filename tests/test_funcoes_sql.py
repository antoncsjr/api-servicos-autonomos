"""
As funções da busca precisam dar o MESMO resultado no SQLite (feitas em Python,
database.py) e no PostgreSQL (feitas em SQL, funcoes_sql.py). Senão, uma busca
que funciona no computador falharia no servidor.

Estes testes rodam no banco que estiver em uso: SQLite (o normal) ou o
PostgreSQL de teste (com TESTE_DATABASE_URL).
"""
import pytest
from sqlalchemy import text

from app import funcoes_sql
from app.database import sem_acento
from app.distancia import distancia_km

TEXTOS = [
    "João", "CORAÇÃO", "Elétrica", "ÁGUA", "Pão de Açúcar", "Ñandú", "Straße", "Øre",
    "Instalação de chuveiro", "100% garantido", "a_b", "",
]


def test_tabela_de_letras_foi_gerada_da_funcao_do_python():
    # Cada letra da tabela vira o mesmo que a sem_acento do Python devolve
    para = funcoes_sql.LETRAS_PARA
    for i, letra in enumerate(funcoes_sql.LETRAS_DE):
        esperado = para[i] if i < len(para) else ""  # depois do fim de "para": apagada
        assert sem_acento(letra) == esperado, letra


@pytest.mark.parametrize("texto", TEXTOS)
def test_sem_acento_igual_no_banco_e_no_python(db, texto):
    no_banco = db.execute(text("SELECT sem_acento(:t)"), {"t": texto}).scalar_one()
    assert no_banco == sem_acento(texto)


def test_distancia_igual_no_banco_e_no_python(db):
    recife, sao_paulo = (-8.05, -34.9), (-23.55, -46.63)
    no_banco = db.execute(
        text("SELECT distancia_km(:a, :b, :c, :d)"),
        {"a": recife[0], "b": recife[1], "c": sao_paulo[0], "d": sao_paulo[1]},
    ).scalar_one()
    assert no_banco == pytest.approx(distancia_km(*recife, *sao_paulo))
    assert no_banco == pytest.approx(2129, abs=1)


def test_distancia_sem_coordenada_e_vazia(db):
    assert db.execute(text("SELECT distancia_km(NULL, 1.0, 2.0, 3.0)")).scalar_one() is None
