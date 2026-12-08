"""
Avisos para as pessoas: guardar no banco e mandar para o celular (push).

Como funciona:
  1. Algo acontece (ex.: o prestador aceitou o pedido).
  2. avisar(...) grava uma Notificacao para quem precisa saber (o cliente).
  3. Se essa pessoa tem celulares registrados, mandamos um push pela Expo,
     que entrega na Apple/Google. Isso roda numa "thread" separada: a resposta
     da API não fica esperando a internet da Expo.

Se o push falhar (sem internet, celular sem permissão...), nada quebra: o
aviso está salvo e o app mostra no sininho na próxima vez que perguntar.

Privacidade: o push passa pelos servidores da Expo e da Apple/Google, então
o texto é curto e NUNCA leva endereço, telefone ou o conteúdo do chat.
"""
import json
import logging
import threading
import urllib.request

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import config, models

log = logging.getLogger(__name__)


def primeiro_nome(usuario: models.Usuario) -> str:
    return usuario.nome.split()[0] if usuario.nome else "Alguém"


# Avisos OPCIONAIS: tipo -> a preferência (coluna do Usuario) que liga o push dele.
# Tipo fora desta lista = essencial (pedido, pagamento, conta): push sempre.
PREFERENCIA_DO_TIPO = {
    "mensagem": "push_mensagens",
    "lembrete_horario": "push_lembretes",
    "lembrete_avaliar": "push_lembretes",
    "avaliacao_respondida": "push_avaliacoes",
}


def quer_push(para: models.Usuario, tipo: str) -> bool:
    """A pessoa quer que este tipo de aviso faça o celular tocar?"""
    preferencia = PREFERENCIA_DO_TIPO.get(tipo)
    return preferencia is None or bool(getattr(para, preferencia))


def avisar(
    db: Session,
    para: models.Usuario,
    tipo: str,
    titulo: str,
    texto: str,
    pedido: models.Pedido | None = None,
) -> models.Notificacao | None:
    """Grava o aviso e manda o push. Quem excluiu a conta não recebe nada."""
    if para.anonimizado_em is not None:
        return None
    aviso = models.Notificacao(
        usuario_id=para.id, tipo=tipo, titulo=titulo[:80], texto=texto[:200],
        pedido_id=pedido.id if pedido else None,
    )
    db.add(aviso)
    db.commit()

    tokens = db.scalars(select(models.AparelhoPush.token).where(models.AparelhoPush.usuario_id == para.id)).all()
    # O aviso fica no sininho de qualquer jeito; só o push respeita a preferência
    if tokens and config.PUSH_ATIVO and quer_push(para, tipo):
        mensagens = [
            {
                "to": token,
                "title": aviso.titulo,
                "body": aviso.texto,
                "sound": "default",
                # O app usa isto para abrir o pedido certo quando a pessoa toca no aviso
                "data": {"notificacao_id": aviso.id, "pedido_id": aviso.pedido_id, "tipo": tipo},
            }
            for token in tokens
        ]
        despachar(mensagens)
    return aviso


def despachar(mensagens: list[dict]) -> None:
    """Envia em segundo plano. (Nos testes, esta função é trocada por uma que só anota.)"""
    threading.Thread(target=enviar_para_expo, args=(mensagens,), daemon=True).start()


def enviar_para_expo(mensagens: list[dict]) -> None:
    """POST na API de push da Expo. Até 100 mensagens por vez."""
    cabecalhos = {"Accept": "application/json", "Content-Type": "application/json"}
    if config.EXPO_ACCESS_TOKEN:
        cabecalhos["Authorization"] = f"Bearer {config.EXPO_ACCESS_TOKEN}"
    try:
        requisicao = urllib.request.Request(
            config.EXPO_PUSH_URL, data=json.dumps(mensagens).encode(), headers=cabecalhos, method="POST",
        )
        with urllib.request.urlopen(requisicao, timeout=10) as resposta:
            resultado = json.load(resposta)
    except Exception:  # sem internet, Expo fora do ar...: o aviso já está salvo no banco
        log.warning("Não foi possível enviar o push", exc_info=True)
        return
    esquecer_aparelhos_desativados(mensagens, resultado.get("data", []))


def esquecer_aparelhos_desativados(mensagens: list[dict], recibos: list[dict]) -> None:
    """
    "DeviceNotRegistered" = o app foi apagado daquele celular (ou a permissão
    foi tirada). Apagamos o endereço: não adianta (nem é certo) continuar mandando.
    """
    mortos = [
        mensagem["to"]
        for mensagem, recibo in zip(mensagens, recibos)
        if recibo.get("details", {}).get("error") == "DeviceNotRegistered"
    ]
    if not mortos:
        return
    from app.database import SessionLocal  # aqui dentro: esta função roda fora de uma requisição

    with SessionLocal() as db:
        db.execute(delete(models.AparelhoPush).where(models.AparelhoPush.token.in_(mortos)))
        db.commit()


