"""Contas de teste para a revisão das lojas (python -m app.contas_revisao)."""
from sqlalchemy import select

from app import contas_revisao, models
from app.contas_revisao import EMAIL_CLIENTE, EMAIL_PROFISSIONAL, TITULO_DEMONSTRACAO


def test_cria_as_duas_contas_prontas_para_entrar(client, db):
    senhas = contas_revisao.criar_contas(db, "Recife", "PE")
    assert set(senhas) == {EMAIL_CLIENTE, EMAIL_PROFISSIONAL}
    assert all(len(senha) >= 16 for senha in senhas.values())  # senhas fortes, geradas na hora

    for email, senha in senhas.items():
        resposta = client.post("/auth/login", data={"username": email, "password": senha})
        assert resposta.status_code == 200, resposta.text

    # O serviço de demonstração aparece na busca, com agenda aberta
    titulos = [s["titulo"] for s in client.get("/servicos").json()]
    assert TITULO_DEMONSTRACAO in titulos
    profissional = db.scalar(select(models.Usuario).where(models.Usuario.email == EMAIL_PROFISSIONAL))
    assert db.query(models.DiaAtendimento).filter_by(usuario_id=profissional.id).count() == 30


def test_rodar_de_novo_nao_duplica_nem_troca_a_senha(db):
    primeira = contas_revisao.criar_contas(db, "Recife", "PE")
    segunda = contas_revisao.criar_contas(db, "Recife", "PE")
    assert segunda == {EMAIL_CLIENTE: None, EMAIL_PROFISSIONAL: None}
    assert db.query(models.Usuario).filter(models.Usuario.email.in_(primeira)).count() == 2
    assert db.query(models.Servico).filter_by(titulo=TITULO_DEMONSTRACAO).count() == 1

    terceira = contas_revisao.criar_contas(db, "Recife", "PE", trocar_senhas=True)
    assert all(terceira.values()) and terceira[EMAIL_CLIENTE] != primeira[EMAIL_CLIENTE]


def test_desligar_tira_o_servico_da_busca(client, db):
    contas_revisao.criar_contas(db, "Recife", "PE")
    assert contas_revisao.desligar(db) == 1
    assert TITULO_DEMONSTRACAO not in [s["titulo"] for s in client.get("/servicos").json()]
