"""
Regras de negócio do pedido: a MÁQUINA DE ESTADOS.

    pendente ──→ aceito ──→ em_andamento ──→ concluido
       │  │         │
       │  ↓         ↓
       │ recusado  cancelado
       ↓
    cancelado

Em vez de espalhar vários "if" pelo código, a regra inteira fica numa TABELA:
"do status X, quem pode levar para o status Y?". Para mudar a regra do negócio,
basta mudar a tabela.

Repare que este arquivo não sabe nada de FastAPI nem de banco de dados:
é Python puro. Isso deixa a regra fácil de entender e de testar.
"""
from app.models import StatusPedido, TipoUsuario

CLIENTE = TipoUsuario.CLIENTE
PRESTADOR = TipoUsuario.PRESTADOR

# TRANSICOES[status_atual][novo_status] = quem pode fazer essa mudança
TRANSICOES: dict[StatusPedido, dict[StatusPedido, TipoUsuario]] = {
    StatusPedido.PENDENTE: {
        StatusPedido.ACEITO: PRESTADOR,
        StatusPedido.RECUSADO: PRESTADOR,
        StatusPedido.CANCELADO: CLIENTE,
    },
    StatusPedido.ACEITO: {
        StatusPedido.EM_ANDAMENTO: PRESTADOR,
        StatusPedido.CANCELADO: CLIENTE,
    },
    StatusPedido.EM_ANDAMENTO: {
        StatusPedido.CONCLUIDO: PRESTADOR,
    },
    # Status finais: não saem para lugar nenhum
    StatusPedido.CONCLUIDO: {},
    StatusPedido.RECUSADO: {},
    StatusPedido.CANCELADO: {},
}


class TransicaoInvalida(Exception):
    """A mudança não existe na tabela (ex.: pendente -> concluido)."""


class SemPermissao(Exception):
    """A mudança existe, mas é a outra pessoa que pode fazê-la."""


def validar_transicao(atual: StatusPedido, novo: StatusPedido, quem: TipoUsuario) -> None:
    """Não devolve nada se estiver tudo certo; levanta uma exceção se não estiver."""
    permitidas = TRANSICOES[atual]
    if novo not in permitidas:
        opcoes = ", ".join(s.value for s in permitidas) or "nenhuma (status final)"
        raise TransicaoInvalida(
            f"Não é possível ir de '{atual.value}' para '{novo.value}'. Opções: {opcoes}"
        )
    if permitidas[novo] != quem:
        raise SemPermissao(f"Apenas o {permitidas[novo].value} pode mudar o pedido para '{novo.value}'")
