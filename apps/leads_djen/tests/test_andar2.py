"""Testes do segundo andar (Instagram): ganchos, revisão OAB/LGPD, triagem e expediente."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import andar2_instagram as a2  # noqa: E402  pylint: disable=wrong-import-position
import painel  # noqa: E402  pylint: disable=wrong-import-position


def test_temas_padrao_e_tema_livre():
    """Temas prontos são reconhecidos; tema livre vira genérico."""
    temas = a2.ler_temas(texto="busca e apreensão\nINSS negou\nDivórcio consensual\n")
    assert [t["nome"] for t in temas] == ["Busca e apreensão de veículo", "Benefício do INSS negado",
                                          "Divórcio consensual"]
    assert temas[2].get("generico")
    assert len(a2.ler_temas(texto="# só comentário\n")) == len(a2.TEMAS_PADRAO)


def test_nota_gancho_pune_cumprimento_e_premia_numero():
    """Cumprimento derruba a nota; número e tensão sobem."""
    fraco = a2.nota_gancho("Olá pessoal, hoje vou falar sobre um assunto")
    forte = a2.nota_gancho("O INSS negou seu benefício? Você tem 30 dias para recorrer.")
    assert fraco["eliminatorios"] and fraco["veredito"] == "FRACO"
    assert forte["nota"] > fraco["nota"] + 30


def test_ganchos_de_todos_os_temas_passam_na_revisao():
    """Os textos prontos não podem disparar a Revisora OAB."""
    for chave, tema in a2.TEMAS.items():
        opcoes = a2.ganchos(dict(tema, chave=chave))
        assert len(opcoes) >= 5
        legenda = a2.legenda(opcoes[0]["texto"], tema, "Reel")
        assert a2.revisar(legenda).nivel == "ok", (chave, a2.revisar(legenda).alertas)
        assert a2.conferir_legenda(legenda, tema["termos"])["veredito"] in {"PRONTA", "REVISAR"}


def test_revisora_bloqueia_promessa_preco_e_dados():
    """Promessa, gratuidade, autoelogio e CPF são bloqueados."""
    rev = a2.revisar("Causa ganha — consulta grátis com o melhor advogado. CPF 123.456.789-09")
    assert rev.nivel == "bloqueio"
    assert "—" not in rev.texto
    assert len(rev.alertas) == 4
    assert a2.revisar("Sou especialista em INSS").nivel == "alerta"


def test_triagem_dos_comentarios_de_exemplo():
    """Cada comentário do exemplo cai na categoria certa."""
    texto = (Path(a2.__file__).parent / "instagram" / "comentarios_exemplo.txt").read_text(encoding="utf-8")
    temas = a2.ler_temas(texto="")
    cats = {c.usuario: a2.classificar(c, temas).categoria for c in a2.ler_comentarios(texto)}
    assert cats["maria.fic.souza"] == "PALAVRA-CHAVE"
    assert cats["carlos.modelo"] == "LEAD"
    assert cats["renda.extra.ja"] == "RUÍDO"
    assert cats["bia_simulada"] == "APOIO"
    assert cats["lucia.demo"] == "LEAD"


def test_rascunho_so_para_quem_escreveu_e_sem_dados_publicos():
    """Lead recebe resposta pública sem pedir dados; apoio não."""
    temas = a2.ler_temas(texto="")
    lead = a2.classificar(a2.Comentario("carlos.modelo", "tomaram meu carro ontem"), temas)
    partes = a2.rascunhos(lead, a2.tema_por_nome(lead.tema, temas))
    assert partes[0]["onde"] == "Resposta ao comentário" and "Não poste documentos" in partes[0]["texto"]
    assert a2.rascunhos(a2.classificar(a2.Comentario("x", "top demais"), temas), None) == []


def test_expediente_completo_com_edicao_no_balao(tmp_path):
    """Edição com bloqueio volta à mesa; rejeição fica registrada."""
    est = painel.Estado("Instagram", lote=0, agentes=a2.AGENTES2)
    est.contagem = dict.fromkeys(painel.Andar2.CONTAGEM, 0)
    est.extra = {"pauta": [], "leads": [], "prontos": []}
    comentarios = a2.ler_comentarios("@maria.fic: JUIZADO\n@joao.fic: o INSS negou meu auxílio\n@spam: sigam @x\n")
    exp = a2.Expediente(est, a2.ler_temas(texto=""), comentarios, tmp_path)
    vistos: list[str] = []

    def mesa():
        while exp.is_alive() or not vistos:
            p = est.aprovacao
            if p:
                vistos.append(p.titulo)
                editado = None
                if p.titulo.startswith("Post de quarta"):
                    editado = (p.rascunho or "") + "\nResultado garantido!"  # edição com bloqueio: volta para a mesa
                elif p.titulo.startswith("Post de sexta"):
                    est.responder(p.id, False)
                    time.sleep(0.02)
                    continue
                est.responder(p.id, True, editado)
            time.sleep(0.01)

    t = threading.Thread(target=mesa, daemon=True)
    t.start()
    exp.start()
    exp.join(10)
    foto = est.foto()
    assert foto["fase"] == "concluido"
    assert vistos.count("Post de quarta (Stories)") >= 2
    assert foto["contagem"]["rejeitados"] >= 1
    assert foto["contagem"]["leads"] == 2
    assert {lead["categoria"] for lead in foto["extra"]["leads"]} == {"PALAVRA-CHAVE", "LEAD", "RUÍDO"}
    assert (tmp_path / "leads_instagram.xlsx").exists()
    md = (tmp_path / "conteudo_semana.md").read_text(encoding="utf-8")
    assert "Briefing para animar" in md and "REJEITADO" in md


def test_api_do_andar2(tmp_path):
    """A API abre o expediente, aprova e entrega a planilha."""
    import json  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415
    from http.server import ThreadingHTTPServer  # noqa: PLC0415

    andar2 = painel.Andar2(tmp_path)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), painel.criar_handler(painel.Estado("x", 1), andar2))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def post(caminho, corpo):
        req = urllib.request.Request(base + caminho, json.dumps(corpo).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 - servidor local do teste
            return json.loads(resp.read())

    try:
        assert post("/api/andar2/controle", {"acao": "auto", "valor": True})["ok"]
        assert post("/api/andar2/controle", {"acao": "iniciar", "temas": "BPC", "comentarios": "@a.b: BPC"})["ok"]
        for _ in range(300):
            with urllib.request.urlopen(base + "/api/andar2/estado", timeout=5) as resp:  # noqa: S310
                foto = json.loads(resp.read())
            if foto["aprovacao"]:
                post("/api/andar2/decisao", {"id": foto["aprovacao"]["id"], "aprovar": True})
            if foto["fase"] == "concluido":
                break
            time.sleep(0.02)
        assert foto["fase"] == "concluido"
        assert (tmp_path / "temas.txt").read_text(encoding="utf-8").strip() == "BPC"
        with urllib.request.urlopen(base + "/andar2/planilha", timeout=5) as resp:  # noqa: S310
            assert resp.read()[:2] == b"PK"
    finally:
        srv.shutdown()
        srv.server_close()
