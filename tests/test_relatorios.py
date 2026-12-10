"""Relatório mensal de ganhos (GET /me/ganhos/relatorio e .csv)."""
import csv
import io
from datetime import datetime, timedelta

from app import models, relatorios

HOJE = datetime.now()


def pedir(client, headers, ano=HOJE.year, mes=HOJE.month, planilha=False):
    caminho = "/me/ganhos/relatorio" + (".csv" if planilha else "")
    return client.get(caminho, params={"ano": ano, "mes": mes}, headers=headers)


def ler_planilha(texto):
    assert texto.startswith("﻿")  # BOM: o Excel lê os acentos certo
    return list(csv.reader(io.StringIO(texto[1:]), delimiter=";"))


def test_relatorio_do_mes_com_o_servico_concluido(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado
    resposta = pedir(client, headers)
    assert resposta.status_code == 200
    html = resposta.text
    assert "Relatório de ganhos" in html and relatorios.MESES[HOJE.month - 1] in html
    assert "Instalação de chuveiro" in html
    assert f"HIW-{HOJE.year}-{pedido_concluido['id']:06d}" in html
    assert "R$ 120,00" in html and "R$ 6,00" in html and "R$ 114,00" in html
    assert "Total (1 serviço)" in html
    assert resposta.headers["cache-control"] == "private, no-store"


def test_planilha_no_formato_do_excel_brasileiro(client, pedido_concluido, prestador_logado):
    _, headers = prestador_logado
    resposta = pedir(client, headers, planilha=True)
    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/csv")
    assert f'ganhos-{HOJE.year}-{HOJE.month:02d}.csv' in resposta.headers["content-disposition"]
    cabecalho, linha, total = ler_planilha(resposta.text)
    assert cabecalho[0] == "Concluído em" and cabecalho[-1] == "Para você"
    assert linha[2] == str(pedido_concluido["id"]) and linha[3] == "Instalação de chuveiro"
    assert linha[5:] == ["120,00", "6,00", "114,00"]
    assert total[0] == "Total" and total[5:] == ["120,00", "6,00", "114,00"]


def test_mes_sem_servicos(client, prestador_logado):
    _, headers = prestador_logado
    assert "Nenhum serviço concluído e pago neste mês" in pedir(client, headers).text
    cabecalho, total = ler_planilha(pedir(client, headers, planilha=True).text)
    assert total[5:] == ["0,00", "0,00", "0,00"]


def test_servico_de_outro_mes_nao_entra(client, pedido_concluido, prestador_logado, db):
    pedido = db.get(models.Pedido, pedido_concluido["id"])
    pedido.concluido_em = pedido.concluido_em - timedelta(days=40)
    db.commit()
    _, headers = prestador_logado
    assert "Nenhum serviço" in pedir(client, headers).text


def test_cliente_do_pedido_nao_ve_no_relatorio_dele(client, pedido_concluido, cliente_logado):
    _, headers = cliente_logado  # a Ana pagou, mas os ganhos são do João
    assert "Nenhum serviço" in pedir(client, headers).text


def test_mes_que_ainda_nao_chegou(client, prestador_logado):
    _, headers = prestador_logado
    ano, mes = (HOJE.year + 1, 1) if HOJE.month == 12 else (HOJE.year, HOJE.month + 1)
    assert pedir(client, headers, ano=ano, mes=mes).status_code == 422
    assert pedir(client, headers, mes=13).status_code == 422


def test_relatorio_pede_login(client):
    assert client.get("/me/ganhos/relatorio", params={"ano": 2026, "mes": 1}).status_code == 401
    assert client.get("/me/ganhos/relatorio.csv", params={"ano": 2026, "mes": 1}).status_code == 401


def test_nome_que_vira_formula_no_excel_e_neutralizado(client, pedido_concluido, prestador_logado, db):
    pedido = db.get(models.Pedido, pedido_concluido["id"])
    pedido.cliente.nome = "=HYPERLINK(\"http://golpe\")"
    db.commit()
    _, headers = prestador_logado
    _, linha, _ = ler_planilha(pedir(client, headers, planilha=True).text)
    assert linha[4].startswith("'=")


def test_mes_conta_no_horario_de_brasilia():
    # 1º de dezembro, 00:00 em Brasília = 03:00 em UTC
    inicio, fim = relatorios.limites_do_mes_em_utc(2026, 12)
    assert inicio == datetime(2026, 12, 1, 3, 0)
    assert fim == datetime(2027, 1, 1, 3, 0)


def test_relatorio_tem_a_logo(client, prestador_logado):
    _, headers = prestador_logado
    html = pedir(client, headers).text
    assert 'class="doc-marca"' in html and "data:image/png;base64," in html
