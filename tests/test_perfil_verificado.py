"""
Selo de perfil verificado:
- só a equipe dá ou tira o selo (403 para os outros, ninguém se verifica);
- aparece no perfil, na busca, nos favoritos e no /auth/me;
- a busca filtra "só verificados";
- o profissional é avisado (sem dados pessoais no texto);
- excluir a conta tira o selo.
"""
import pytest

from app import equipe, models
from tests.conftest import SENHA_PADRAO


@pytest.fixture
def admin(client, db, criar_usuario, login):
    criar_usuario("equipe", email="equipe@teste.com")
    equipe.definir_admin(db, "equipe@teste.com", True)
    return login("equipe@teste.com")


def verificar(client, usuario_id, headers, verificado=True):
    return client.put(f"/admin/usuarios/{usuario_id}/verificacao", json={"verificado": verificado}, headers=headers)


def test_equipe_da_o_selo(client, db, servico, prestador_logado, admin):
    joao, headers = prestador_logado
    resposta = verificar(client, joao["id"], admin)
    assert resposta.status_code == 200
    assert resposta.json()["verificado"] is True and resposta.json()["verificado_em"]

    assert client.get(f"/prestadores/{joao['id']}").json()["verificado"] is True
    assert client.get("/servicos").json()[0]["prestador"]["verificado"] is True
    assert client.get("/auth/me", headers=headers).json()["verificado"] is True

    aviso = db.query(models.Notificacao).filter_by(usuario_id=joao["id"], tipo="perfil_verificado").one()
    assert "selo" in aviso.texto


def test_verificar_de_novo_nao_muda_a_data_nem_avisa_de_novo(client, db, prestador_logado, admin):
    joao, _ = prestador_logado
    primeira = verificar(client, joao["id"], admin).json()["verificado_em"]
    assert verificar(client, joao["id"], admin).json()["verificado_em"] == primeira
    assert db.query(models.Notificacao).filter_by(usuario_id=joao["id"], tipo="perfil_verificado").count() == 1


def test_equipe_tira_o_selo(client, servico, prestador_logado, admin):
    joao, _ = prestador_logado
    verificar(client, joao["id"], admin)
    resposta = verificar(client, joao["id"], admin, verificado=False)
    assert resposta.json()["verificado"] is False and resposta.json()["verificado_em"] is None
    assert client.get(f"/prestadores/{joao['id']}").json()["verificado"] is False


def test_so_a_equipe_verifica(client, prestador_logado, cliente_logado):
    joao, headers = prestador_logado
    assert verificar(client, joao["id"], headers).status_code == 403  # nem a si mesmo
    assert verificar(client, joao["id"], cliente_logado[1]).status_code == 403
    assert client.put(f"/admin/usuarios/{joao['id']}/verificacao", json={"verificado": True}).status_code == 401
    # E pelo PATCH /me não dá para se dar o selo
    client.patch("/me", json={"verificado": True}, headers=headers)
    assert client.get("/auth/me", headers=headers).json()["verificado"] is False


def test_admin_nao_verifica_a_si_mesmo(client, admin):
    eu = client.get("/auth/me", headers=admin).json()
    assert verificar(client, eu["id"], admin).status_code == 403


def test_pessoa_que_nao_existe(client, admin):
    assert verificar(client, 99999, admin).status_code == 404


def test_busca_so_verificados(client, servico, prestador_logado, admin, criar_usuario, login, categoria):
    joao, _ = prestador_logado
    criar_usuario("Maria", email="maria@teste.com")
    h_maria = login("maria@teste.com")
    client.post("/servicos", json={
        "titulo": "Pintura de parede", "preco": "80.00", "unidade_preco": "por_m2", "categoria_id": categoria["id"],
    }, headers=h_maria)
    assert len(client.get("/servicos").json()) == 2

    verificar(client, joao["id"], admin)
    so_verificados = client.get("/servicos?verificados=true").json()
    assert [s["prestador"]["id"] for s in so_verificados] == [joao["id"]]


def test_excluir_conta_tira_o_selo(client, db, prestador_logado, admin):
    joao, headers = prestador_logado
    verificar(client, joao["id"], admin)
    assert client.post("/me/excluir-conta", json={"senha": SENHA_PADRAO}, headers=headers).status_code == 204
    pessoa = db.get(models.Usuario, joao["id"])
    db.refresh(pessoa)
    assert pessoa.anonimizado_em is not None
    assert pessoa.verificado_em is None and pessoa.verificado_por_id is None
