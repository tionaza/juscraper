"""Painel no navegador para acompanhar a busca de leads no DJEN.

Cada etapa da busca é um "agente" com cubículo próprio num escritório em pixel
art: a leitora da lista, o pesquisador que consulta o DJEN, o analista que
confere os nomes, a triagem (sem advogado, Juizado Federal, busca e apreensão)
e o arquivista que grava a planilha. Verde é trabalhando, amarelo é esperando,
vermelho é erro ou limite do DJEN, e um balão na sua mesa pede aprovação nos
pontos críticos: antes de começar, a cada lote de consultas e quando o DJEN
começa a recusar pedidos.

O segundo andar (``andar2_instagram.py``) é a captação pelo Instagram: pauta,
ganchos, legendas, revisão OAB/LGPD e triagem dos comentários, com cada
rascunho aprovado na sua mesa. Ele não acessa o Instagram.

Uso::

    python painel.py leads.txt            # abre http://127.0.0.1:8765
    python painel.py --demo               # simulação, sem acessar o DJEN
    python painel.py --andar 2            # só o segundo andar (Instagram)

O servidor só atende no próprio computador (127.0.0.1).
"""
from __future__ import annotations

import argparse
import json
import random
import threading
import time
import webbrowser
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import andar2_instagram as a2
import leads_djen as ld

AQUI = Path(__file__).resolve().parent

AGENTES = [
    ("leitora", "Leitora da Lista", "Lê e limpa a lista de leads"),
    ("pesquisador", "Pesquisador DJEN", "Consulta o DJEN por nome"),
    ("analista", "Analista de Nomes", "Confere o nome exato e o polo"),
    ("triagem", "Triagem", "Sem advogado, JEF, busca e apreensão"),
    ("arquivista", "Arquivista", "Grava o cache e a planilha"),
]


@dataclass
class Agente:
    """Um cubículo do escritório."""

    id: str
    nome: str
    papel: str
    estado: str = "ocioso"  # ocioso | trabalhando | aguardando | erro | concluido
    tarefa: str = "Aguardando expediente"
    feitos: int = 0


@dataclass
class Aprovacao:
    """Pedido de autorização exibido na mesa do usuário."""

    id: int
    titulo: str
    texto: str
    aprovar: str = "Aprovar"
    rejeitar: str = "Rejeitar"
    rascunho: str | None = None  # texto editável no balão (andar 2)
    resposta: bool | None = None
    texto_final: str | None = None
    evento: threading.Event = field(default_factory=threading.Event, repr=False)

    def publico(self) -> dict[str, Any]:
        """Campos enviados ao navegador."""
        return {"id": self.id, "titulo": self.titulo, "texto": self.texto,
                "aprovar": self.aprovar, "rejeitar": self.rejeitar, "rascunho": self.rascunho}


