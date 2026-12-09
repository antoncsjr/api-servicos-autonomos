"""Dados de demonstração (python -m app.demonstracao): fictícios, num banco separado."""
from app import demonstracao, models


def test_monta_a_demonstracao_uma_vez_so(client, db, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # fotos e arquivo de senha vão para uma pasta temporária
    senha = demonstracao.montar(db)
    assert senha and (tmp_path / "senhas-da-demonstracao.txt").exists()
    assert demonstracao.montar(db) is None  # rodar de novo não duplica

    # As contas de entrar funcionam
    for email in (demonstracao.EMAIL_CLIENTE, demonstracao.EMAIL_PROFISSIONAL):
        assert client.post("/auth/login", data={"username": email, "password": senha}).status_code == 200

    # A busca mostra os profissionais fictícios, com avaliações e foto
    servicos = client.get("/servicos").json()
    assert len(servicos) == len(demonstracao.PROFISSIONAIS) + 1
    carlos = next(s for s in servicos if s["prestador"]["nome"] == "Carlos Menezes")
    assert carlos["prestador"]["media_avaliacoes"] is not None
    assert client.get(carlos["prestador"]["foto_perfil"]).status_code == 200
    assert db.query(models.Categoria).count() >= len(demonstracao.CATEGORIAS)
