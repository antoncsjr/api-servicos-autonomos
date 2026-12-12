"""
conftest.py: preparação compartilhada por TODOS os testes.

O pytest encontra este arquivo sozinho. Aqui ficam as "fixtures": funções que
preparam o terreno para um teste. Um teste pede uma fixture só colocando o nome
dela como parâmetro, ex.:  def test_algo(client): ...

REGRA DE OURO: cada teste começa do zero e não depende de outro.
Por isso cada teste ganha um banco NOVO, vazio, em memória, que some no final.
Seu banco de verdade (servicos.db) nunca é tocado pelos testes.
"""
import os
from datetime import datetime, timedelta
from decimal import Decimal

# Antes de importar a API: os testes NUNCA leem o seu .env (nem a chave do Asaas)
os.environ["HOMEINWORK_SEM_ENV"] = "1"

import pytest  # noqa: E402
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import arquivos, config, limite, models, notificacoes
from app.database import Base, _com_driver, get_db
from app.main import app

SENHA_PADRAO = "Chave-Teste-2026"
# Todo cadastro precisa dos dois aceites (LGPD)
ACEITES_LGPD = {"aceite_termos_e_privacidade": True, "declara_maior_de_18": True}
# E de cidade, estado e telefone (obrigatórios)
LOCAL_E_CONTATO = {"cidade": "Recife", "uf": "PE", "telefone": "81999990000"}


@pytest.fixture(autouse=True)
def pushes_enviados(monkeypatch):
    """
    autouse: vale para TODOS os testes, sem precisar pedir.
    Os testes nunca mandam push de verdade (nem acessam a internet): o envio é
    trocado por uma lista. Quem quiser conferir o que "seria enviado" pede
    esta fixture e olha a lista.
    """
    enviados = []
    monkeypatch.setattr(notificacoes, "despachar", enviados.extend)
    # O envio está trocado pela lista acima, então o push pode ficar "ligado" nos
    # testes mesmo quando a máquina tem PUSH_ATIVO=0 (como no GitHub Actions)
    monkeypatch.setattr(config, "PUSH_ATIVO", True)
    return enviados


@pytest.fixture(autouse=True)
def sem_taxa_de_lancamento(monkeypatch):
    """
    Os testes de dinheiro foram escritos com a conta de 5% (números redondos);
    a taxa de verdade (3,5%) tem os testes dela. A promoção de lançamento tem os
    testes dela, que ligam a data de propósito.
    """
    monkeypatch.setattr(config, "TAXA_LANCAMENTO_ATE", None)
    monkeypatch.setattr(config, "TAXA_PLATAFORMA_PERCENTUAL", Decimal("5"))


@pytest.fixture(autouse=True)
def sem_relogio_de_lembretes(monkeypatch):
    """
    O relógio dos lembretes (uma thread) NÃO liga nos testes: ele mandaria
    avisos no meio de outros testes. Os testes de lembrete chamam
    enviar_lembretes() direto, com um horário fixo.
    """
    monkeypatch.setattr(config, "LEMBRETES_ATIVOS", False)


@pytest.fixture(autouse=True)
def baldes_vazios(monkeypatch):
    """
    Os limites de tentativas (app/limite.py) ficam na MEMÓRIA nos testes e
    começam zerados em cada um. Importante: sem isto, ao ligar, a API passaria a
    contar no banco DE VERDADE (servicos.db), e não no banco de teste.
    (test_limite_no_banco.py testa o modo "banco" com o banco de teste.)
    """
    monkeypatch.setattr(config, "LIMITE_ARMAZEM", "memoria")
    limite.configurar("memoria")
    limite.zerar_tudo()
    yield
    limite.zerar_tudo()


def url_do_banco_de_teste() -> str | None:
    """
    Para rodar os testes num PostgreSQL (como o do servidor), defina antes:
        TESTE_DATABASE_URL=postgresql://usuario:senha@localhost:5432/homeinwork_teste
    Sem ela, os testes usam o SQLite em memória (o normal, e o mais rápido).

    TRAVA: cada teste APAGA todas as tabelas desse banco. Para ninguém apontar
    para o banco de verdade sem querer, o nome do banco precisa ter "teste".
    """
    url = os.getenv("TESTE_DATABASE_URL")
    if not url:
        return None
    nome_do_banco = url.rsplit("/", 1)[-1].split("?")[0]
    if "teste" not in nome_do_banco:
        raise RuntimeError(f'TESTE_DATABASE_URL: o nome do banco ("{nome_do_banco}") precisa ter "teste"')
    return _com_driver(url)