class Estado:
    """Tudo o que o navegador vê, protegido por uma trava."""

    def __init__(self, arquivo: str, lote: int, agentes: list[tuple[str, str, str]] | None = None) -> None:
        self.trava = threading.RLock()
        self.agentes = {a: Agente(a, n, p) for a, n, p in (agentes or AGENTES)}
        self.fase = "preparando"
        self.arquivo = arquivo
        self.total_leads = 0
        self.lead_atual = 0
        self.consultas = 0
        self.erros = 0
        self.limites = 0
        self.inicio: float | None = None
        self.lote = lote
        self.lote_auto = False
        self.pausa = 1.0
        self.saida = ""
        self.contagem = {"encontrados": 0, "processos": 0, "sem_advogado": 0, "jef": 0, "busca_apreensao": 0}
        self.achados: deque[dict[str, Any]] = deque(maxlen=60)
        self.log: deque[dict[str, Any]] = deque(maxlen=200)
        self.ritmo: deque[int] = deque([0] * 30, maxlen=30)  # consultas a cada 10 s
        self.aprovacao: Aprovacao | None = None
        self.extra: dict[str, Any] = {}
        self.pausado = threading.Event()
        self.parar = threading.Event()
        self._seq = 0

    def agente(self, aid: str, estado: str, tarefa: str, feito: bool = False) -> None:
        """Muda o estado de um cubículo."""
        with self.trava:
            ag = self.agentes[aid]
            ag.estado, ag.tarefa = estado, tarefa
            ag.feitos += 1 if feito else 0

    def registrar(self, quem: str, texto: str, nivel: str = "info") -> None:
        """Linha do diário do escritório."""
        with self.trava:
            self.log.append({"hora": time.strftime("%H:%M:%S"), "quem": quem, "texto": texto, "nivel": nivel})

    def pedir_aprovacao(self, titulo: str, texto: str, aprovar: str = "Aprovar", rejeitar: str = "Rejeitar") -> bool:
        """Bloqueia a busca até o usuário clicar; parar o painel conta como rejeitar."""
        return bool(self._pedir(titulo, texto, aprovar, rejeitar).resposta)

    def pedir_aprovacao_texto(self, titulo: str, texto: str, rascunho: str, aprovar: str = "Aprovar",
                              rejeitar: str = "Rejeitar") -> tuple[bool, str]:
        """Como :meth:`pedir_aprovacao`, com um rascunho que o usuário pode editar no balão."""
        pedido = self._pedir(titulo, texto, aprovar, rejeitar, rascunho)
        return bool(pedido.resposta), pedido.texto_final if pedido.texto_final is not None else rascunho

    def _pedir(self, titulo: str, texto: str, aprovar: str, rejeitar: str, rascunho: str | None = None) -> Aprovacao:
        with self.trava:
            self._seq += 1
            pedido = Aprovacao(self._seq, titulo, texto, aprovar, rejeitar, rascunho)
            self.aprovacao = pedido
            fase_antes, self.fase = self.fase, "aguardando_aprovacao"
        self.registrar("Sua mesa", f"Pedido de aprovação: {titulo}", "alerta")
        while not pedido.evento.wait(0.5):
            if self.parar.is_set():
                pedido.resposta = False
                break
        with self.trava:
            self.aprovacao = None
            self.fase = fase_antes
        self.registrar("Sua mesa", f"{'Aprovado' if pedido.resposta else 'Rejeitado'}: {titulo}",
                       "ok" if pedido.resposta else "alerta")
        return pedido

    def responder(self, pid: int, aprovar: bool, texto: str | None = None) -> bool:
        """Resposta vinda do navegador (``texto`` é o rascunho editado, quando houver)."""
        with self.trava:
            pedido = self.aprovacao
            if not pedido or pedido.id != pid:
                return False
            pedido.resposta = aprovar
            if pedido.rascunho is not None and isinstance(texto, str):
                pedido.texto_final = texto
            pedido.evento.set()
            return True

    def contar_consulta(self) -> None:
        """Soma uma consulta ao total e ao gráfico de ritmo."""
        with self.trava:
            self.consultas += 1
            self.ritmo[-1] += 1

    def foto(self) -> dict[str, Any]:
        """JSON completo para o navegador."""
        with self.trava:
            decorrido = time.time() - self.inicio if self.inicio else 0
            feitos = self.lead_atual
            eta = (decorrido / feitos) * (self.total_leads - feitos) if feitos and self.fase == "rodando" else None
            return {
                "fase": "pausado" if self.pausado.is_set() and self.fase == "rodando" else self.fase,
                "arquivo": self.arquivo,
                "total_leads": self.total_leads,
                "lead_atual": self.lead_atual,
                "consultas": self.consultas,
                "erros": self.erros,
                "limites": self.limites,
                "decorrido": round(decorrido),
                "eta": round(eta) if eta is not None else None,
                "lote": self.lote,
                "lote_auto": self.lote_auto,
                "pausa": self.pausa,
                "saida": self.saida,
                "contagem": dict(self.contagem),
                "agentes": [asdict(a) for a in self.agentes.values()],
                "achados": list(self.achados),
                "log": list(self.log)[-80:],
                "ritmo": list(self.ritmo),
                "aprovacao": self.aprovacao.publico() if self.aprovacao else None,
                "extra": {k: v for k, v in self.extra.items() if not k.startswith("_")},
            }


