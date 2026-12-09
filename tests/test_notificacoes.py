"""
Avisos (sininho) e push:
- cada acontecimento do pedido avisa a OUTRA pessoa (nunca quem fez);
- o push só vai para os celulares registrados de quem recebe;
- mensagens seguidas não viram vários avisos;
- ninguém vê ou mexe nos avisos de outra pessoa;
- o texto do aviso nunca leva o conteúdo do chat nem o endereço (privacidade).
"""
from app import notificacoes
from tests.conftest import AMANHA, contestar, levar_ate_em_andamento, mudar_status, pagar

# Outro horário da agenda aberta (o pedido do fixture já ocupa amanhã às 10h)
AMANHA_14H = AMANHA.replace("T10:00:00", "T14:00:00")

TOKEN_ANA = "ExponentPushToken[celular-da-ana]"
TOKEN_JOAO = "ExponentPushToken[celular-do-joao]"


def avisos(client, headers):
    return client.get("/me/notificacoes", headers=headers).json()


def tipos(client, headers):
    return [a["tipo"] for a in avisos(client, headers)]


def nao_lidos(client, headers):
    return client.get("/me/notificacoes/nao-lidas", headers=headers).json()["total"]


# ---------- Cada passo do pedido avisa a outra pessoa ----------
def test_novo_pedido_avisa_o_prestador(client, pedido, prestador_logado, cliente_logado):
    aviso = avisos(client, prestador_logado[1])[0]
    assert aviso["tipo"] == "novo_pedido"
    assert aviso["pedido_id"] == pedido["id"]
    assert "Instalação de chuveiro" in aviso["texto"]
    assert avisos(client, cliente_logado[1]) == []  # quem pediu não é avisado do próprio pedido


def test_aceitar_avisa_o_cliente(client, pedido, prestador_logado, cliente_logado):
    mudar_status(client, pedido["id"], "aceito", prestador_logado[1])
    assert tipos(client, cliente_logado[1]) == ["pedido_aceito"]


def test_recusar_avisa_o_cliente(client, pedido, prestador_logado, cliente_logado):
    mudar_status(client, pedido["id"], "recusado", prestador_logado[1])
    assert tipos(client, cliente_logado[1]) == ["pedido_recusado"]


def test_cliente_cancelar_avisa_o_prestador(client, pedido, prestador_logado, cliente_logado):
    mudar_status(client, pedido["id"], "cancelado", cliente_logado[1])
    assert tipos(client, prestador_logado[1])[0] == "pedido_cancelado"


def test_pagamento_avisa_o_prestador(client, pedido, prestador_logado, cliente_logado):
    mudar_status(client, pedido["id"], "aceito", prestador_logado[1])
    pagar(client, pedido["id"], cliente_logado[1])
    assert tipos(client, prestador_logado[1])[0] == "pagamento_confirmado"


def test_fluxo_completo(client, pedido, prestador_logado, cliente_logado):
    _, h_prestador = prestador_logado
    _, h_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], h_prestador, h_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", h_prestador)
    mudar_status(client, pedido["id"], "concluido", h_cliente)
    # Mais novos primeiro
    assert tipos(client, h_cliente) == ["aguardando_confirmacao", "servico_iniciado", "pedido_aceito"]
    assert tipos(client, h_prestador) == ["pedido_concluido", "pagamento_confirmado", "novo_pedido"]


def test_contestar_avisa_o_prestador(client, pedido, prestador_logado, cliente_logado):
    _, h_prestador = prestador_logado
    _, h_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], h_prestador, h_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", h_prestador)
    contestar(client, pedido["id"], h_cliente)
    assert tipos(client, h_prestador)[0] == "servico_contestado"


# ---------- Mensagens ----------
def test_mensagens_seguidas_viram_um_aviso_so(client, pedido, prestador_logado, cliente_logado):
    for texto in ["Oi!", "Tudo bem?", "Meu endereço é Rua X, 10"]:
        client.post(f"/pedidos/{pedido['id']}/mensagens", json={"texto": texto}, headers=cliente_logado[1])
    mensagens = [a for a in avisos(client, prestador_logado[1]) if a["tipo"] == "mensagem"]
    assert len(mensagens) == 1
    # O texto do chat NUNCA vai no aviso (passa pelos servidores da Expo/Apple)
    assert "Rua X" not in mensagens[0]["texto"] and "Oi" not in mensagens[0]["texto"]