@pytest.fixture
def SessionTeste():
    """Fábrica de sessões para um banco NOVO e vazio (SQLite em memória, ou o PostgreSQL de teste)."""
    url = url_do_banco_de_teste()
    if url:
        engine = create_engine(url)
        Base.metadata.drop_all(bind=engine)  # sobra de um teste interrompido
    else:
        # StaticPool faz todas as conexões enxergarem o mesmo banco, senão cada
        # conexão teria um banco vazio diferente.
        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    Base.metadata.create_all(bind=engine)
    yield sessionmaker(bind=engine, autoflush=False)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def db(SessionTeste):
    """Acesso direto ao banco de teste, para conferir coisas que a API não mostra."""
    with SessionTeste() as sessao:
        yield sessao


@pytest.fixture
def client(SessionTeste, tmp_path, monkeypatch):
    def get_db_teste():
        db = SessionTeste()
        try:
            yield db
        finally:
            db.close()

    # "Override": a API passa a usar o banco de teste no lugar do verdadeiro
    app.dependency_overrides[get_db] = get_db_teste
    # Fotos enviadas nos testes vão para uma pasta temporária, não para uploads/
    monkeypatch.setattr(arquivos, "PASTA_UPLOADS", tmp_path)
    monkeypatch.setattr(arquivos, "PASTA_PRIVADA", tmp_path / "privado")

    # TestClient simula requisições HTTP sem precisar subir o servidor
    with TestClient(app) as c:
        yield c  # aqui o teste roda

    # Limpeza depois do teste
    app.dependency_overrides.clear()


@pytest.fixture
def criar_usuario(client):
    """
    Fábrica de usuários: criar_usuario("prestador", email="x@y.com")
    A conta é uma só para todos: o primeiro argumento é só um RÓTULO para quem
    lê o teste entender a intenção (não vai para a API). Vira "prestador" de
    verdade quem cadastra um serviço.
    """
    def _criar(_papel_no_teste="prestador", email="joao@teste.com", **extras):
        dados = {
            "nome": "Usuário Teste", "email": email, "senha": SENHA_PADRAO,
            **LOCAL_E_CONTATO, **ACEITES_LGPD, **extras,
        }
        resposta = client.post("/usuarios", json=dados)
        assert resposta.status_code == 201, resposta.text
        return resposta.json()
    return _criar


@pytest.fixture
def login(client):
    """Faz login e devolve o cabeçalho pronto: headers=login("joao@teste.com")"""
    def _login(email, senha=SENHA_PADRAO):
        resposta = client.post("/auth/login", data={"username": email, "password": senha})
        assert resposta.status_code == 200, resposta.text
        return {"Authorization": f"Bearer {resposta.json()['access_token']}"}
    return _login


@pytest.fixture
def categoria(client, db):
    # Criada direto no banco: a rota POST /categorias exige prestador logado,
    # e vários testes precisam de uma categoria sem ter prestador nenhum.
    nova = models.Categoria(nome="Elétrica")
    db.add(nova)
    db.commit()
    return {"id": nova.id, "nome": nova.nome}


@pytest.fixture
def prestador_logado(criar_usuario, login):
    """Atalho muito usado: um prestador já cadastrado e logado."""
    usuario = criar_usuario("prestador", email="joao@teste.com", cidade="Recife")
    return usuario, login("joao@teste.com")


@pytest.fixture
def cliente_logado(criar_usuario, login):
    usuario = criar_usuario("cliente", email="ana@teste.com")
    return usuario, login("ana@teste.com")


def abrir_agenda(client, headers, dias=14):
    """
    Marca os próximos dias no calendário do profissional, das 8h às 18h.
    Sem dias marcados ninguém consegue contratá-lo (como no app de verdade).
    """
    hoje = datetime.now().date()
    resposta = client.put("/me/agenda", headers=headers, json={
        "padrao": {"inicio": 8 * 60, "fim": 18 * 60},
        "dias": [
            {"data": str(hoje + timedelta(days=i)), "inicio": 8 * 60, "fim": 18 * 60}
            for i in range(1, dias + 1)
        ],
    })
    assert resposta.status_code == 200, resposta.text


