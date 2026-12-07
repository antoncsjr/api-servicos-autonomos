"""
TESTES DE UNIDADE da máquina de estados.

Diferente dos outros testes, aqui não tem API, banco nem login: testamos só a
função validar_transicao, isolada. São os testes mais rápidos e simples que existem.
(Os outros arquivos fazem TESTES DE INTEGRAÇÃO: testam várias partes juntas.)
"""
import pytest

from app.models import StatusPedido as S
from app.models import TipoUsuario
from app.regras_pedido import SemPermissao, TransicaoInvalida, validar_transicao

CLIENTE = TipoUsuario.CLIENTE
PRESTADOR = TipoUsuario.PRESTADOR


@pytest.mark.parametrize("atual, novo, quem", [
    (S.PENDENTE, S.ACEITO, PRESTADOR),
    (S.PENDENTE, S.RECUSADO, PRESTADOR),
    (S.PENDENTE, S.CANCELADO, CLIENTE),
    (S.ACEITO, S.EM_ANDAMENTO, PRESTADOR),
    (S.ACEITO, S.CANCELADO, CLIENTE),
    (S.EM_ANDAMENTO, S.CONCLUIDO, PRESTADOR),
])
def test_transicoes_permitidas(atual, novo, quem):
    validar_transicao(atual, novo, quem)  # não pode levantar exceção


@pytest.mark.parametrize("atual, novo", [
    (S.PENDENTE, S.CONCLUIDO),       # pular etapas
    (S.PENDENTE, S.EM_ANDAMENTO),
    (S.EM_ANDAMENTO, S.CANCELADO),   # serviço já começou
    (S.CONCLUIDO, S.PENDENTE),       # status finais não mudam
    (S.RECUSADO, S.ACEITO),
    (S.CANCELADO, S.PENDENTE),
    (S.ACEITO, S.ACEITO),            # "mudar" para o mesmo status
])
def test_transicoes_que_nao_existem(atual, novo):
    with pytest.raises(TransicaoInvalida):
        validar_transicao(atual, novo, PRESTADOR)


@pytest.mark.parametrize("atual, novo, quem", [
    (S.PENDENTE, S.ACEITO, CLIENTE),        # cliente não aceita o próprio pedido
    (S.PENDENTE, S.CANCELADO, PRESTADOR),   # prestador recusa, não cancela
    (S.EM_ANDAMENTO, S.CONCLUIDO, CLIENTE),
])
def test_transicao_feita_pela_pessoa_errada(atual, novo, quem):
    with pytest.raises(SemPermissao):
        validar_transicao(atual, novo, quem)
