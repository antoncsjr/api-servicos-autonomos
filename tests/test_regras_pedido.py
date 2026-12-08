"""
TESTES DE UNIDADE da máquina de estados.

Diferente dos outros testes, aqui não tem API, banco nem login: testamos só a
função validar_transicao, isolada. São os testes mais rápidos e simples que existem.
(Os outros arquivos fazem TESTES DE INTEGRAÇÃO: testam várias partes juntas.)
"""
import pytest

from app.models import StatusPedido as S
from app.regras_pedido import (
    CLIENTE, PRESTADOR, SemPermissao, TransicaoInvalida, papel_no_pedido, validar_transicao,
)


def test_papel_e_decidido_pelo_pedido():
    # A mesma pessoa (id 7) é cliente num pedido e prestadora em outro
    assert papel_no_pedido(7, cliente_id=7, prestador_id=3) == CLIENTE
    assert papel_no_pedido(7, cliente_id=5, prestador_id=7) == PRESTADOR
    assert papel_no_pedido(7, cliente_id=5, prestador_id=3) is None


@pytest.mark.parametrize("atual, novo, quem", [
    (S.PENDENTE, S.ACEITO, PRESTADOR),
    (S.PENDENTE, S.RECUSADO, PRESTADOR),
    (S.PENDENTE, S.CANCELADO, CLIENTE),
    (S.ACEITO, S.EM_ANDAMENTO, PRESTADOR),
    (S.ACEITO, S.CANCELADO, CLIENTE),
    (S.ACEITO, S.CANCELADO, PRESTADOR),                     # imprevisto: com motivo
    (S.EM_ANDAMENTO, S.AGUARDANDO_CONFIRMACAO, PRESTADOR),  # "terminei"
    (S.AGUARDANDO_CONFIRMACAO, S.CONCLUIDO, CLIENTE),       # "ficou pronto"
    (S.AGUARDANDO_CONFIRMACAO, S.EM_DISPUTA, CLIENTE),      # "tenho um problema"
    (S.EM_DISPUTA, S.CONCLUIDO, CLIENTE),                   # retira a contestação
    (S.EM_DISPUTA, S.CANCELADO, PRESTADOR),                 # devolve o pagamento
])
def test_transicoes_permitidas(atual, novo, quem):
    validar_transicao(atual, novo, quem)  # não pode levantar exceção


@pytest.mark.parametrize("atual, novo", [
    (S.PENDENTE, S.CONCLUIDO),       # pular etapas
    (S.PENDENTE, S.EM_ANDAMENTO),
    (S.EM_ANDAMENTO, S.CANCELADO),   # serviço já começou
    (S.EM_ANDAMENTO, S.CONCLUIDO),   # ninguém conclui sem passar pela confirmação do cliente
    (S.AGUARDANDO_CONFIRMACAO, S.CANCELADO),  # depois do "terminei", só confirma ou contesta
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
    (S.EM_ANDAMENTO, S.AGUARDANDO_CONFIRMACAO, CLIENTE),  # quem diz "terminei" é o prestador
    (S.AGUARDANDO_CONFIRMACAO, S.CONCLUIDO, PRESTADOR),   # o prestador NÃO confirma o próprio trabalho
    (S.EM_DISPUTA, S.CONCLUIDO, PRESTADOR),               # nem encerra a disputa a favor dele
    (S.EM_DISPUTA, S.CANCELADO, CLIENTE),                 # nem o cliente pega o dinheiro de volta sozinho
])
def test_transicao_feita_pela_pessoa_errada(atual, novo, quem):
    with pytest.raises(SemPermissao):
        validar_transicao(atual, novo, quem)
