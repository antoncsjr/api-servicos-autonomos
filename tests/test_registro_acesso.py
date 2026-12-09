"""Testes do registro de acessos (Marco Civil da Internet, art. 15)."""
from datetime import timedelta

from sqlalchemy import select

from app import config
from app.models import RegistroAcesso
from app.registro_acesso import apagar_registros_antigos
from app.security import agora_utc


def registros(db):
    db.expire_all()  # garante que vamos ler o que está no banco agora
    return db.scalars(select(RegistroAcesso).order_by(RegistroAcesso.id)).all()


def test_toda_requisicao_gera_registro_com_ip_porta_e_horario(client, db):
    client.get("/")

    [registro] = registros(db)
    assert registro.ip == "testclient"  # o "IP" que o TestClient usa
    assert registro.porta is not None
    assert abs(registro.data_hora - agora_utc()) < timedelta(minutes=1)
    assert registro.usuario_id is None  # ninguém logado


def test_requisicao_logada_registra_o_usuario(client, db, prestador_logado):
    usuario, headers = prestador_logado

    client.get("/auth/me", headers=headers)

    assert registros(db)[-1].usuario_id == usuario["id"]


def test_login_com_sucesso_registra_o_usuario(client, db, criar_usuario):
    usuario = criar_usuario(email="joao@teste.com")

    client.post("/auth/login", data={"username": "joao@teste.com", "password": "Chave-Teste-2026"})

    assert registros(db)[-1].usuario_id == usuario["id"]


def test_tentativa_de_login_errada_tambem_e_registrada(client, db, criar_usuario):
    """Útil para investigar ataques: quem tentou, de onde e quando."""
    criar_usuario(email="joao@teste.com")

    client.post("/auth/login", data={"username": "joao@teste.com", "password": "errada123"})

    ultimo = registros(db)[-1]
    assert ultimo.usuario_id is None
    assert ultimo.ip == "testclient"


def test_requisicao_com_erro_tambem_e_registrada(client, db):
    client.get("/servicos/999")  # 404

    assert len(registros(db)) == 1


def test_registro_nao_guarda_mais_do_que_a_lei_pede(db, client):
    """LGPD (minimização): só data/hora, IP, porta e usuário. Nada de rota ou conteúdo."""
    colunas = set(RegistroAcesso.__table__.columns.keys())

    assert colunas == {"id", "data_hora", "ip", "porta", "usuario_id"}


def test_registros_nao_aparecem_em_nenhuma_rota(client):
    """Sigilo (art. 10): os registros só saem por ordem judicial, nunca pela API."""
    rotas = client.get("/openapi.json").json()["paths"]

    assert not [rota for rota in rotas if "acesso" in rota or "registro" in rota]


# ---------- Limpeza ----------
def test_limpeza_apaga_so_o_que_passou_do_prazo(db):
    prazo = timedelta(days=config.DIAS_GUARDA_REGISTROS_ACESSO)
    db.add_all([
        RegistroAcesso(data_hora=agora_utc() - prazo - timedelta(days=1), ip="1.1.1.1"),  # velho
        RegistroAcesso(data_hora=agora_utc() - prazo + timedelta(days=1), ip="2.2.2.2"),  # quase no prazo
        RegistroAcesso(data_hora=agora_utc(), ip="3.3.3.3"),                             # de hoje
    ])
    db.commit()

    apagados = apagar_registros_antigos(db)

    assert apagados == 1
    assert [r.ip for r in registros(db)] == ["2.2.2.2", "3.3.3.3"]


def test_prazo_de_guarda_cobre_no_minimo_6_meses():
    # O maior intervalo de 6 meses no calendário tem 184 dias
    assert config.DIAS_GUARDA_REGISTROS_ACESSO >= 184


def test_relogio_da_api_faz_a_limpeza_sozinho(db):
    """No servidor não há agendador: a limpeza roda no relógio de minuto em minuto."""
    from app.lembretes import rodar_uma_vez

    prazo = timedelta(days=config.DIAS_GUARDA_REGISTROS_ACESSO)
    db.add_all([
        RegistroAcesso(data_hora=agora_utc() - prazo - timedelta(days=1), ip="1.1.1.1"),
        RegistroAcesso(data_hora=agora_utc(), ip="3.3.3.3"),
    ])
    db.commit()
    rodar_uma_vez(db)
    assert [r.ip for r in registros(db)] == ["3.3.3.3"]
