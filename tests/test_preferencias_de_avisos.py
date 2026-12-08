"""
Preferências de avisos: a pessoa escolhe quais avisos OPCIONAIS fazem o
celular tocar (chat, lembretes, respostas às avaliações).
- desligar só tira o push: o aviso continua no sininho do app;
- avisos de pedido (e pagamento, conta) chegam sempre: não dá para desligar;
- cada pessoa só mexe nas próprias preferências.
"""
from tests.conftest import mudar_status

TOKEN_JOAO = "ExponentPushToken[celular-do-joao]"
TUDO_LIGADO = {"push_mensagens": True, "push_lembretes": True, "push_avaliacoes": True}


def test_comeca_tudo_ligado(client, prestador_logado):
    resposta = client.get("/me/preferencias-de-avisos", headers=prestador_logado[1])
    assert resposta.status_code == 200
    assert resposta.json() == TUDO_LIGADO


def test_mudar_e_ler_de_novo(client, prestador_logado):
    novas = {"push_mensagens": False, "push_lembretes": True, "push_avaliacoes": False}
    resposta = client.put("/me/preferencias-de-avisos", json=novas, headers=prestador_logado[1])
    assert resposta.status_code == 200 and resposta.json() == novas
    assert client.get("/me/preferencias-de-avisos", headers=prestador_logado[1]).json() == novas


def test_cada_um_tem_as_suas(client, prestador_logado, cliente_logado):
    client.put("/me/preferencias-de-avisos", json={**TUDO_LIGADO, "push_mensagens": False},
               headers=prestador_logado[1])
    assert client.get("/me/preferencias-de-avisos", headers=cliente_logado[1]).json() == TUDO_LIGADO


def test_exige_login(client):
    assert client.get("/me/preferencias-de-avisos").status_code == 401
    assert client.put("/me/preferencias-de-avisos", json=TUDO_LIGADO).status_code == 401


def test_chat_desligado_nao_toca_mas_fica_no_sininho(client, pedido, prestador_logado, cliente_logado,
                                                      pushes_enviados):
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=prestador_logado[1])
    client.put("/me/preferencias-de-avisos", json={**TUDO_LIGADO, "push_mensagens": False},
               headers=prestador_logado[1])
    client.post(f"/pedidos/{pedido['id']}/mensagens", json={"texto": "Oi!"}, headers=cliente_logado[1])
    assert pushes_enviados == []
    avisos = client.get("/me/notificacoes", headers=prestador_logado[1]).json()
    assert "mensagem" in [a["tipo"] for a in avisos]


def test_chat_ligado_toca(client, pedido, prestador_logado, cliente_logado, pushes_enviados):
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=prestador_logado[1])
    client.post(f"/pedidos/{pedido['id']}/mensagens", json={"texto": "Oi!"}, headers=cliente_logado[1])
    assert [p["data"]["tipo"] for p in pushes_enviados] == ["mensagem"]


def test_aviso_de_pedido_chega_mesmo_com_tudo_desligado(client, pedido, prestador_logado, cliente_logado,
                                                          pushes_enviados):
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=prestador_logado[1])
    tudo_desligado = {chave: False for chave in TUDO_LIGADO}
    client.put("/me/preferencias-de-avisos", json=tudo_desligado, headers=prestador_logado[1])
    mudar_status(client, pedido["id"], "cancelado", cliente_logado[1])
    assert [p["data"]["tipo"] for p in pushes_enviados] == ["pedido_cancelado"]


def test_cada_preferencia_cobre_os_tipos_certos():
    from types import SimpleNamespace
    from app.notificacoes import quer_push
    pessoa = SimpleNamespace(push_mensagens=True, push_lembretes=False, push_avaliacoes=True)
    assert not quer_push(pessoa, "lembrete_horario")
    assert not quer_push(pessoa, "lembrete_avaliar")
    assert quer_push(pessoa, "mensagem")
    assert quer_push(pessoa, "avaliacao_respondida")
    # Essenciais: tocam sempre, seja qual for a escolha
    for tipo in ("novo_pedido", "pagamento_confirmado", "senha_redefinida", "disputa_decidida"):
        assert quer_push(SimpleNamespace(push_mensagens=False, push_lembretes=False, push_avaliacoes=False), tipo)