def test_ler_a_conversa_libera_o_proximo_aviso(client, pedido, prestador_logado, cliente_logado):
    _, h_prestador = prestador_logado
    url = f"/pedidos/{pedido['id']}/mensagens"
    client.post(url, json={"texto": "Oi!"}, headers=cliente_logado[1])
    client.post(f"{url}/lidas", headers=h_prestador)  # o João abriu a conversa
    client.post(url, json={"texto": "E aí?"}, headers=cliente_logado[1])
    mensagens = [a for a in avisos(client, h_prestador) if a["tipo"] == "mensagem"]
    assert len(mensagens) == 2
    assert mensagens[1]["lida_em"] is not None and mensagens[0]["lida_em"] is None


# ---------- Sininho: contar e marcar como lido ----------
def test_contar_e_marcar_todos_como_lidos(client, pedido, prestador_logado):
    _, headers = prestador_logado
    assert nao_lidos(client, headers) == 1
    assert client.post("/me/notificacoes/lidas", json={}, headers=headers).status_code == 204
    assert nao_lidos(client, headers) == 0


def test_marcar_lidos_so_de_um_pedido(client, servico, pedido, prestador_logado, cliente_logado):
    _, headers = prestador_logado
    client.post("/pedidos", headers=cliente_logado[1], json={
        "servico_id": servico["id"], "data_desejada": AMANHA_14H, "endereco": "Rua B, 2",
    })
    assert nao_lidos(client, headers) == 2
    client.post("/me/notificacoes/lidas", json={"pedido_id": pedido["id"]}, headers=headers)
    assert nao_lidos(client, headers) == 1


def test_so_os_novos_com_depois_de(client, servico, pedido, prestador_logado, cliente_logado):
    _, headers = prestador_logado
    ultimo = avisos(client, headers)[0]["id"]
    assert client.get("/me/notificacoes", params={"depois_de": ultimo}, headers=headers).json() == []
    mudar_status(client, pedido["id"], "cancelado", cliente_logado[1])
    novos = client.get("/me/notificacoes", params={"depois_de": ultimo}, headers=headers).json()
    assert [a["tipo"] for a in novos] == ["pedido_cancelado"]


def test_ninguem_mexe_nos_avisos_dos_outros(client, pedido, prestador_logado, cliente_logado):
    # A Ana marca "todos como lidos": os do João continuam não lidos
    client.post("/me/notificacoes/lidas", json={}, headers=cliente_logado[1])
    assert nao_lidos(client, prestador_logado[1]) == 1


def test_avisos_exigem_login(client):
    assert client.get("/me/notificacoes").status_code == 401
    assert client.put("/me/aparelhos", json={"token": TOKEN_ANA}).status_code == 401


# ---------- Push para o celular ----------
def test_push_vai_so_para_o_celular_de_quem_recebe(client, servico, prestador_logado, cliente_logado,
                                                    pushes_enviados):
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=prestador_logado[1])
    client.put("/me/aparelhos", json={"token": TOKEN_ANA}, headers=cliente_logado[1])
    resposta = client.post("/pedidos", headers=cliente_logado[1], json={
        "servico_id": servico["id"], "data_desejada": AMANHA_14H, "endereco": "Rua das Flores, 123",
    }).json()
    assert len(pushes_enviados) == 1
    push = pushes_enviados[0]
    assert push["to"] == TOKEN_JOAO
    assert push["title"] == "Novo pedido!"
    assert push["data"]["pedido_id"] == resposta["id"]
    assert "Rua das Flores" not in push["body"]  # endereço nunca vai no push


def test_sem_celular_registrado_nao_manda_push_mas_guarda_o_aviso(client, pedido, prestador_logado,
                                                                  pushes_enviados):
    assert pushes_enviados == []
    assert nao_lidos(client, prestador_logado[1]) == 1


def test_registrar_o_mesmo_celular_duas_vezes_nao_duplica(client, prestador_logado, db):
    for _ in range(2):
        assert client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=prestador_logado[1]).status_code == 204
    assert db.query(notificacoes.models.AparelhoPush).count() == 1


