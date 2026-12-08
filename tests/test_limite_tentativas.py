"""
Limite de tentativas (app/limite.py): login, cadastro e denúncias.
"""
from app import limite
from tests.conftest import ACEITES_LGPD, LOCAL_E_CONTATO, SENHA_PADRAO


def tentar_login(client, email, senha):
    return client.post("/auth/login", data={"username": email, "password": senha})


def test_cinco_senhas_erradas_bloqueiam_a_conta(client, criar_usuario):
    criar_usuario("cliente", email="ana@teste.com")
    for _ in range(5):
        assert tentar_login(client, "ana@teste.com", "errada123").status_code == 401

    # A sexta tentativa nem confere a senha, mesmo se for a CERTA
    resposta = tentar_login(client, "ana@teste.com", SENHA_PADRAO)
    assert resposta.status_code == 429
    assert "Muitas tentativas" in resposta.json()["detail"]
    assert int(resposta.headers["Retry-After"]) > 0


def test_bloqueio_vale_mesmo_para_email_que_nao_existe(client):
    # Senão, o invasor descobriria quais e-mails existem vendo quem é bloqueado
    for _ in range(5):
        tentar_login(client, "fantasma@teste.com", "qualquer1")
    assert tentar_login(client, "fantasma@teste.com", "qualquer1").status_code == 429


def test_acertar_a_senha_zera_os_erros(client, criar_usuario):
    criar_usuario("cliente", email="ana@teste.com")
    for _ in range(4):
        tentar_login(client, "ana@teste.com", "errada123")
    assert tentar_login(client, "ana@teste.com", SENHA_PADRAO).status_code == 200

    # Depois de acertar, tem 5 chances de novo (não só 1)
    for _ in range(4):
        assert tentar_login(client, "ana@teste.com", "errada123").status_code == 401
    assert tentar_login(client, "ana@teste.com", SENHA_PADRAO).status_code == 200


def test_bloqueio_de_uma_conta_nao_afeta_outra(client, criar_usuario):
    criar_usuario("cliente", email="ana@teste.com")
    criar_usuario("prestador", email="joao@teste.com")
    for _ in range(5):
        tentar_login(client, "ana@teste.com", "errada123")
    assert tentar_login(client, "joao@teste.com", SENHA_PADRAO).status_code == 200


def test_email_com_maiusculas_conta_no_mesmo_balde(client, criar_usuario):
    criar_usuario("cliente", email="ana@teste.com")
    for email in ["Ana@teste.com", "ANA@TESTE.COM", "ana@teste.com", "aNa@teste.com", "ana@Teste.com"]:
        tentar_login(client, email, "errada123")
    assert tentar_login(client, "ana@teste.com", SENHA_PADRAO).status_code == 429


def test_mesmo_aparelho_testando_muitas_contas_e_barrado(client):
    maximo, _ = limite.LOGIN_POR_IP
    for i in range(maximo):
        tentar_login(client, f"pessoa{i}@teste.com", "chute1234")
    assert tentar_login(client, "outra@teste.com", "chute1234").status_code == 429


def test_cadastros_demais_do_mesmo_lugar(client):
    maximo, _ = limite.CADASTRO_POR_IP
    for i in range(maximo):
        resposta = client.post("/usuarios", json={
            "nome": "Pessoa", "email": f"p{i}@teste.com", "senha": SENHA_PADRAO, **LOCAL_E_CONTATO, **ACEITES_LGPD,
        })
        assert resposta.status_code == 201
    resposta = client.post("/usuarios", json={
        "nome": "Pessoa", "email": "mais@teste.com", "senha": SENHA_PADRAO, **LOCAL_E_CONTATO, **ACEITES_LGPD,
    })
    assert resposta.status_code == 429


def test_denuncias_demais_no_mesmo_dia(client, criar_usuario, login, db):
    from app import models

    criar_usuario("cliente", email="ana@teste.com")
    headers = login("ana@teste.com")
    # Pessoas criadas direto no banco, para não gastar o limite de cadastro
    alvos = []
    for i in range(limite.DENUNCIA_POR_USUARIO[0] + 1):
        pessoa = models.Usuario(nome=f"Alvo {i}", email=f"alvo{i}@teste.com", senha_hash="x")
        db.add(pessoa)
        db.commit()
        alvos.append(pessoa.id)

    dados = {"motivo": "perfil_falso", "descricao": "Usa fotos de outra pessoa no perfil, achei na internet"}
    for alvo in alvos[:-1]:
        assert client.post(f"/usuarios/{alvo}/denunciar", json=dados, headers=headers).status_code == 201
    assert client.post(f"/usuarios/{alvos[-1]}/denunciar", json=dados, headers=headers).status_code == 429