# --------------------------------------------------------------------------- busca


class Busca(threading.Thread):
    """Executa a busca lead a lead, publicando cada passo no :class:`Estado`."""

    LIMITES_PARA_PERGUNTAR = 3

    def __init__(self, est: Estado, leads_path: Path | None, op: ld.Opcoes, saida: Path,
                 cache: ld.Cache, fetch_factory: Callable[[float, Callable[[str], None]], ld.Fetcher],
                 leads: list[ld.Lead] | None = None) -> None:
        super().__init__(daemon=True)
        self.est, self.leads_path, self.op, self.saida, self.cache = est, leads_path, op, saida, cache
        self.fetch_factory = fetch_factory
        self.leads = leads or []
        self.linhas: list[dict[str, Any]] = []
        self.resumo: list[dict[str, Any]] = []
        self.limites_no_lead = 0
        self.ultimo_lote = 0

    # -- avisos vindos do fetcher (limite do DJEN, falha de rede)
    def _aviso(self, msg: str) -> None:
        est = self.est
        with est.trava:
            est.limites += 1
        self.limites_no_lead += 1
        est.agente("pesquisador", "erro", msg.strip())
        est.registrar("Pesquisador DJEN", msg.strip(), "erro")

    def _fetch(self) -> ld.Fetcher:
        base = self.fetch_factory(self.est.pausa, self._aviso)

        def contado(params: dict[str, Any]) -> dict[str, Any]:
            while self.est.pausado.is_set() and not self.est.parar.is_set():
                time.sleep(0.3)
            if self.est.parar.is_set():
                raise InterruptedError("busca parada pelo usuário")
            self.est.agente("pesquisador", "trabalhando",
                            f"[Consultando] página {params.get('pagina', 1)}")
            dados = base(params)
            self.est.contar_consulta()
            return dados

        return contado

    def run(self) -> None:  # noqa: C901 - roteiro linear de etapas, cada uma curta
        """Lê a lista, pede a aprovação inicial e consulta lead a lead."""
        est = self.est
        try:
            self._ler_lista()
            if not self.leads:
                return
            estimativa = len(self.leads) * len(self.op.tribunais) * (2 if self.op.buscar_cpf else 1)
            minutos = max(1, round(estimativa * (est.pausa + 0.6) / 60))
            if not est.pedir_aprovacao(
                "Iniciar expediente",
                f"Consultar {len(self.leads)} leads no DJEN: cerca de {estimativa} consultas "
                f"e {minutos} min com pausa de {est.pausa:g}s.",
                "Aprovar e começar", "Cancelar",
            ):
                self._encerrar("parado", "Expediente cancelado na sua mesa.")
                return
            with est.trava:
                est.fase, est.inicio = "rodando", time.time()
            fetch = self._fetch()
            pausa_atual = est.pausa
            for n, lead in enumerate(self.leads, start=1):
                if est.parar.is_set():
                    break
                if est.pausa != pausa_atual:
                    fetch, pausa_atual = self._fetch(), est.pausa
                if not self._checkpoint_lote():
                    break
                self._um_lead(n, lead, fetch)
                if self.limites_no_lead >= self.LIMITES_PARA_PERGUNTAR and not self._checkpoint_limite():
                    break
                if n % 25 == 0:
                    self._salvar(parcial=True)
            self._encerrar("parado" if est.parar.is_set() else "concluido", "Expediente encerrado.")
        except Exception as exc:  # noqa: BLE001 - o painel precisa mostrar o erro em vez de morrer calado
            est.registrar("Escritório", f"Erro inesperado: {exc}", "erro")
            self._encerrar("erro", f"Erro: {exc}")

    def _ler_lista(self) -> None:
        est = self.est
        est.agente("leitora", "trabalhando", "[Lendo] lista de leads")
        if self.leads_path is not None:
            self.leads = ld.ler_leads(self.leads_path)
        with est.trava:
            est.total_leads = len(self.leads)
        if not self.leads:
            est.agente("leitora", "erro", "Nenhum lead válido na lista")
            est.registrar("Leitora da Lista", "Nenhum lead válido (cada linha precisa de nome e sobrenome).", "erro")
            self._encerrar("erro", "Lista vazia")
            return
        com_cpf = sum(1 for lead in self.leads if len(lead.cpf) == 11)
        est.agente("leitora", "concluido", f"{len(self.leads)} leads prontos ({com_cpf} com CPF)", feito=True)
        est.registrar("Leitora da Lista",
                      f"{len(self.leads)} leads lidos, {com_cpf} com CPF, repetidos removidos.", "ok")

    def _checkpoint_lote(self) -> bool:
        est = self.est
        if est.consultas - self.ultimo_lote < est.lote:
            return True
        self.ultimo_lote = est.consultas
        if est.lote_auto:
            est.registrar("Sua mesa", f"Lote de {est.lote} consultas aprovado automaticamente.", "info")
            return True
        est.agente("pesquisador", "aguardando", "Esperando sua aprovação do próximo lote")
        ok = est.pedir_aprovacao(
            "Novo lote de consultas",
            f"Já foram {est.consultas} consultas e {est.lead_atual} de {est.total_leads} leads. "
            f"Liberar mais {est.lote} consultas?",
            "Liberar lote", "Parar e salvar",
        )
        if not ok:
            est.parar.set()
        return ok

    def _checkpoint_limite(self) -> bool:
        est = self.est
        self.limites_no_lead = 0
        nova = min(est.pausa * 2, 10.0)
        est.agente("pesquisador", "aguardando", "DJEN está limitando: esperando sua decisão")
        ok = est.pedir_aprovacao(
            "DJEN está recusando pedidos",
            "O DJEN pediu para ir mais devagar várias vezes seguidas. "
            f"Continuar com pausa de {nova:g}s entre consultas?",
            f"Continuar ({nova:g}s)", "Parar e salvar",
        )
        if ok:
            with est.trava:
                est.pausa = nova
        else:
            est.parar.set()
        return ok

    def _um_lead(self, n: int, lead: ld.Lead, fetch: ld.Fetcher) -> None:
        est = self.est
        with est.trava:
            est.lead_atual = n - 1
        est.agente("pesquisador", "trabalhando", f"[Consultando] {lead.nome}")
        self.limites_no_lead = 0
        try:
            por_nome = ld.buscar_consulta(fetch, self.cache, "nomeParte", lead.nome, self.op)
            por_cpf = (ld.buscar_consulta(fetch, self.cache, "texto", ld.formatar_cpf(lead.cpf), self.op)
                       if self.op.buscar_cpf and len(lead.cpf) == 11 else [])
        except InterruptedError:
            return
        except Exception as exc:  # noqa: BLE001 - um lead com erro não para a lista
            with est.trava:
                est.erros += 1
                est.lead_atual = n
            est.agente("pesquisador", "erro", f"Erro em {lead.nome}: {exc}")
            est.registrar("Pesquisador DJEN", f"{lead.nome}: {exc}", "erro")
            self.resumo.append(ld.resumo_do_lead(lead, [], f"ERRO: {exc}"))
            return
        est.agente("pesquisador", "trabalhando",
                   f"{len(por_nome) + len(por_cpf)} intimações de {lead.nome}", feito=True)
        est.agente("arquivista", "trabalhando", "[Guardando] resposta no cache")

        est.agente("analista", "trabalhando", f"[Conferindo] nome exato de {lead.nome}")
        processos = [p.linha() for p in ld.agrupar(lead, por_nome, por_cpf)]
        if self.op.somente_sem_advogado:
            processos = [p for p in processos if p["sem_advogado"] == "SIM"]
        descartadas = len(por_nome) - sum(p["comunicacoes"] for p in processos)
        est.agente("analista", "trabalhando",
                   f"{len(processos)} processo(s), {max(descartadas, 0)} homônimo(s) descartado(s)", feito=True)

        est.agente("triagem", "trabalhando", f"[Classificando] {len(processos)} processo(s)")
        self._triar(lead, processos)
        self.linhas.extend(processos)
        self.resumo.append(ld.resumo_do_lead(lead, processos, "ENCONTRADO" if processos else "SEM RESULTADO"))
        with est.trava:
            est.lead_atual = n
        est.agente("arquivista", "ocioso", f"{len(self.linhas)} linhas na planilha")

    def _triar(self, lead: ld.Lead, processos: list[dict[str, Any]]) -> None:
        est = self.est
        with est.trava:
            c = est.contagem
            c["encontrados"] += 1 if processos else 0
            c["processos"] += len(processos)
            for p in processos:
                sem = p["sem_advogado"] == "SIM"
                c["sem_advogado"] += sem
                c["jef"] += p["juizado_federal"] == "SIM"
                c["busca_apreensao"] += p["busca_e_apreensao"] == "SIM"
                if sem or p["juizado_federal"] == "SIM" or p["busca_e_apreensao"] == "SIM":
                    est.achados.appendleft({k: p[k] for k in (
                        "lead_nome", "processo", "tribunal", "classe", "polo_do_lead", "sem_advogado",
                        "juizado_federal", "busca_e_apreensao", "ultima_comunicacao", "link_ultima_comunicacao")})
        sem = sum(p["sem_advogado"] == "SIM" for p in processos)
        if processos:
            est.registrar("Triagem", f"{lead.nome}: {len(processos)} processo(s), {sem} sem advogado.",
                          "ok" if sem else "info")
        est.agente("triagem", "ocioso", f"{sem} sem advogado em {lead.nome}" if processos else "Sem processos",
                   feito=True)

    def _salvar(self, parcial: bool = False) -> None:
        est = self.est
        est.agente("arquivista", "trabalhando", "[Gravando] planilha")
        caminhos = ld.salvar(self.saida, self.linhas, self.resumo)
        with est.trava:
            est.saida = str(caminhos[0])
        est.agente("arquivista", "concluido" if not parcial else "ocioso",
                   f"Planilha salva ({len(self.linhas)} linhas)", feito=True)
        if not parcial:
            est.registrar("Arquivista", f"Planilha salva em {caminhos[0]}", "ok")

    def _encerrar(self, fase: str, texto: str) -> None:
        est = self.est
        if self.linhas or self.resumo:
            self._salvar()
        with est.trava:
            est.fase = fase
        for aid, ag in est.agentes.items():
            if ag.estado != "erro" and aid != "arquivista":
                est.agente(aid, "concluido" if fase == "concluido" else "ocioso", texto)
        est.registrar("Escritório", texto, "ok" if fase == "concluido" else "alerta")


