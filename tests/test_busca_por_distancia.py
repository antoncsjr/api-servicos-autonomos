"""
Busca "perto de mim":
- o profissional liga a localização (PUT /me/localizacao), que é guardada ARREDONDADA (~1 km);
- a busca com perto_lat/perto_lon/raio_km só traz quem ligou e está dentro do raio;
- cada resultado vem com a distância; dá para ordenar do mais perto ao mais longe;
- desligar apaga; a localização nunca aparece no perfil público; excluir a conta apaga.
"""
import pytest

from tests.conftest import SENHA_PADRAO

from app import models
from app.distancia import distancia_km

# Pontos de verdade em Recife: Marco Zero e Boa Viagem (~7 km), e Olinda (~7 km do Marco Zero)
MARCO_ZERO = (-8.0631, -34.8711)
BOA_VIAGEM = (-8.1196, -34.9003)
CARUARU = (-8.2836, -35.9761)  # ~120 km


def ligar_localizacao(client, headers, ponto):
    resposta = client.put("/me/localizacao", headers=headers, json={"latitude": ponto[0], "longitude": ponto[1]})
    assert resposta.status_code == 200, resposta.text
    return resposta.json()


def buscar_perto(client, ponto, raio, **extra):
    parametros = {"perto_lat": ponto[0], "perto_lon": ponto[1], "raio_km": raio, **extra}
    return client.get("/servicos", params=parametros)


def test_distancia_de_haversine():
    assert distancia_km(*MARCO_ZERO, *BOA_VIAGEM) == pytest.approx(7.0, abs=0.5)
    assert distancia_km(*MARCO_ZERO, *CARUARU) == pytest.approx(122, abs=3)
    assert distancia_km(None, 1, 2, 3) is None


def test_localizacao_e_guardada_arredondada(client, prestador_logado):
    _, headers = prestador_logado
    dados = ligar_localizacao(client, headers, (-8.063149, -34.871139))
    assert (dados["latitude"], dados["longitude"]) == (-8.06, -34.87)  # ~1 km, nunca a casa
    assert dados["atualizada_em"] is not None
    assert client.get("/me/localizacao", headers=headers).json()["latitude"] == -8.06


def test_busca_perto_respeita_o_raio(client, servico, prestador_logado):
    _, headers = prestador_logado
    ligar_localizacao(client, headers, MARCO_ZERO)

    perto = buscar_perto(client, BOA_VIAGEM, 10)
    assert perto.status_code == 200, perto.text
    assert [s["id"] for s in perto.json()] == [servico["id"]]
    assert perto.json()[0]["distancia_km"] == pytest.approx(7.0, abs=1.5)

    assert buscar_perto(client, BOA_VIAGEM, 5).json() == []  # 7 km não cabe em 5
    assert buscar_perto(client, CARUARU, 50).json() == []


def test_quem_nao_ligou_a_localizacao_nao_aparece(client, servico):
    assert buscar_perto(client, MARCO_ZERO, 200).json() == []
    # Sem a busca por distância, continua aparecendo normalmente (e sem distância)
    normal = client.get("/servicos").json()
    assert [s["id"] for s in normal] == [servico["id"]]
    assert normal[0]["distancia_km"] is None


def test_ordenar_do_mais_perto(client, servico, prestador_logado, criar_usuario, login, categoria):
    _, h_joao = prestador_logado
    ligar_localizacao(client, h_joao, CARUARU)  # João longe
    criar_usuario("Maria", email="maria@teste.com", cidade="Recife", uf="PE")
    h_maria = login("maria@teste.com")
    servico_maria = client.post("/servicos", headers=h_maria, json={
        "titulo": "Pintura de parede", "preco": "300.00", "unidade_preco": "por_servico",
        "categoria_id": categoria["id"],
    }).json()
    ligar_localizacao(client, h_maria, BOA_VIAGEM)  # Maria perto

    ordem = buscar_perto(client, MARCO_ZERO, 200, ordenar="mais_perto").json()
    assert [s["id"] for s in ordem] == [servico_maria["id"], servico["id"]]
    assert ordem[0]["distancia_km"] < ordem[1]["distancia_km"]


def test_parametros_incompletos_ou_ordem_sem_localizacao(client):
    assert client.get("/servicos?perto_lat=-8&perto_lon=-34").status_code == 422  # falta o raio
    assert client.get("/servicos?raio_km=10").status_code == 422
    assert client.get("/servicos?ordenar=mais_perto").status_code == 422
    assert client.get("/servicos?perto_lat=-8&perto_lon=-34&raio_km=500").status_code == 422  # raio demais


def test_desligar_apaga_e_tira_da_busca(client, servico, prestador_logado):
    _, headers = prestador_logado
    ligar_localizacao(client, headers, MARCO_ZERO)
    assert client.delete("/me/localizacao", headers=headers).status_code == 204
    assert client.get("/me/localizacao", headers=headers).json() == {
        "latitude": None, "longitude": None, "atualizada_em": None,
    }
    assert buscar_perto(client, MARCO_ZERO, 10).json() == []


def test_localizacao_nao_aparece_no_perfil_publico(client, servico, prestador_logado):
    joao, headers = prestador_logado
    ligar_localizacao(client, headers, MARCO_ZERO)
    perfil = client.get(f"/prestadores/{joao['id']}").text
    busca = client.get("/servicos").text
    for texto in (perfil, busca):
        assert "latitude" not in texto and "-8.06" not in texto


def test_exportar_e_excluir_conta(client, db, prestador_logado):
    joao, headers = prestador_logado
    ligar_localizacao(client, headers, MARCO_ZERO)
    exportado = client.get("/me/exportar", headers=headers).json()
    assert exportado["localizacao"]["latitude"] == -8.06  # LGPD: a pessoa vê o que guardamos

    assert client.post("/me/excluir-conta", headers=headers, json={"senha": SENHA_PADRAO}).status_code == 204
    usuario = db.get(models.Usuario, joao["id"])
    db.refresh(usuario)
    assert (usuario.latitude, usuario.longitude, usuario.localizacao_em) == (None, None, None)
