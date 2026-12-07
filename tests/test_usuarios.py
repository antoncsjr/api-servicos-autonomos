"""
Testes de cadastro de usuários.

Todo teste segue o padrão AAA:
  Arrange (preparar) -> Act (agir) -> Assert (conferir o resultado)
O nome do teste deve dizer o que ele garante, como uma frase.
"""


def test_cadastrar_usuario_retorna_201_e_os_dados(client):
    resposta = client.post("/usuarios", json={
        "nome": "Maria",
        "email": "maria@teste.com",
        "senha": "senha12345",
        "tipo": "cliente",
    })

    assert resposta.status_code == 201
    corpo = resposta.json()
    assert corpo["id"] == 1
    assert corpo["email"] == "maria@teste.com"
    assert corpo["tipo"] == "cliente"


def test_senha_nunca_aparece_na_resposta(criar_usuario):
    usuario = criar_usuario()

    assert "senha" not in usuario
    assert "senha_hash" not in usuario


def test_nao_permite_email_repetido(client, criar_usuario):
    criar_usuario(email="repetido@teste.com")

    resposta = client.post("/usuarios", json={
        "nome": "Outro", "email": "repetido@teste.com", "senha": "senha12345", "tipo": "cliente",
    })

    assert resposta.status_code == 409


def test_senha_curta_e_recusada(client):
    resposta = client.post("/usuarios", json={
        "nome": "Ana", "email": "ana@teste.com", "senha": "123", "tipo": "cliente",
    })

    assert resposta.status_code == 422


def test_email_invalido_e_recusado(client):
    resposta = client.post("/usuarios", json={
        "nome": "Ana", "email": "isso-nao-e-email", "senha": "senha12345", "tipo": "cliente",
    })

    assert resposta.status_code == 422


def test_buscar_usuario_inexistente_retorna_404(client):
    resposta = client.get("/usuarios/999")

    assert resposta.status_code == 404
