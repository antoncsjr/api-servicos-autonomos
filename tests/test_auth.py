"""Testes de login e de proteção por token."""


def test_login_com_dados_corretos_devolve_token(client, criar_usuario):
    criar_usuario(email="joao@teste.com")

    resposta = client.post("/auth/login", data={"username": "joao@teste.com", "password": "Chave-Teste-2026"})

    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["token_type"] == "bearer"
    assert corpo["access_token"]
    assert corpo["refresh_token"]
    assert corpo["expires_in"] == 30 * 60


def test_login_com_senha_errada_retorna_401(client, criar_usuario):
    criar_usuario(email="joao@teste.com")

    resposta = client.post("/auth/login", data={"username": "joao@teste.com", "password": "errada123"})

    assert resposta.status_code == 401


def test_email_inexistente_e_senha_errada_tem_a_mesma_mensagem(client, criar_usuario):
    """Segurança: a mensagem não pode revelar se o e-mail existe ou não."""
    criar_usuario(email="joao@teste.com")

    senha_errada = client.post("/auth/login", data={"username": "joao@teste.com", "password": "errada123"})
    email_inexistente = client.post("/auth/login", data={"username": "ninguem@teste.com", "password": "x"})

    assert senha_errada.json() == email_inexistente.json()


def test_auth_me_devolve_o_usuario_logado(client, prestador_logado):
    usuario, headers = prestador_logado

    resposta = client.get("/auth/me", headers=headers)

    assert resposta.status_code == 200
    assert resposta.json()["id"] == usuario["id"]


def test_auth_me_sem_token_retorna_401(client):
    resposta = client.get("/auth/me")

    assert resposta.status_code == 401


def test_token_falso_retorna_401(client):
    resposta = client.get("/auth/me", headers={"Authorization": "Bearer token.inventado.aqui"})

    assert resposta.status_code == 401