# --------------------------------------------------------------------------- demonstração


_PRENOMES = ["Ana", "Bruno", "Carla", "Diego", "Elisa", "Fabio", "Gisele", "Hugo", "Ingrid", "Jonas",
             "Karen", "Lucas", "Marta", "Nelson", "Olga", "Paulo", "Rita", "Sergio", "Tania", "Vitor"]
_SOBRENOMES = ["Exemplo", "Ficticio", "Demonstracao", "Simulado", "Teste", "Modelo"]
_CLASSES = [("PROCEDIMENTO DO JUIZADO ESPECIAL CÍVEL", 436, "TRF1", "JUIZADO ESPECIAL FEDERAL CÍVEL"),
            ("PROCEDIMENTO DO JUIZADO ESPECIAL CÍVEL", 436, "TRF5", "35ª VARA FEDERAL - JEF"),
            ("BUSCA E APREENSÃO EM ALIENAÇÃO FIDUCIÁRIA", 81, "TJCE", "3ª VARA CÍVEL"),
            ("PROCEDIMENTO COMUM CÍVEL", 7, "TJPE", "1ª VARA CÍVEL")]


def leads_demo(qtd: int = 40) -> list[ld.Lead]:
    """Nomes fictícios para a simulação."""
    rnd = random.Random(7)  # noqa: S311 - simulação, não é criptografia
    vistos: dict[str, ld.Lead] = {}
    while len(vistos) < qtd:
        nome = f"{rnd.choice(_PRENOMES)} {rnd.choice(_SOBRENOMES)} {rnd.choice(_SOBRENOMES)}"
        vistos.setdefault(ld.normalizar_nome(nome), ld.Lead(nome=nome.upper()))
    return list(vistos.values())


