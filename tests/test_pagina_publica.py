"""
Página pública do perfil (GET /p/{id}): o que abre no link compartilhado.
- mostra nome, cidade, nota e serviços; nunca telefone, e-mail ou endereço;
- tudo o que a pessoa digitou é escapado (um "<script>" vira texto);
- a política de segurança proíbe qualquer script na página;
- quem só contrata, ou excluiu a conta, dá 404.
"""


def test_mostra_o_perfil_e_o_botao_do_app(client, servico, prestador_logado):
    joao, _ = prestador_logado
    resposta = client.get(f"/p/{joao['id']}")
    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/html")
    html = resposta.text
    assert joao["nome"] in html
    assert servico["titulo"] in html
    assert f'href="homeinwork://prestador/{joao["id"]}"' in html
    assert 'property="og:title"' in html  # prévia no WhatsApp


def test_nunca_mostra_contato(client, servico, prestador_logado):
    joao, _ = prestador_logado
    html = client.get(f"/p/{joao['id']}").text
    assert joao["email"] not in html
    if joao.get("telefone"):
        assert joao["telefone"] not in html


def test_texto_digitado_nao_vira_codigo(client, servico, prestador_logado):
    joao, headers = prestador_logado
    resposta = client.patch("/me", json={"bio": "<script>alert('oi')</script> Eletricista"}, headers=headers)
    assert resposta.status_code == 200, resposta.text
    html = client.get(f"/p/{joao['id']}").text
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_politica_proibe_scripts(client, servico, prestador_logado):
    resposta = client.get(f"/p/{prestador_logado[0]['id']}")
    politica = resposta.headers["content-security-policy"]
    assert "default-src 'none'" in politica and "script-src" not in politica


def test_quem_nao_oferece_servico_da_404(client, cliente_logado):
    resposta = client.get(f"/p/{cliente_logado[0]['id']}")
    assert resposta.status_code == 404
    assert "Perfil não encontrado" in resposta.text


def test_conta_como_visita(client, servico, prestador_logado):
    joao, headers = prestador_logado
    client.get(f"/p/{joao['id']}")
    painel = client.get("/me/painel", headers=headers).json()
    assert painel["visitas_perfil_30_dias"] == 1