@pytest.fixture
def servico(client, prestador_logado, categoria):
    """Um serviço do prestador_logado (João), com a agenda aberta."""
    _, headers = prestador_logado
    abrir_agenda(client, headers)
    resposta = client.post("/servicos", headers=headers, json={
        "titulo": "Instalação de chuveiro",
        "preco": "120.00",
        "unidade_preco": "por_servico",
        "categoria_id": categoria["id"],
    })
    return resposta.json()


# ---------- Pedidos ----------
# Amanhã às 10h: um horário que existe na agenda aberta por abrir_agenda()
AMANHA = (datetime.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0).isoformat()


def mudar_status(client, pedido_id, novo_status, headers):
    return client.patch(f"/pedidos/{pedido_id}/status", json={"status": novo_status}, headers=headers)


@pytest.fixture
def pedido(client, servico, cliente_logado):
    """Um pedido PENDENTE da Ana para o serviço do João."""
    _, headers = cliente_logado
    resposta = client.post("/pedidos", headers=headers, json={
        "servico_id": servico["id"],
        "data_desejada": AMANHA,
        "endereco": "Rua das Flores, 123",
    })
    return resposta.json()


def pagar(client, pedido_id, headers_cliente):
    """
    O cliente paga pelo intermediador SIMULADO, como no app: pede o link e
    "aperta pagar" na página do intermediador. Devolve o id da cobrança.
    """
    resposta = client.post(f"/pedidos/{pedido_id}/pagamento", headers=headers_cliente)
    assert resposta.status_code == 200, resposta.text
    id_externo = resposta.json()["link_pagamento"].rsplit("/", 1)[-1]
    assert client.post(f"/pagamentos/simulado/{id_externo}").status_code == 200
    return id_externo


def aceitar_e_pagar(client, pedido_id, headers_prestador, headers_cliente):
    mudar_status(client, pedido_id, "aceito", headers_prestador)
    return pagar(client, pedido_id, headers_cliente)


def levar_ate_em_andamento(client, pedido_id, headers_prestador, headers_cliente):
    """Aceita, o cliente paga e o prestador inicia com o código que o cliente "passa"."""
    aceitar_e_pagar(client, pedido_id, headers_prestador, headers_cliente)
    codigo = client.get(f"/pedidos/{pedido_id}", headers=headers_cliente).json()["codigo_inicio"]
    resposta = client.post(f"/pedidos/{pedido_id}/iniciar", json={"codigo": codigo}, headers=headers_prestador)
    assert resposta.status_code == 200, resposta.text


# Uma imagem PNG VÁLIDA de 1x1 pixel (a API abre cada foto com o Pillow e recusa
# o que não é imagem de verdade). Já está "limpa": a API a grava com os mesmos bytes
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d4944415478da63606060600000000500017aa857500000000049454e44ae426082"
)
MOTIVO_DETALHADO = "O chuveiro continua sem esquentar e a fiação ficou exposta na parede do banheiro"


def contestar(client, pedido_id, headers, motivo=MOTIVO_DETALHADO, fotos=1):
    """O cliente contesta como no app: motivo + fotos, num formulário (multipart)."""
    arquivos_enviados = [("fotos", (f"prova{i}.png", PNG_1PX, "image/png")) for i in range(fotos)]
    return client.post(
        f"/pedidos/{pedido_id}/contestar", data={"motivo": motivo}, files=arquivos_enviados or None,
        headers=headers,
    )


@pytest.fixture
def pedido_concluido(client, pedido, prestador_logado, cliente_logado):
    """
    O mesmo pedido levado até CONCLUIDO pelo caminho completo:
    aceito -> código -> em andamento -> "terminei" -> cliente confirma.
    """
    _, headers_prestador = prestador_logado
    _, headers_cliente = cliente_logado
    levar_ate_em_andamento(client, pedido["id"], headers_prestador, headers_cliente)
    mudar_status(client, pedido["id"], "aguardando_confirmacao", headers_prestador)
    mudar_status(client, pedido["id"], "concluido", headers_cliente)
    return pedido