def fetcher_demo(sleep: float, avisar: Callable[[str], None]) -> ld.Fetcher:
    """Imita o DJEN: respostas fictícias, atraso e alguns pedidos de pausa (429)."""
    rnd = random.Random()  # noqa: S311 - simulação

    def buscar(params: dict[str, Any]) -> dict[str, Any]:
        time.sleep(min(sleep, 1.0) * 0.6 + rnd.random() * 0.4)
        if rnd.random() < 0.04:
            avisar("    DJEN pediu pausa (HTTP 429); aguardando 2s (simulação)")
            time.sleep(2)
        nome = params.get("nomeParte") or "PESSOA FICTICIA"
        itens = []
        for i in range(rnd.choice([0, 0, 1, 1, 2, 3])):
            classe, codigo, trib, orgao = rnd.choice(_CLASSES)
            segmento = "4.01" if trib == "TRF1" else "8.06"
            sem_adv = rnd.random() < 0.45
            itens.append({
                "id": f"{nome}-{i}-{rnd.random()}", "siglaTribunal": trib, "nomeClasse": classe,
                "codigoClasse": codigo, "nomeOrgao": orgao, "tipoComunicacao": "Intimação",
                "numeroprocessocommascara": f"{rnd.randint(1000000, 9999999)}-00.2026.{segmento}.0001",
                "data_disponibilizacao": f"2026-{rnd.randint(1, 11):02d}-{rnd.randint(1, 28):02d}",
                "link": "https://comunica.pje.jus.br/",
                "destinatarios": [{"nome": nome if rnd.random() > 0.15 else nome + " JUNIOR",
                                   "polo": rnd.choice("AP")}],
                "destinatarioadvogados": [] if sem_adv else [
                    {"advogado": {"nome": "ADVOGADO FICTICIO", "numero_oab": "0000", "uf_oab": "CE"}}],
            })
        return {"count": len(itens), "items": itens}

    return buscar


