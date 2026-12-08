"""
Testes de cadastro de usuários e do perfil público.

Todo teste segue o padrão AAA:
  Arrange (preparar) -> Act (agir) -> Assert (conferir o resultado)
O nome do teste deve dizer o que ele garante, como uma frase.
"""
from tests.conftest import ACEITES_LGPD, LOCAL_E_CONTATO


def cadastro(**campos):
    return {"nome": "Ana", "email": "ana@teste.com", "senha": "Chave-Teste-2026", **LOCAL_E_CONTATO,
            **ACEITES_LGPD, **campos}


def test_cadastrar_usuario_retorna_201_e_os_dados(client):
    resposta = client.post("/usuarios", json=cadastro(nome="Maria", email="maria@teste.com"))

    assert resposta.status_code == 201
    corpo = resposta.json()
    assert corpo["id"] == 1
    assert corpo["email"] == "maria@teste.com"
    assert "tipo" not in corpo  # conta única: não existe mais cliente x prestador
    assert corpo["oferece_servicos"] is False


def test_senha_nunca_aparece_na_resposta(criar_usuario):
    usuario = criar_usuario()

    assert "senha" not in usuario
    assert "senha_hash" not in usuario


def test_nao_permite_email_repetido(client, criar_usuario):
    criar_usuario(email="repetido@teste.com")

    resposta = client.post("/usuarios", json=cadastro(email="repetido@teste.com"))

    assert resposta.status_code == 409


def test_senha_curta_e_recusada(client):
    assert client.post("/usuarios", json=cadastro(senha="123")).status_code == 422


def test_email_invalido_e_recusado(client):
    assert client.post("/usuarios", json=cadastro(email="isso-nao-e-email")).status_code == 422


# ---------- Perfil público ----------
def test_perfil_publico_do_prestador_nao_mostra_contato(client, criar_usuario, login, categoria):
    """LGPD: e-mail e telefone NÃO podem ser públicos."""
    prestador = criar_usuario("prestador", email="joao@teste.com", telefone="81999999999", cidade="Recife")
    client.post("/servicos", headers=login("joao@teste.com"), json={
        "titulo": "Instalação", "preco": "100.00", "unidade_preco": "por_servico", "categoria_id": categoria["id"],
    })

    resposta = client.get(f"/prestadores/{prestador['id']}")

    assert resposta.status_code == 200
    perfil = resposta.json()
    assert perfil["cidade"] == "Recife"
    assert "email" not in perfil
    assert "telefone" not in perfil


def test_cliente_nao_tem_perfil_publico(client, criar_usuario):
    cliente = criar_usuario("cliente", email="ana@teste.com")

    assert client.get(f"/prestadores/{cliente['id']}").status_code == 404


def test_prestador_inexistente_retorna_404(client):
    assert client.get("/prestadores/999").status_code == 404


def test_rota_antiga_que_expunha_contatos_nao_existe_mais(client, criar_usuario):
    usuario = criar_usuario()

    assert client.get(f"/usuarios/{usuario['id']}").status_code in (404, 405)

# ---------- E-mail sem diferença de maiúsculas ----------
def test_email_e_guardado_em_minusculas(client):
    resposta = client.post("/usuarios", json=cadastro(email="  Maria.Silva@Teste.COM "))
    assert resposta.status_code == 201
    assert resposta.json()["email"] == "maria.silva@teste.com"


def test_mesmo_email_com_maiusculas_nao_cria_conta_dupla(client):
    client.post("/usuarios", json=cadastro(email="ana@teste.com"))
    assert client.post("/usuarios", json=cadastro(email="ANA@teste.com")).status_code == 409


def test_login_aceita_email_com_maiusculas(client):
    client.post("/usuarios", json=cadastro(email="ana@teste.com"))
    resposta = client.post("/auth/login", data={"username": "Ana@Teste.com", "password": "Chave-Teste-2026"})
    assert resposta.status_code == 200


def test_nome_so_com_espacos_e_recusado(client):
    assert client.post("/usuarios", json=cadastro(nome="     ")).status_code == 422


def test_nome_e_arrumado(client):
    assert client.post("/usuarios", json=cadastro(nome="  Ana   Souza ")).json()["nome"] == "Ana Souza"