def test_celular_passa_para_a_conta_que_entrou(client, prestador_logado, cliente_logado, db):
    # O mesmo celular: primeiro o João, depois a Ana entrou nele
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=prestador_logado[1])
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=cliente_logado[1])
    aparelho = db.query(notificacoes.models.AparelhoPush).one()
    assert aparelho.usuario_id == cliente_logado[0]["id"]


def test_sair_remove_o_celular(client, prestador_logado, cliente_logado, db):
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=prestador_logado[1])
    # A Ana não consegue remover o celular do João
    client.post("/me/aparelhos/remover", json={"token": TOKEN_JOAO}, headers=cliente_logado[1])
    assert db.query(notificacoes.models.AparelhoPush).count() == 1
    client.post("/me/aparelhos/remover", json={"token": TOKEN_JOAO}, headers=prestador_logado[1])
    assert db.query(notificacoes.models.AparelhoPush).count() == 0


def test_token_invalido_e_recusado(client, prestador_logado):
    resposta = client.put("/me/aparelhos", json={"token": "qualquer-coisa"}, headers=prestador_logado[1])
    assert resposta.status_code == 422


def test_trocar_senha_desliga_os_celulares(client, prestador_logado, db):
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=prestador_logado[1])
    resposta = client.post("/auth/trocar-senha", headers=prestador_logado[1],
                           json={"senha_atual": "Chave-Teste-2026", "nova_senha": "outrasenha123"})
    assert resposta.status_code == 200
    assert db.query(notificacoes.models.AparelhoPush).count() == 0


def test_celular_desinstalado_e_esquecido(client, prestador_logado, db, monkeypatch, SessionTeste):
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=prestador_logado[1])
    # A Expo responde "DeviceNotRegistered": o app foi apagado daquele celular
    monkeypatch.setattr("app.database.SessionLocal", SessionTeste)
    notificacoes.esquecer_aparelhos_desativados(
        [{"to": TOKEN_JOAO}], [{"status": "error", "details": {"error": "DeviceNotRegistered"}}],
    )
    assert db.query(notificacoes.models.AparelhoPush).count() == 0


# ---------- LGPD ----------
def test_excluir_conta_apaga_avisos_e_celulares(client, prestador_logado, db):
    _, headers = prestador_logado
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=headers)
    assert client.post("/me/excluir-conta", json={"senha": "Chave-Teste-2026"}, headers=headers).status_code == 204
    assert db.query(notificacoes.models.AparelhoPush).count() == 0
    assert db.query(notificacoes.models.Notificacao).count() == 0


def test_exportar_inclui_os_avisos(client, pedido, prestador_logado):
    _, headers = prestador_logado
    client.put("/me/aparelhos", json={"token": TOKEN_JOAO}, headers=headers)
    exportado = client.get("/me/exportar", headers=headers).json()
    assert [a["tipo"] for a in exportado["avisos_recebidos"]] == ["novo_pedido"]
    assert exportado["celulares_com_notificacao"] == 1


def test_avisos_nao_lidos_por_pedido(client, pedido, prestador_logado, cliente_logado):
    """Para a bolinha da aba Serviços: quantos avisos de cada pedido, sem os de mensagem."""
    _, h_prestador = prestador_logado
    _, h_cliente = cliente_logado
    assert mudar_status(client, pedido["id"], "aceito", h_prestador).status_code == 200
    client.post(f"/pedidos/{pedido['id']}/mensagens", json={"texto": "Oi, tudo certo?"}, headers=h_prestador)

    dados = client.get("/me/notificacoes/nao-lidas", headers=h_cliente).json()
    assert dados["total"] == 2  # o sininho conta tudo: "aceito" e "mensagem nova"
    assert dados["por_pedido"] == [{"pedido_id": pedido["id"], "quantidade": 1}]  # só o "aceito"

    # Abrir o pedido marca os avisos dele como lidos: a bolinha some
    client.post("/me/notificacoes/lidas", json={"pedido_id": pedido["id"]}, headers=h_cliente)
    assert client.get("/me/notificacoes/nao-lidas", headers=h_cliente).json()["por_pedido"] == []