# --------------------------------------------------------------------------- andar 2


class Andar2:
    """Segundo andar (Instagram): guarda o expediente atual e abre um novo quando você pede."""

    CONTAGEM = ("posts", "ganchos", "nota_media", "alertas_oab", "comentarios", "leads", "duvidas",
                "aprovados", "rejeitados")

    def __init__(self, pasta: Path = a2.PASTA) -> None:
        self.pasta = pasta
        self.trava = threading.Lock()
        self.expediente: a2.Expediente | None = None
        self.est = self._novo_estado()

    def _novo_estado(self) -> Estado:
        est = Estado("Instagram", lote=0, agentes=a2.AGENTES2)
        est.fase = "pronto"
        est.contagem = dict.fromkeys(self.CONTAGEM, 0)
        temas = self.pasta / "temas.txt"
        comentarios, origem = a2.comentarios_iniciais(self.pasta)
        est.extra = {"pauta": [], "leads": [], "prontos": [], "roteiros": "",
                     "temas": temas.read_text(encoding="utf-8") if temas.exists() else "\n".join(
                         a2.TEMAS[k]["nome"] for k in a2.TEMAS_PADRAO),
                     "comentarios": comentarios, "origem": origem.strip()}
        for ag in est.agentes.values():
            ag.tarefa = "Esperando o expediente"
        return est

    def iniciar(self, temas_txt: str | None, comentarios_txt: str | None) -> bool:
        """Abre um expediente novo; recusa se outro ainda está rodando."""
        with self.trava:
            if self.expediente is not None and self.expediente.is_alive():
                return False
            est = self._novo_estado()
            if temas_txt is not None and temas_txt.strip() != est.extra["temas"].strip():
                self.pasta.mkdir(parents=True, exist_ok=True)
                (self.pasta / "temas.txt").write_text(temas_txt.strip() + "\n", encoding="utf-8")
                est.extra["temas"] = temas_txt
            texto = est.extra["comentarios"] if comentarios_txt is None else comentarios_txt
            origem = f" {est.extra['origem']}" if texto.strip() == est.extra["comentarios"].strip() and texto.strip() \
                else " colados no painel" if texto.strip() else ""
            est.extra["comentarios"] = texto
            self.est = est
            self.expediente = a2.Expediente(est, a2.ler_temas(texto=est.extra["temas"]), a2.ler_comentarios(texto),
                                            self.pasta, origem)
            self.expediente.start()
            return True


