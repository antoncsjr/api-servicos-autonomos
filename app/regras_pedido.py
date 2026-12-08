"""
Regras de negócio do pedido: a MÁQUINA DE ESTADOS.

    pendente ──→ aceito ──[código]──→ em_andamento ──→ aguardando_confirmacao ──→ concluido
       │  │         │                                       │        ↑    (cliente confirma
       │  ↓         ↓                                       │        │     ou o prazo passa)
       │ recusado  cancelado                                ↓        │
       ↓                                               em_disputa ───┘ (cliente retira)
    cancelado                                               │
                                                            └──→ cancelado (prestador devolve)

O JEITO JUSTO PARA OS DOIS LADOS:
  - O prestador só começa com o CÓDIGO que está no app do cliente: prova que ele foi lá.
  - O prestador sozinho não conclui: ele diz "terminei" e quem confirma é o cliente.
  - O cliente não pode "sumir" para não pagar: sem resposta no prazo, conclui sozinho.
  - O cliente pode contestar, mas precisa escrever o motivo. Aí o pagamento fica
    retido e os dois tentam se acertar (ou a equipe analisa as provas).

Em vez de espalhar vários "if" pelo código, a regra inteira fica numa TABELA:
"do status X, quem pode levar para o status Y?". Para mudar a regra do negócio,
basta mudar a tabela.

"QUEM" AQUI É O PAPEL NAQUELE PEDIDO, não o tipo da conta: a mesma pessoa
é cliente nos pedidos que fez e prestadora nos pedidos que recebeu.

Repare que este arquivo não sabe nada de FastAPI nem de banco de dados:
é Python puro. Isso deixa a regra fácil de entender e de testar.
"""
import enum

from app.models import StatusPedido


class Papel(str, enum.Enum):
    """O papel de uma pessoa EM UM PEDIDO."""
    CLIENTE = "cliente"      # quem fez o pedido
    PRESTADOR = "prestador"  # o dono do serviço pedido


CLIENTE = Papel.CLIENTE
PRESTADOR = Papel.PRESTADOR


def papel_no_pedido(usuario_id: int, cliente_id: int, prestador_id: int) -> Papel | None:
    """Que papel esta pessoa tem neste pedido? None = não participa dele."""
    if usuario_id == cliente_id:
        return CLIENTE
    if usuario_id == prestador_id:
        return PRESTADOR
    return None


# TRANSICOES[status_atual][novo_status] = quem pode fazer essa mudança
# (um papel, ou uma tupla quando os DOIS podem)
TRANSICOES: dict[StatusPedido, dict[StatusPedido, Papel | tuple[Papel, ...]]] = {
    StatusPedido.PENDENTE: {
        StatusPedido.ACEITO: PRESTADOR,
        StatusPedido.RECUSADO: PRESTADOR,
        StatusPedido.CANCELADO: CLIENTE,
    },
    StatusPedido.ACEITO: {
        StatusPedido.EM_ANDAMENTO: PRESTADOR,  # só com o código (rota /iniciar)
        # Os dois podem desistir antes de começar. O profissional precisa dizer
        # o motivo (ficou doente, imprevisto...): o cliente estava contando com ele
        StatusPedido.CANCELADO: (CLIENTE, PRESTADOR),
    },
    StatusPedido.EM_ANDAMENTO: {
        StatusPedido.AGUARDANDO_CONFIRMACAO: PRESTADOR,  # "terminei"
    },
    StatusPedido.AGUARDANDO_CONFIRMACAO: {
        StatusPedido.CONCLUIDO: CLIENTE,  # "ficou pronto"
        StatusPedido.EM_DISPUTA: CLIENTE,  # "tenho um problema" (rota /contestar)
    },
    StatusPedido.EM_DISPUTA: {
        StatusPedido.CONCLUIDO: CLIENTE,  # se acertaram: o cliente retira a contestação
        StatusPedido.CANCELADO: PRESTADOR,  # o prestador aceita devolver o pagamento
    },
    # Status finais: não saem para lugar nenhum
    StatusPedido.CONCLUIDO: {},
    StatusPedido.RECUSADO: {},
    StatusPedido.CANCELADO: {},
}

# Mudanças que precisam de algo a mais e por isso têm rota própria
# (não dá para fazer só com PATCH /status). O texto é a mensagem de erro que
# aparece NO APP, por isso fala com a pessoa e não com o programador; a rota
# certa fica no comentário:
ROTA_PROPRIA = {
    # POST /pedidos/{id}/iniciar
    StatusPedido.EM_ANDAMENTO: "Para iniciar, digite o código de 4 números que aparece no app do cliente.",
    # POST /pedidos/{id}/contestar
    StatusPedido.EM_DISPUTA: "Para contestar, conte o que aconteceu (motivo obrigatório).",
}


class TransicaoInvalida(Exception):
    """A mudança não existe na tabela (ex.: pendente -> concluido)."""


class SemPermissao(Exception):
    """A mudança existe, mas é a outra pessoa que pode fazê-la."""


def validar_transicao(atual: StatusPedido, novo: StatusPedido, quem: Papel) -> None:
    """Não devolve nada se estiver tudo certo; levanta uma exceção se não estiver."""
    permitidas = TRANSICOES[atual]
    if novo not in permitidas:
        opcoes = ", ".join(s.value for s in permitidas) or "nenhuma (status final)"
        raise TransicaoInvalida(
            f"Não é possível ir de '{atual.value}' para '{novo.value}'. Opções: {opcoes}"
        )
    quem_pode = permitidas[novo] if isinstance(permitidas[novo], tuple) else (permitidas[novo],)
    if quem not in quem_pode:
        raise SemPermissao(f"Apenas o {quem_pode[0].value} pode mudar o pedido para '{novo.value}'")
