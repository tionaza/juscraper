"""Testes do painel: aprovações, lotes, limite do DJEN e parada."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import leads_djen as ld  # noqa: E402  pylint: disable=wrong-import-position
import painel  # noqa: E402  pylint: disable=wrong-import-position


def _responder_sempre(est, aprovar=True, registro=None):
    """Clica nos balões de aprovação, como o usuário faria."""
    def loop():
        while not est.parar.is_set() and est.fase not in {"concluido", "parado", "erro"}:
            pedido = est.aprovacao
            if pedido:
                if registro is not None:
                    registro.append(pedido.titulo)
                est.responder(pedido.id, aprovar if not callable(aprovar) else aprovar(pedido))
            time.sleep(0.01)
    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return t


def _busca(tmp_path, fetch_factory, leads, lote=500):
    est = painel.Estado("teste", lote=lote)
    est.pausa = 0
    busca = painel.Busca(est, None, ld.Opcoes(tribunais=[None]), tmp_path / "saida.xlsx",
                         ld.Cache(tmp_path / "cache.jsonl"), fetch_factory, leads=leads)
    return est, busca


def _fetch_fixo(itens_por_nome):
    def fabrica(_pausa, _avisar):
        def buscar(params):
            itens = itens_por_nome.get(params["nomeParte"], [])
            return {"count": len(itens), "items": itens}
        return buscar
    return fabrica


def _item(nome, numero, advogado=False, classe=("PROCEDIMENTO DO JUIZADO ESPECIAL CÍVEL", 436), trib="TRF1"):
    return {"id": f"{nome}{numero}", "siglaTribunal": trib, "nomeClasse": classe[0], "codigoClasse": classe[1],
            "nomeOrgao": "JEF", "numeroprocessocommascara": numero, "data_disponibilizacao": "2026-10-01",
            "destinatarios": [{"nome": nome, "polo": "A"}],
            "destinatarioadvogados": (
                [{"advogado": {"nome": "X", "numero_oab": "1", "uf_oab": "CE"}}] if advogado else [])}


def test_busca_completa_com_aprovacao_inicial(tmp_path):
    leads = [ld.Lead("Ana Paula Teste"), ld.Lead("Bruno Lima Teste")]
    itens = {"Ana Paula Teste": [_item("ANA PAULA TESTE", "0001"), _item("ANA PAULA TESTE", "0002", advogado=True)]}
    est, busca = _busca(tmp_path, _fetch_fixo(itens), leads)
    titulos = []
    _responder_sempre(est, registro=titulos)
    busca.start()
    busca.join(10)
    foto = est.foto()
    assert titulos == ["Iniciar expediente"]
    assert foto["fase"] == "concluido" and foto["lead_atual"] == 2 and foto["consultas"] == 2
    assert foto["contagem"] == {"encontrados": 1, "processos": 2, "sem_advogado": 1, "jef": 2, "busca_apreensao": 0}
    assert [a["processo"] for a in foto["achados"]][0] in {"0001", "0002"}
    assert Path(foto["saida"]).exists()


def test_cancelar_no_inicio_nao_consulta(tmp_path):
    chamadas = []

    def fabrica(_p, _a):
        return lambda params: chamadas.append(params) or {"count": 0, "items": []}

    est, busca = _busca(tmp_path, fabrica, [ld.Lead("Ana Paula Teste")])
    _responder_sempre(est, aprovar=False)
    busca.start()
    busca.join(10)
    assert est.fase == "parado" and not chamadas


def test_lote_pede_aprovacao_e_rejeitar_para(tmp_path):
    leads = [ld.Lead(f"Pessoa Numero {c}") for c in "ABCDEFGH"]
    est, busca = _busca(tmp_path, _fetch_fixo({}), leads, lote=3)
    titulos = []
    _responder_sempre(est, aprovar=lambda p: p.titulo == "Iniciar expediente", registro=titulos)
    busca.start()
    busca.join(10)
    assert titulos == ["Iniciar expediente", "Novo lote de consultas"]
    assert est.fase == "parado" and est.consultas == 3


def test_lote_automatico_nao_pergunta(tmp_path):
    leads = [ld.Lead(f"Pessoa Numero {c}") for c in "ABCDEFGH"]
    est, busca = _busca(tmp_path, _fetch_fixo({}), leads, lote=3)
    est.lote_auto = True
    titulos = []
    _responder_sempre(est, registro=titulos)
    busca.start()
    busca.join(10)
    assert titulos == ["Iniciar expediente"] and est.consultas == 8 and est.fase == "concluido"


def test_limite_do_djen_pede_pausa_maior(tmp_path):
    def fabrica(_pausa, avisar):
        def buscar(_params):
            for _ in range(3):
                avisar("DJEN pediu pausa (HTTP 429)")
            return {"count": 0, "items": []}
        return buscar

    est, busca = _busca(tmp_path, fabrica, [ld.Lead("Ana Paula Teste"), ld.Lead("Bruno Lima Teste")])
    est.pausa = 1.0
    titulos = []
    _responder_sempre(est, registro=titulos)
    busca.start()
    busca.join(10)
    assert "DJEN está recusando pedidos" in titulos
    assert est.pausa == 4.0  # dobrou duas vezes, uma por lead
    assert est.limites == 6


def test_erro_em_um_lead_segue_para_o_proximo(tmp_path):
    def fabrica(_p, _a):
        def buscar(params):
            if params["nomeParte"].startswith("Ana"):
                raise RuntimeError("HTTP 400")
            return {"count": 0, "items": []}
        return buscar

    est, busca = _busca(tmp_path, fabrica, [ld.Lead("Ana Paula Teste"), ld.Lead("Bruno Lima Teste")])
    _responder_sempre(est)
    busca.start()
    busca.join(10)
    assert est.erros == 1 and est.lead_atual == 2 and est.fase == "concluido"


def test_demo_gera_nomes_ficticios_e_respostas():
    leads = painel.leads_demo(10)
    assert len({lead.chave for lead in leads}) == 10
    dados = painel.fetcher_demo(0, lambda _m: None)({"nomeParte": leads[0].nome})
    assert dados["count"] == len(dados["items"])