# --------------------------------------------------------------------------- servidor


def criar_handler(est: Estado, andar2: Andar2 | None = None) -> type[BaseHTTPRequestHandler]:
    """Handler HTTP que serve o painel e a API JSON dos dois andares."""
    html = (AQUI / "painel.html").read_bytes()
    segundo: Andar2 = andar2 or Andar2()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:  # silencia o log padrão no terminal
            return

        def _json(self, dados: Any, status: int = 200) -> None:
            corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self) -> None:  # noqa: N802 - nome exigido pelo http.server
            if self.path in {"/", "/index.html"}:
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
            elif self.path == "/api/estado":
                self._json(est.foto())
            elif self.path == "/api/andar2/estado":
                self._json(segundo.est.foto())
            elif self.path == "/resultado" and est.saida and Path(est.saida).exists():
                self._arquivo(Path(est.saida))
            elif self.path == "/andar2/planilha" and segundo.est.saida and Path(segundo.est.saida).exists():
                self._arquivo(Path(segundo.est.saida))
            elif self.path == "/andar2/roteiros" and Path(segundo.est.extra.get("roteiros") or "x").is_file():
                self._arquivo(Path(segundo.est.extra["roteiros"]))
            else:
                self._json({"erro": "não encontrado"}, 404)

        def _arquivo(self, caminho: Path) -> None:
            dados = caminho.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{caminho.name}"')
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def do_POST(self) -> None:  # noqa: N802 - nome exigido pelo http.server
            tamanho = int(self.headers.get("Content-Length") or 0)
            try:
                corpo = json.loads(self.rfile.read(tamanho) or b"{}")
            except ValueError:
                self._json({"erro": "JSON inválido"}, 400)
                return
            if self.path == "/api/decisao":
                self._json({"ok": est.responder(int(corpo.get("id", 0)), bool(corpo.get("aprovar")))})
            elif self.path == "/api/andar2/decisao":
                pid, aprovar = int(corpo.get("id", 0)), bool(corpo.get("aprovar"))
                resposta = segundo.est.responder(pid, aprovar, corpo.get("texto"))
                self._json({"ok": resposta})
            elif self.path == "/api/andar2/controle":
                acao, e2 = corpo.get("acao"), segundo.est
                if acao == "iniciar":
                    ok = segundo.iniciar(corpo.get("temas"), corpo.get("comentarios"))
                    self._json({"ok": ok, "erro": None if ok else "o expediente anterior ainda está rodando"})
                    return
                if acao == "parar":
                    e2.parar.set()
                    e2.registrar("Sua mesa", "Parada solicitada: salvando o que já foi aprovado.", "alerta")
                elif acao == "auto":
                    with e2.trava:
                        e2.lote_auto = bool(corpo.get("valor"))
                self._json({"ok": True})
            elif self.path == "/api/controle":
                acao = corpo.get("acao")
                if acao == "pausar":
                    est.pausado.set()
                    est.registrar("Sua mesa", "Expediente pausado.", "alerta")
                elif acao == "retomar":
                    est.pausado.clear()
                    est.registrar("Sua mesa", "Expediente retomado.", "ok")
                elif acao == "parar":
                    est.parar.set()
                    est.pausado.clear()
                    est.registrar("Sua mesa", "Parada solicitada: salvando o que já foi feito.", "alerta")
                elif acao == "lote_auto":
                    with est.trava:
                        est.lote_auto = bool(corpo.get("valor"))
                self._json({"ok": True})
            else:
                self._json({"erro": "não encontrado"}, 404)

    return Handler


