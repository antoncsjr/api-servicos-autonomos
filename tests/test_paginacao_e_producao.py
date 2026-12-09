"""
Paginação da busca de serviços e a trava que impede a API de ir para
produção com as chaves de exemplo.
"""
from app import config, models


def criar_servicos(db, prestador_id, categoria_id, quantos):
    for i in range(quantos):
        db.add(models.Servico(
            titulo=f"Serviço {i:02d}", preco="50.00", unidade_preco="por_servico",
            categoria_id=categoria_id, prestador_id=prestador_id,
        ))
    db.commit()


def test_busca_vem_de_20_em_20(client, prestador_logado, categoria, db):
    usuario, _ = prestador_logado
    criar_servicos(db, usuario["id"], categoria["id"], 45)

    pagina1 = client.get("/servicos").json()
    pagina2 = client.get("/servicos?pagina=2").json()
    pagina3 = client.get("/servicos?pagina=3").json()
    assert (len(pagina1), len(pagina2), len(pagina3)) == (20, 20, 5)

    # Nenhum serviço repetido nem esquecido entre as páginas
    ids = [s["id"] for s in pagina1 + pagina2 + pagina3]
    assert len(set(ids)) == 45


def test_ordem_estavel_nos_melhor_avaliados(client, prestador_logado, categoria, db):
    # Todos sem avaliação (empate total): o id desempata e nada se repete
    usuario, _ = prestador_logado
    criar_servicos(db, usuario["id"], categoria["id"], 25)
    ids = []
    for pagina in (1, 2):
        ids += [s["id"] for s in client.get(f"/servicos?ordenar=melhor_avaliados&limite=10&pagina={pagina}").json()]
    assert len(ids) == len(set(ids)) == 20


def test_limite_maximo(client):
    assert client.get("/servicos?limite=51").status_code == 422
    assert client.get("/servicos?pagina=0").status_code == 422


def test_em_desenvolvimento_nada_trava(monkeypatch):
    monkeypatch.setattr(config, "AMBIENTE", "desenvolvimento")
    assert config.problemas_de_producao() == []


def test_producao_com_chaves_de_exemplo_trava(monkeypatch):
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    problemas = " ".join(config.problemas_de_producao())
    for nome in ("SECRET_KEY", "PAGAMENTO_WEBHOOK_SEGREDO", "PROVEDOR_PAGAMENTO", "EMAIL_MODO", "PROXIES_CONFIAVEIS"):
        assert nome in problemas


def test_producao_configurada_liga(monkeypatch):
    monkeypatch.setattr(config, "AMBIENTE", "producao")
    monkeypatch.setattr(config, "SECRET_KEY", "x" * 40)
    monkeypatch.setattr(config, "PAGAMENTO_WEBHOOK_SEGREDO", "segredo-real-do-provedor")
    monkeypatch.setattr(config, "PROVEDOR_PAGAMENTO", "mercadopago")
    monkeypatch.setattr(config, "EMAIL_MODO", "resend")
    monkeypatch.setattr(config, "_PROXIES", "127.0.0.1")
    monkeypatch.setattr(config, "LIMITE_ARMAZEM", "banco")  # os testes usam "memoria"
    assert config.problemas_de_producao() == []
