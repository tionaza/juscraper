"""Busca no DJEN (Diário de Justiça Eletrônico Nacional) os processos de uma lista de leads.

Entrada: arquivo com um lead por linha (``NOME COMPLETO`` ou ``NOME COMPLETO;CPF``),
em .txt, .csv ou .xlsx. Para cada nome, consulta a API pública de comunicações
processuais do CNJ (``comunicaapi.pje.jus.br``) pelo parâmetro ``nomeParte``,
guarda só as comunicações em que o nome aparece como destinatário (comparação
exata, sem acento e sem diferença de maiúsculas) e monta uma planilha com uma
linha por lead e processo, indicando se há advogado habilitado nas intimações,
se é Juizado Especial Federal (atermação) e se é busca e apreensão.

Uso rápido::

    python leads_djen.py leads.txt
    python leads_djen.py leads.xlsx --tribunais TRF1 TRF5 --inicio 2026-01-01

O progresso fica em ``cache_djen.jsonl``: se o programa parar, rode de novo e ele
continua de onde parou.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BASE_URL = "https://comunicaapi.pje.jus.br/api/v1/comunicacao"
HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-BR,pt;q=0.9",
    "Origin": "https://comunica.pje.jus.br",
    "Referer": "https://comunica.pje.jus.br/",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:139.0) Gecko/20100101 Firefox/139.0",
}
ITENS_POR_PAGINA = 100
CPF_RE = re.compile(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}")
# Códigos TPU/CNJ das classes de busca e apreensão (alienação fiduciária e cautelar).
CLASSES_BUSCA_APREENSAO = {81, 181}
CLASSES_JUIZADO = {436, 14695}
PALAVRAS_CABECALHO = {"NOME", "COMPLETO", "CPF", "LEAD", "LEADS", "CLIENTE", "DO", "DA"}

Fetcher = Callable[[dict[str, Any]], dict[str, Any]]


# --------------------------------------------------------------------------- entrada


@dataclass(frozen=True)
class Lead:
    """Um lead da lista: nome como digitado, nome normalizado e CPF (só dígitos)."""

    nome: str
    cpf: str = ""

    @property
    def chave(self) -> str:
        """Nome normalizado, usado para comparar com os destinatários."""
        return normalizar_nome(self.nome)


def normalizar_nome(nome: str) -> str:
    """Maiúsculas, sem acento, sem pontuação e com espaços simples."""
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    so_letras = re.sub(r"[^A-Za-z ]+", " ", sem_acento)
    return " ".join(so_letras.upper().split())


def formatar_cpf(cpf: str) -> str:
    """Formata 11 dígitos como ``000.000.000-00``; outro tamanho volta só com os dígitos."""
    d = re.sub(r"\D", "", cpf)
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}" if len(d) == 11 else d


def lead_da_linha(linha: str) -> Lead | None:
    """Lê ``NOME`` ou ``NOME;CPF`` (aceita ``;``, ``,``, tab ou ``|``, em qualquer ordem)."""
    linha = linha.strip().strip("﻿")
    if not linha:
        return None
    cpf = ""
    achado = CPF_RE.search(linha)
    if achado:
        cpf = re.sub(r"\D", "", achado.group())
        linha = linha[: achado.start()] + linha[achado.end():]
    nome = " ".join(re.sub(r"[;,\t|]+", " ", linha).split())
    palavras = normalizar_nome(nome).split()
    if len(palavras) < 2 or set(palavras) <= PALAVRAS_CABECALHO:
        return None  # cabeçalho ("NOME;CPF") ou nome incompleto
    return Lead(nome=nome, cpf=cpf)


def ler_leads(caminho: Path) -> list[Lead]:
    """Lê os leads do arquivo, sem repetir o mesmo nome normalizado."""
    if caminho.suffix.lower() in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook  # pylint: disable=import-outside-toplevel

        planilha = load_workbook(caminho, read_only=True).active
        linhas = [
            ";".join(str(c) for c in row if c is not None)
            for row in planilha.iter_rows(values_only=True)
        ]
    else:
        texto = caminho.read_bytes()
        try:
            conteudo = texto.decode("utf-8-sig")
        except UnicodeDecodeError:
            conteudo = texto.decode("cp1252")  # planilhas salvas pelo Excel no Windows
        linhas = conteudo.splitlines()
    vistos: dict[str, Lead] = {}
    for linha in linhas:
        lead = lead_da_linha(linha)
        if lead and lead.chave not in vistos:
            vistos[lead.chave] = lead
    return list(vistos.values())


# --------------------------------------------------------------------------- consulta


def fetcher_http(
    sleep: float = 1.0,
    tentativas: int = 6,
    avisar: Callable[[str], None] = print,
) -> Fetcher:
    """Faz o GET na API do DJEN, com pausa entre chamadas e nova tentativa em 429/5xx.

    ``avisar`` recebe as mensagens de espera (o painel usa para pintar o cubículo).
    """
    import requests  # pylint: disable=import-outside-toplevel

    sessao = requests.Session()
    sessao.headers.update(HEADERS)

    def buscar(params: dict[str, Any]) -> dict[str, Any]:
        espera = max(sleep, 2.0)
        for tentativa in range(1, tentativas + 1):
            time.sleep(sleep)
            try:
                resp = sessao.get(BASE_URL, params=params, timeout=60)
            except requests.RequestException as exc:
                if tentativa == tentativas:
                    raise
                avisar(f"    falha de rede ({exc.__class__.__name__}); tentando de novo em {espera:.0f}s")
            else:
                if resp.status_code == 200:
                    dados: dict[str, Any] = resp.json()
                    return dados
                if resp.status_code not in {429, 500, 502, 503, 504} or tentativa == tentativas:
                    raise RuntimeError(f"DJEN respondeu HTTP {resp.status_code}: {resp.text[:300]}")
                retry_after = resp.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    espera = max(espera, float(retry_after))
                avisar(f"    DJEN pediu pausa (HTTP {resp.status_code}); aguardando {espera:.0f}s")
            time.sleep(espera)
            espera = min(espera * 2, 300)
        raise RuntimeError("número de tentativas esgotado")

    return buscar


def consultar(
    fetch: Fetcher,
    filtros: dict[str, Any],
    max_paginas: int,
) -> list[dict[str, Any]]:
    """Pagina a consulta até acabar o ``count`` ou chegar em ``max_paginas``."""
    itens: list[dict[str, Any]] = []
    for pagina in range(1, max_paginas + 1):
        dados = fetch({**filtros, "pagina": pagina, "itensPorPagina": ITENS_POR_PAGINA})
        lote = dados.get("items") or dados.get("itens") or []
        itens.extend(lote)
        total = int(dados.get("count") or 0)
        if not lote or len(itens) >= total:
            break
    return itens


def filtros_base(tribunal: str | None, inicio: str | None, fim: str | None) -> dict[str, Any]:
    """Filtros comuns a toda consulta: tribunal e intervalo de disponibilização."""
    filtros: dict[str, Any] = {}
    if tribunal:
        filtros["siglaTribunal"] = tribunal
    if inicio:
        filtros["dataDisponibilizacaoInicio"] = inicio
    if fim:
        filtros["dataDisponibilizacaoFim"] = fim
    return filtros


# --------------------------------------------------------------------------- análise


def _advogado(item: dict[str, Any]) -> str:
    adv = item.get("advogado") or {}
    oab = f"OAB {adv.get('numero_oab', '')}/{adv.get('uf_oab', '')}".strip()
    return f"{adv.get('nome', '').strip()} ({oab})"


def eh_busca_apreensao(classe: str, codigo: int | None) -> bool:
    """Classe de busca e apreensão (alienação fiduciária ou cautelar)."""
    return codigo in CLASSES_BUSCA_APREENSAO or "BUSCA E APREENS" in normalizar_nome(classe).replace(
        "APREENSAO", "APREENS"
    )


def eh_juizado_federal(tribunal: str, classe: str, codigo: int | None, orgao: str) -> bool:
    """Processo de TRF em classe ou órgão de Juizado Especial (onde ocorre a atermação)."""
    if not tribunal.upper().startswith("TRF"):
        return False
    texto = normalizar_nome(f"{classe} {orgao}")
    return codigo in CLASSES_JUIZADO or "JUIZADO" in texto or "JEF" in texto.split()


@dataclass
class Processo:
    """Agrega as comunicações de um lead em um processo."""

    lead: Lead
    numero: str
    tribunal: str = ""
    classe: str = ""
    codigo_classe: int | None = None
    orgao: str = ""
    polos: set[str] = field(default_factory=set)
    advogados: set[str] = field(default_factory=set)
    comunicacoes: int = 0
    comunicacoes_sem_advogado: int = 0
    primeira_data: str = ""
    ultima_data: str = ""
    ultimo_link: str = ""
    ultimo_tipo: str = ""
    origem: set[str] = field(default_factory=set)

    def adicionar(self, item: dict[str, Any], polo: str, origem: str) -> None:
        """Soma uma comunicação ao processo."""
        data = str(item.get("data_disponibilizacao") or item.get("datadisponibilizacao") or "")[:10]
        self.tribunal = item.get("siglaTribunal") or self.tribunal
        self.classe = item.get("nomeClasse") or self.classe
        codigo = item.get("codigoClasse")
        self.codigo_classe = int(str(codigo)) if str(codigo or "").isdigit() else self.codigo_classe
        self.orgao = item.get("nomeOrgao") or self.orgao
        if polo:
            self.polos.add(polo)
        self.origem.add(origem)
        advs = {_advogado(a) for a in item.get("destinatarioadvogados") or []}
        self.advogados |= advs
        self.comunicacoes += 1
        self.comunicacoes_sem_advogado += 0 if advs else 1
        if not self.primeira_data or data < self.primeira_data:
            self.primeira_data = data
        if data >= self.ultima_data:
            self.ultima_data = data
            self.ultimo_link = item.get("link") or self.ultimo_link
            self.ultimo_tipo = item.get("tipoComunicacao") or self.ultimo_tipo

    def linha(self) -> dict[str, Any]:
        """Linha da aba Processos."""
        polos = {"A": "ATIVO", "P": "PASSIVO"}
        return {
            "lead_nome": self.lead.nome,
            "lead_cpf": formatar_cpf(self.lead.cpf),
            "processo": self.numero,
            "tribunal": self.tribunal,
            "classe": self.classe,
            "codigo_classe": self.codigo_classe,
            "orgao": self.orgao,
            "polo_do_lead": ", ".join(sorted(polos.get(p, p) for p in self.polos)),
            "sem_advogado": "SIM" if not self.advogados else "NAO",
            "advogados_nas_intimacoes": "; ".join(sorted(self.advogados)),
            "juizado_federal": "SIM" if eh_juizado_federal(
                self.tribunal, self.classe, self.codigo_classe, self.orgao) else "NAO",
            "busca_e_apreensao": "SIM" if eh_busca_apreensao(self.classe, self.codigo_classe) else "NAO",
            "comunicacoes": self.comunicacoes,
            "comunicacoes_sem_advogado": self.comunicacoes_sem_advogado,
            "primeira_comunicacao": self.primeira_data,
            "ultima_comunicacao": self.ultima_data,
            "ultimo_tipo": self.ultimo_tipo,
            "link_ultima_comunicacao": self.ultimo_link,
            "encontrado_por": ", ".join(sorted(self.origem)),
        }


def cpf_no_texto(cpf: str, texto: str) -> bool:
    """Confere se o CPF (com ou sem máscara) aparece no texto da comunicação."""
    if len(cpf) != 11:
        return False
    padrao = rf"(?<!\d){cpf[:3]}\.?{cpf[3:6]}\.?{cpf[6:9]}-?{cpf[9:]}(?!\d)"
    return re.search(padrao, texto) is not None


def _numero(item: dict[str, Any]) -> str:
    return str(item.get("numeroprocessocommascara") or item.get("numero_processo") or "").strip()


def agrupar(
    lead: Lead,
    itens_por_nome: Iterable[dict[str, Any]],
    itens_por_cpf: Iterable[dict[str, Any]] = (),
) -> list[Processo]:
    """Mantém as comunicações em que o lead é destinatário e agrupa por processo.

    Na busca por nome, exige o nome exato entre os destinatários (a API devolve
    também nomes parecidos). Na busca pelo CPF no texto, aceita a comunicação
    mesmo sem o nome na lista de destinatários, já que o CPF identifica a pessoa.
    """
    processos: dict[str, Processo] = {}
    vistos: set[Any] = set()

    def incluir(item: dict[str, Any], polo: str, origem: str) -> None:
        chave_item = item.get("id") or item.get("hash") or json.dumps(item, sort_keys=True, default=str)
        numero = _numero(item)
        if not numero or chave_item in vistos:
            return
        vistos.add(chave_item)
        processos.setdefault(numero, Processo(lead=lead, numero=numero)).adicionar(item, polo, origem)

    for item in itens_por_nome:
        polos = [d.get("polo", "") for d in item.get("destinatarios") or []
                 if normalizar_nome(d.get("nome", "")) == lead.chave]
        if polos:
            incluir(item, polos[0], "nome")
    for item in itens_por_cpf:
        if not cpf_no_texto(lead.cpf, str(item.get("texto") or "")):
            continue  # a busca textual da API é aproximada; confere o CPF de verdade
        polos = [d.get("polo", "") for d in item.get("destinatarios") or []
                 if normalizar_nome(d.get("nome", "")) == lead.chave]
        incluir(item, polos[0] if polos else "", "cpf no texto")
    return sorted(processos.values(), key=lambda p: p.ultima_data, reverse=True)


# --------------------------------------------------------------------------- cache e saída


class Cache:
    """Arquivo JSONL com a resposta bruta de cada consulta já feita."""

    def __init__(self, caminho: Path) -> None:
        self.caminho = caminho
        self.dados: dict[str, list[dict[str, Any]]] = {}
        self.descartadas = 0
        if not caminho.exists():
            return
        # split("\n") e não splitlines(): o texto das intimações pode ter U+2028 e outros
        # separadores que o splitlines() trata como quebra de linha, partindo o registro ao meio.
        for linha in caminho.read_text(encoding="utf-8", errors="replace").split("\n"):
            if not linha.strip():
                continue
            try:
                reg = json.loads(linha)
                self.dados[reg["chave"]] = reg["itens"]
            except (ValueError, KeyError, TypeError):
                # Linha cortada: o programa foi fechado no meio da gravação. A consulta é refeita.
                self.descartadas += 1
        if self.descartadas:
            print(f"Cache: {self.descartadas} consulta(s) incompleta(s) descartada(s); serão refeitas.")
            self._reescrever()

    def _reescrever(self) -> None:
        """Regrava o cache só com as linhas íntegras (arquivo temporário e troca no fim)."""
        temp = self.caminho.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as fh:
            for chave, itens in self.dados.items():
                fh.write(json.dumps({"chave": chave, "itens": itens}, ensure_ascii=False) + "\n")
        temp.replace(self.caminho)

    def obter(self, chave: str) -> list[dict[str, Any]] | None:
        """Itens guardados para a consulta, ou ``None`` se ela ainda não foi feita."""
        return self.dados.get(chave)

    def gravar(self, chave: str, itens: list[dict[str, Any]]) -> None:
        """Guarda a consulta no arquivo na hora, para retomar se o programa parar."""
        self.dados[chave] = itens
        with self.caminho.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"chave": chave, "itens": itens}, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())


CAMPOS_GUARDADOS = (
    "id", "hash", "numeroprocessocommascara", "numero_processo", "siglaTribunal", "nomeClasse",
    "codigoClasse", "nomeOrgao", "data_disponibilizacao", "datadisponibilizacao", "link", "tipoComunicacao",
)


def enxugar(item: dict[str, Any], manter_texto: bool) -> dict[str, Any]:
    """Guarda no cache só os campos usados; o texto da intimação só na busca por CPF."""
    novo = {k: item[k] for k in CAMPOS_GUARDADOS if k in item}
    novo["destinatarios"] = [{"nome": d.get("nome", ""), "polo": d.get("polo", "")}
                             for d in item.get("destinatarios") or []]
    novo["destinatarioadvogados"] = [
        {"advogado": {k: (a.get("advogado") or {}).get(k, "") for k in ("nome", "numero_oab", "uf_oab")}}
        for a in item.get("destinatarioadvogados") or []
    ]
    if manter_texto:
        novo["texto"] = item.get("texto") or ""
    return novo


def salvar(saida: Path, processos: list[dict[str, Any]], resumo: list[dict[str, Any]]) -> list[Path]:
    """Grava .xlsx (abas Processos e Resumo); sem openpyxl, grava dois .csv."""
    try:
        from openpyxl import Workbook  # pylint: disable=import-outside-toplevel
        from openpyxl.utils import get_column_letter  # pylint: disable=import-outside-toplevel
    except ImportError:
        caminhos = []
        for nome, linhas in (("processos", processos), ("resumo", resumo)):
            caminho = saida.with_name(f"{saida.stem}_{nome}.csv")
            _salvar_csv(caminho, linhas)
            caminhos.append(caminho)
        return caminhos
    wb = Workbook()
    for indice, (titulo, linhas) in enumerate((("Processos", processos), ("Resumo por lead", resumo))):
        ws = wb.active if indice == 0 else wb.create_sheet()
        ws.title = titulo
        if not linhas:
            ws.append(["sem resultados"])
            continue
        colunas = list(linhas[0])
        ws.append(colunas)
        for linha in linhas:
            ws.append([linha.get(c) for c in colunas])
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for i, coluna in enumerate(colunas, start=1):
            largura = max(len(str(coluna)), *(len(str(lin.get(coluna) or "")) for lin in linhas[:200]))
            ws.column_dimensions[get_column_letter(i)].width = min(largura + 2, 60)
    caminho = saida.with_suffix(".xlsx")
    wb.save(caminho)
    return [caminho]


def _salvar_csv(caminho: Path, linhas: list[dict[str, Any]]) -> None:
    with caminho.open("w", encoding="utf-8-sig", newline="") as fh:
        if not linhas:
            return
        escritor = csv.DictWriter(fh, fieldnames=list(linhas[0]), delimiter=";")
        escritor.writeheader()
        escritor.writerows(linhas)


# --------------------------------------------------------------------------- orquestração


@dataclass
class Opcoes:
    """Filtros e limites escolhidos na linha de comando."""

    tribunais: list[str | None]
    inicio: str | None = None
    fim: str | None = None
    buscar_cpf: bool = False
    max_paginas: int = 20
    somente_sem_advogado: bool = False


def buscar_consulta(fetch: Fetcher, cache: Cache, campo: str, valor: str, op: Opcoes) -> list[dict[str, Any]]:
    itens: list[dict[str, Any]] = []
    for tribunal in op.tribunais:
        filtros = {campo: valor, **filtros_base(tribunal, op.inicio, op.fim)}
        chave = json.dumps(filtros, sort_keys=True, ensure_ascii=False)
        guardado = cache.obter(chave)
        if guardado is None:
            guardado = [enxugar(i, campo == "texto") for i in consultar(fetch, filtros, op.max_paginas)]
            cache.gravar(chave, guardado)
        itens.extend(guardado)
    return itens


def processar(leads: list[Lead], fetch: Fetcher, cache: Cache, op: Opcoes) -> tuple[list[dict], list[dict]]:
    """Consulta cada lead e devolve (linhas de processos, linhas de resumo)."""
    linhas: list[dict[str, Any]] = []
    resumo: list[dict[str, Any]] = []
    for n, lead in enumerate(leads, start=1):
        print(f"[{n}/{len(leads)}] {lead.nome}")
        try:
            por_nome = buscar_consulta(fetch, cache, "nomeParte", lead.nome, op)
            por_cpf = (
                buscar_consulta(fetch, cache, "texto", formatar_cpf(lead.cpf), op)
                if op.buscar_cpf and len(lead.cpf) == 11 else []
            )
        except Exception as exc:  # noqa: BLE001 - um lead com erro não deve parar a lista inteira
            print(f"    ERRO: {exc}")
            resumo.append(resumo_do_lead(lead, [], f"ERRO: {exc}"))
            continue
        processos = [p.linha() for p in agrupar(lead, por_nome, por_cpf)]
        if op.somente_sem_advogado:
            processos = [p for p in processos if p["sem_advogado"] == "SIM"]
        linhas.extend(processos)
        resumo.append(resumo_do_lead(lead, processos, "ENCONTRADO" if processos else "SEM RESULTADO"))
        print(f"    {len(processos)} processo(s)")
    return linhas, resumo


def resumo_do_lead(lead: Lead, processos: list[dict[str, Any]], status: str) -> dict[str, Any]:
    return {
        "lead_nome": lead.nome,
        "lead_cpf": formatar_cpf(lead.cpf),
        "status": status,
        "processos": len(processos),
        "sem_advogado": sum(p["sem_advogado"] == "SIM" for p in processos),
        "juizado_federal": sum(p["juizado_federal"] == "SIM" for p in processos),
        "busca_e_apreensao": sum(p["busca_e_apreensao"] == "SIM" for p in processos),
        "lista_processos": ", ".join(p["processo"] for p in processos),
    }


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada da linha de comando."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("arquivo", type=Path, help="lista de leads (.txt, .csv ou .xlsx), um por linha")
    parser.add_argument("-o", "--saida", type=Path, default=None, help="arquivo de saída (padrão: resultado_djen.xlsx)")
    parser.add_argument("--tribunais", nargs="*", default=[], help="siglas, ex.: TRF1 TRF5 TJCE (padrão: todos)")
    parser.add_argument("--inicio", help="data inicial de disponibilização, AAAA-MM-DD")
    parser.add_argument("--fim", help="data final de disponibilização, AAAA-MM-DD")
    parser.add_argument("--buscar-cpf", action="store_true", help="também procura o CPF no texto das comunicações")
    parser.add_argument("--somente-sem-advogado", action="store_true", help="só lista processos sem advogado")
    parser.add_argument("--max-paginas", type=int, default=20, help="páginas de 100 por consulta (padrão 20)")
    parser.add_argument("--pausa", type=float, default=1.0, help="segundos entre consultas (padrão 1)")
    args = parser.parse_args(argv)

    leads = ler_leads(args.arquivo)
    if not leads:
        print("Nenhum lead válido no arquivo (é preciso nome e sobrenome em cada linha).")
        return 1
    saida = args.saida or args.arquivo.with_name("resultado_djen.xlsx")
    cache = Cache(args.arquivo.with_name("cache_djen.jsonl"))
    op = Opcoes(
        tribunais=[t.upper() for t in args.tribunais] or [None],
        inicio=args.inicio, fim=args.fim, buscar_cpf=args.buscar_cpf,
        max_paginas=args.max_paginas, somente_sem_advogado=args.somente_sem_advogado,
    )
    print(f"{len(leads)} lead(s) lidos de {args.arquivo.name}")
    linhas, resumo = processar(leads, fetcher_http(sleep=args.pausa), cache, op)
    for caminho in salvar(saida, linhas, resumo):
        print(f"Resultado salvo em {caminho}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