def main(argv: list[str] | None = None) -> int:
    """Sobe o painel e a busca."""
    parser = argparse.ArgumentParser(description="Painel visual da busca de leads no DJEN.")
    parser.add_argument("arquivo", type=Path, nargs="?", help="lista de leads (.txt, .csv ou .xlsx)")
    parser.add_argument("--demo", action="store_true", help="simulação com nomes fictícios, sem acessar o DJEN")
    parser.add_argument("--porta", type=int, default=8765)
    parser.add_argument("--tribunais", nargs="*", default=[])
    parser.add_argument("--inicio")
    parser.add_argument("--fim")
    parser.add_argument("--buscar-cpf", action="store_true")
    parser.add_argument("--somente-sem-advogado", action="store_true")
    parser.add_argument("--max-paginas", type=int, default=20)
    parser.add_argument("--pausa", type=float, default=1.0)
    parser.add_argument("--lote", type=int, default=500, help="consultas por lote antes de pedir aprovação")
    parser.add_argument("--nao-abrir", action="store_true", help="não abrir o navegador sozinho")
    parser.add_argument("--andar", type=int, choices=[1, 2], default=1, help="andar que abre primeiro")
    args = parser.parse_args(argv)
    if not args.demo and not args.arquivo and args.andar == 1:
        parser.error("informe o arquivo de leads, use --demo ou abra o --andar 2")

    op = ld.Opcoes(tribunais=[t.upper() for t in args.tribunais] or [None], inicio=args.inicio, fim=args.fim,
                   buscar_cpf=args.buscar_cpf, max_paginas=args.max_paginas,
                   somente_sem_advogado=args.somente_sem_advogado)
    busca: Busca | None
    if args.demo:
        pasta = AQUI
        est = Estado("demonstração (nomes fictícios)", lote=args.lote if args.lote != 500 else 40)
        cache = ld.Cache(pasta / "cache_demo.jsonl")
        cache.dados.clear()
        cache.caminho.write_text("", encoding="utf-8")
        busca = Busca(est, None, op, pasta / "resultado_demo.xlsx", cache, fetcher_demo, leads=leads_demo())
    elif not args.arquivo:
        est = Estado("nenhuma lista", lote=args.lote)
        est.fase = "sem_lista"
        busca = None
    else:
        est = Estado(args.arquivo.name, lote=args.lote)
        cache = ld.Cache(args.arquivo.with_name("cache_djen.jsonl"))
        busca = Busca(est, args.arquivo, op, args.arquivo.with_name("resultado_djen.xlsx"), cache,
                      lambda pausa, avisar: ld.fetcher_http(sleep=pausa, avisar=avisar))
    est.pausa = args.pausa

    url = f"http://127.0.0.1:{args.porta}" + ("/#andar2" if args.andar == 2 else "")
    try:
        servidor = ThreadingHTTPServer(("127.0.0.1", args.porta), criar_handler(est, Andar2()))
    except OSError:
        print(f"O painel já está aberto em outra janela: abrindo {url} no navegador.")
        if not args.nao_abrir:
            webbrowser.open(url)
        return 0
    print(f"Painel aberto em {url}  (Ctrl+C para encerrar)")
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    if busca is not None:
        busca.start()
    if not args.nao_abrir:
        webbrowser.open(url)
    try:
        while True:
            time.sleep(10)
            with est.trava:
                est.ritmo.append(0)
    except KeyboardInterrupt:
        est.parar.set()
        if busca is not None:
            busca.join(timeout=15)
        servidor.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