# ---------- Textos dos avisos de mudança de status ----------
# {quem} = primeiro nome de quem fez a ação | {servico} = título do serviço
# Chave: o novo status. Valor: (tipo, título, texto) para a OUTRA pessoa do pedido.
TEXTOS_STATUS = {
    models.StatusPedido.ACEITO: (
        "pedido_aceito", "Pedido aceito!", "{quem} aceitou \"{servico}\". Faça o pagamento pelo app para confirmar.",
    ),
    models.StatusPedido.RECUSADO: (
        "pedido_recusado", "Pedido recusado", "{quem} não pode atender \"{servico}\". Procure outro profissional.",
    ),
    models.StatusPedido.CANCELADO: (
        "pedido_cancelado", "Pedido cancelado", "{quem} cancelou o pedido \"{servico}\".",
    ),
    models.StatusPedido.AGUARDANDO_CONFIRMACAO: (
        "aguardando_confirmacao", "Serviço terminado",
        "{quem} disse que terminou \"{servico}\". Confira e confirme no app.",
    ),
    models.StatusPedido.CONCLUIDO: (
        "pedido_concluido", "Serviço confirmado!", "{quem} confirmou \"{servico}\". O pagamento foi liberado para você.",
    ),
}


def avisar_mudanca_de_status(db: Session, pedido: models.Pedido, quem_fez: models.Usuario) -> None:
    """Avisa a OUTRA pessoa do pedido que o status mudou."""
    textos = TEXTOS_STATUS.get(pedido.status)
    if not textos:
        return
    tipo, titulo, texto = textos
    outra = pedido.prestador if quem_fez.id == pedido.cliente_id else pedido.cliente
    texto = texto.format(quem=primeiro_nome(quem_fez), servico=pedido.servico.titulo)
    if pedido.status == models.StatusPedido.CANCELADO and quem_fez.id == pedido.prestador_id             and pedido.contestado_em is None:
        # O profissional desistiu de um pedido aceito: o cliente precisa saber
        # logo, para procurar outro (e que o dinheiro volta, se já pagou)
        titulo = "Pedido cancelado pelo profissional"
        texto = f"{primeiro_nome(quem_fez)} precisou cancelar \"{pedido.servico.titulo}\"."
        if pedido.pagamento and pedido.pagamento.status in (
            models.StatusPagamento.RETIDO, models.StatusPagamento.DEVOLVIDO,  # pago (devolvendo ou devolvido)
        ):
            texto += " Seu pagamento será devolvido."
    if pedido.motivo_cancelamento:
        # O motivo é texto livre: fica no pedido, não no push (aparece na tela bloqueada)
        texto += " Toque para ver o motivo."
    avisar(db, outra, tipo, titulo, texto, pedido)


def avisar_conclusao_pelo_prazo(db: Session, pedido: models.Pedido) -> None:
    """
    O cliente não confirmou nem contestou dentro do prazo: o pedido foi
    concluído sozinho. Os DOIS precisam saber (ninguém apertou nada).
    """
    servico = pedido.servico.titulo
    avisar(
        db, pedido.prestador, "pedido_concluido", "Serviço concluído",
        f"O prazo para {primeiro_nome(pedido.cliente)} confirmar \"{servico}\" terminou. "
        "O serviço foi concluído e o pagamento vai para a sua conta.", pedido,
    )
    avisar(
        db, pedido.cliente, "pedido_concluido", "Serviço concluído",
        f"\"{servico}\" foi concluído porque o prazo para confirmar terminou. "
        f"Conte como foi: avalie {primeiro_nome(pedido.prestador)}.", pedido,
    )


def avisar_mensagem(db: Session, pedido: models.Pedido, autor: models.Usuario) -> None:
    """
    "Nova mensagem de Ana" (sem o texto: o chat é privado).
    Se já existe um aviso de mensagem NÃO LIDO deste pedido, não manda outro:
    10 mensagens seguidas não viram 10 notificações no celular.
    """
    destinatario = pedido.prestador if autor.id == pedido.cliente_id else pedido.cliente
    ja_avisado = db.scalar(
        select(models.Notificacao.id).where(
            models.Notificacao.usuario_id == destinatario.id,
            models.Notificacao.pedido_id == pedido.id,
            models.Notificacao.tipo == "mensagem",
            models.Notificacao.lida_em.is_(None),
        ).limit(1)
    )
    if not ja_avisado:
        avisar(
            db, destinatario, "mensagem", f"Nova mensagem de {primeiro_nome(autor)}",
            f"Sobre \"{pedido.servico.titulo}\". Toque para responder.", pedido,
        )
