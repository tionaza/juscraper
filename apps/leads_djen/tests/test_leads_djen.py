"""Testes do buscador de leads no DJEN, com respostas reais gravadas do juscraper."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import leads_djen as ld  # noqa: E402  pylint: disable=wrong-import-position

SAMPLES = Path(__file__).resolve().parents[3] / "tests" / "comunica_cnj" / "samples" / "listar_comunicacoes"


def _sample(nome):
    return json.loads((SAMPLES / nome).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "linha,nome,cpf",
    [
        ("Maria José da Silva", "Maria José da Silva", ""),
        ("MARIA JOSE DA SILVA;123.456.789-09", "MARIA JOSE DA SILVA", "12345678909"),
        ("12345678909, Maria da Silva", "Maria da Silva", "12345678909"),
        ("João Souza\t123.456.789-09", "João Souza", "12345678909"),
    ],
)
def test_lead_da_linha(linha, nome, cpf):
    lead = ld.lead_da_linha(linha)
    assert (lead.nome, lead.cpf) == (nome, cpf)


@pytest.mark.parametrize("linha", ["", "NOME", "nome;cpf", "   "])
def test_lead_da_linha_ignora_cabecalho_e_vazio(linha):
    assert ld.lead_da_linha(linha) is None


def test_ler_leads_remove_repetidos_e_aceita_cp1252(tmp_path):
    arq = tmp_path / "leads.csv"
    arq.write_bytes("NOME;CPF\nJosé Antônio Lima;111.222.333-44\nJOSE ANTONIO LIMA\nAna Paula Reis\n".encode("cp1252"))
    leads = ld.ler_leads(arq)
    assert [lead.chave for lead in leads] == ["JOSE ANTONIO LIMA", "ANA PAULA REIS"]


def test_agrupar_exige_nome_exato_entre_destinatarios():
    itens = _sample("single_page.json")["items"]
    alvo = itens[0]["destinatarios"][0]
    lead = ld.Lead(nome=alvo["nome"].lower())
    processos = ld.agrupar(lead, itens)
    assert processos, "o destinatário do sample deveria ser encontrado"
    assert all(p.polos for p in processos)
    numeros = {ld._numero(i) for i in itens  # pylint: disable=protected-access
               if any(ld.normalizar_nome(d["nome"]) == lead.chave for d in i["destinatarios"])}
    assert {p.numero for p in processos} == numeros
    assert not ld.agrupar(ld.Lead(nome="Nome Que Nao Existe Em Lugar Nenhum"), itens)


def test_linha_marca_advogado_e_sem_advogado():
    itens = _sample("single_page.json")["items"]
    com_adv = next(i for i in itens if i["destinatarioadvogados"])
    lead = ld.Lead(nome=com_adv["destinatarios"][0]["nome"])
    linha = ld.agrupar(lead, [com_adv])[0].linha()
    assert linha["sem_advogado"] == "NAO"
    assert "OAB" in linha["advogados_nas_intimacoes"]

    sem_adv = {**com_adv, "id": "x", "destinatarioadvogados": []}
    linha = ld.agrupar(lead, [sem_adv])[0].linha()
    assert linha["sem_advogado"] == "SIM"


def test_classificacao_jef_e_busca_apreensao():
    assert ld.eh_juizado_federal("TRF1", "PROCEDIMENTO DO JUIZADO ESPECIAL CÍVEL", 436, "1ª Vara")
    assert ld.eh_juizado_federal("TRF5", "PROCEDIMENTO COMUM", 7, "35ª VARA FEDERAL - JEF")
    assert not ld.eh_juizado_federal("TJPA", "PROCEDIMENTO DO JUIZADO ESPECIAL CÍVEL", 436, "JEC")
    assert ld.eh_busca_apreensao("BUSCA E APREENSÃO EM ALIENAÇÃO FIDUCIÁRIA", 81)
    assert ld.eh_busca_apreensao("Busca e Apreensão", None)
    assert not ld.eh_busca_apreensao("PROCEDIMENTO COMUM CÍVEL", 7)


def test_consultar_pagina_ate_o_count():
    paginas = {1: _sample("results_normal_page_01.json"), 2: _sample("results_normal_page_02.json")}
    pedidos = []

    def fetch(params):
        pedidos.append(params)
        return paginas.get(params["pagina"], {"count": 0, "items": []})

    itens = ld.consultar(fetch, {"nomeParte": "X"}, max_paginas=20)
    assert itens
    assert pedidos[0]["nomeParte"] == "X" and pedidos[0]["itensPorPagina"] == 100
    assert len(pedidos) <= 3


def test_processar_usa_cache_e_gera_planilha(tmp_path):
    itens = _sample("single_page.json")["items"]
    nome = itens[0]["destinatarios"][0]["nome"]
    chamadas = []

    def fetch(params):
        chamadas.append(params)
        return {"count": len(itens), "items": itens}

    leads = [ld.Lead(nome=nome, cpf="12345678909"), ld.Lead(nome="Fulano Inexistente Teste")]
    op = ld.Opcoes(tribunais=["TRF1"], inicio="2024-01-01", buscar_cpf=True)
    cache = ld.Cache(tmp_path / "cache.jsonl")
    linhas, resumo = ld.processar(leads, fetch, cache, op)
    assert chamadas[0]["siglaTribunal"] == "TRF1" and chamadas[0]["dataDisponibilizacaoInicio"] == "2024-01-01"
    assert any(c.get("texto") == "123.456.789-09" for c in chamadas)
    assert resumo[0]["status"] == "ENCONTRADO" and resumo[1]["status"] == "SEM RESULTADO"
    assert linhas

    feitas = len(chamadas)
    ld.processar(leads, fetch, ld.Cache(tmp_path / "cache.jsonl"), op)
    assert len(chamadas) == feitas, "segunda rodada deve vir toda do cache"

    caminhos = ld.salvar(tmp_path / "saida.xlsx", linhas, resumo)
    assert caminhos[0].exists()


def test_cpf_no_texto_confere_o_numero():
    assert ld.cpf_no_texto("12345678909", "Intime-se FULANO, CPF 123.456.789-09, para...")
    assert ld.cpf_no_texto("12345678909", "CPF: 12345678909.")
    assert not ld.cpf_no_texto("12345678909", "CPF 123.456.789-08")
    assert not ld.cpf_no_texto("12345678909", "processo 9912345678909")


def test_busca_por_cpf_descarta_comunicacao_sem_o_cpf():
    item = _sample("single_page.json")["items"][0]
    lead = ld.Lead(nome="Outra Pessoa Qualquer", cpf="12345678909")
    assert not ld.agrupar(lead, [], [item])
    achado = {**item, "texto": "Intime-se, CPF 123.456.789-09."}
    assert ld.agrupar(lead, [], [achado])[0].linha()["encontrado_por"] == "cpf no texto"


def test_erro_em_um_lead_nao_para_a_lista(tmp_path):
    def fetch(params):
        raise RuntimeError("DJEN respondeu HTTP 400")

    _, resumo = ld.processar([ld.Lead(nome="Ana Maria Teste")], fetch, ld.Cache(tmp_path / "c.jsonl"),
                             ld.Opcoes(tribunais=[None]))
    assert resumo[0]["status"].startswith("ERRO")


def test_cache_descarta_linha_cortada_e_regrava(tmp_path):
    caminho = tmp_path / "cache.jsonl"
    caminho.write_text('{"chave": "a", "itens": [1]}\n{"chave": "b", "itens": [{"x": "cort', encoding="utf-8")
    cache = ld.Cache(caminho)
    assert cache.obter("a") == [1] and cache.obter("b") is None and cache.descartadas == 1
    assert ld.Cache(caminho).descartadas == 0


def test_cache_guarda_so_campos_usados():
    item = _sample("single_page.json")["items"][0]
    enxuto = ld.enxugar(item, manter_texto=False)
    assert "texto" not in enxuto and enxuto["destinatarios"][0]["nome"] == item["destinatarios"][0]["nome"]
    lead = ld.Lead(nome=item["destinatarios"][0]["nome"])
    assert ld.agrupar(lead, [item])[0].linha() == ld.agrupar(lead, [enxuto])[0].linha()
    assert len(json.dumps(enxuto)) < len(json.dumps(item)) / 2


def test_cache_aceita_separador_unicode_no_texto(tmp_path):
    cache = ld.Cache(tmp_path / "cache.jsonl")
    cache.gravar("a", [{"texto": "linha\u2028outra\x85fim\x1c"}])
    relido = ld.Cache(tmp_path / "cache.jsonl")
    assert relido.descartadas == 0 and relido.obter("a")[0]["texto"].endswith("fim\x1c")
