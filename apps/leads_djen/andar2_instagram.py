"""Segundo andar do escritório: captação de leads pelo Instagram, sem robô no Instagram.

O andar não entra no Instagram, não faz login, não lê o feed e não publica nem
envia nada. Ele escreve e organiza; quem publica e responde é você, copiando o
que aprovou na sua mesa. É o mesmo princípio do pacote ``instagram-agent-skill``
("nada é postado até você dizer sim") e o que mantém o perfil longe dos termos
de uso que proíbem automação e coleta de dados.

Funcionários (cada um adapta uma skill do pacote, em português):

* Pauteira (``ig-plan``): monta a pauta da semana a partir de ``instagram/temas.txt``.
* Roteirista (``ig-reel``): escreve ganchos por fórmula, dá nota e monta o roteiro com tempos.
* Legendista (``ig-caption``): escreve a legenda e passa o ``caption.analyse`` original.
* Revisora OAB (``ig-human``): limpa travessões e invisíveis e confere o texto contra
  o Provimento 205/2021 (publicidade) e a LGPD.
* Triagem de Comentários (``ig-reply``): separa palavra-chave, lead, dúvida, apoio e ruído.
* Atendente de DM (``ig-dm``): rascunha respostas só para quem escreveu primeiro.
* Arquivista: grava ``instagram/leads_instagram.xlsx`` e ``instagram/conteudo_semana.md``.

Os comentários entram por ``instagram/comentarios.txt`` ou colados no painel, um por
linha: ``@usuario: comentário``.
"""
from __future__ import annotations

import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ig_skills import caption as ig_caption
from ig_skills import detect as ig_detect
from ig_skills import humanize as ig_humanize

AQUI = Path(__file__).resolve().parent
PASTA = AQUI / "instagram"

AGENTES2 = [
    ("pauteira", "Pauteira", "Monta a pauta da semana (ig-plan)"),
    ("roteirista", "Roteirista", "Ganchos e roteiro de Reel (ig-reel)"),
    ("legendista", "Legendista", "Legenda, hashtags e janela de 125 caracteres (ig-caption)"),
    ("revisora", "Revisora OAB", "Provimento 205/2021, LGPD e humanizador (ig-human)"),
    ("triagem_ig", "Triagem", "Separa leads, dúvidas e ruído nos comentários (ig-reply)"),
    ("atendente", "Atendente de DM", "Rascunha respostas, nunca envia (ig-dm)"),
    ("arquivista_ig", "Arquivista", "Grava a planilha de leads e os roteiros"),
]

PALAVRAS_POR_MINUTO = 150  # fala em português, ritmo de Reel
JANELA_GANCHO = 3.0
BEAT_MAXIMO = 4.0
AVISO_INFORMATIVO = "Conteúdo informativo. Cada caso precisa de análise individual."

# --------------------------------------------------------------------------- temas

TEMAS: dict[str, dict[str, Any]] = {
    "atermacao": {
        "curto": "atermação no Juizado Federal",
        "nome": "Atermação no Juizado Especial Federal",
        "area": "JEF",
        "gatilhos": ["atermação", "atermacao", "juizado", "jef", "sem advogado"],
        "publico": "Quem tem causa contra o INSS ou outro órgão federal",
        "verdade": "dá para entrar com ação no Juizado Federal sem advogado, pela atermação",
        "erro_nao": "Não deixe de procurar o Juizado Federal por achar que o processo é caro",
        "correto": "No primeiro grau do Juizado Federal não há custas, e o pedido pode ser feito na atermação",
        "mito": "de advogado para abrir uma ação de até 60 salários mínimos no Juizado Federal",
        "numero": "60 salários mínimos é o limite das causas no Juizado Especial Federal",
        "pergunta": "Posso entrar no Juizado Federal sem advogado?",
        "prazo": "Saiu sentença contra você no Juizado Federal? O recurso tem prazo de 10 dias úteis",
        "consequencia": "a decisão fica definitiva",
        "tela": "60 SALÁRIOS SEM ADVOGADO",
        "passos": ["Leve documento com foto, CPF, comprovante de residência e a decisão do INSS",
                   "No setor de atermação, o servidor escreve o pedido junto com você",
                   "Para recorrer da sentença, aí sim é preciso advogado"],
        "documentos": ["Documento com foto e CPF", "Comprovante de residência recente",
                       "Carta de indeferimento do INSS ou número do protocolo",
                       "Laudos e exames, se o pedido for por doença", "Número do processo, se já tiver um"],
        "resposta": ("no Juizado Federal, causas de até 60 salários mínimos podem ser abertas sem advogado, "
                     "pela atermação. Para recorrer da sentença é preciso advogado"),
        "palavra": "JUIZADO",
        "hashtags": ["#juizadoespecialfederal", "#inss", "#direitoprevidenciario"],
        "termos": ["Juizado Federal", "atermação", "INSS"],
        "lei": "Lei 10.259/2001 (arts. 3º e 10) e Lei 9.099/1995 (art. 41, § 2º)",
    },
    "inss_negado": {
        "curto": "benefício negado pelo INSS",
        "nome": "Benefício do INSS negado",
        "area": "PREVIDENCIARIO",
        "gatilhos": ["inss", "negad", "negaram", "indeferid", "benefício", "beneficio", "auxílio", "auxilio",
                     "perícia", "pericia", "cortaram", "cortou"],
        "publico": "Quem teve um benefício negado pelo INSS",
        "verdade": "a carta de indeferimento do INSS não é a palavra final",
        "erro_nao": "Não jogue fora a carta de indeferimento do INSS",
        "correto": "Ela mostra o motivo da negativa e prova que você já pediu",
        "mito": "começar tudo do zero quando o INSS nega o benefício",
        "numero": "30 dias é o prazo para recorrer de uma negativa do INSS",
        "pergunta": "O INSS negou meu benefício, e agora?",
        "prazo": "O INSS negou seu benefício? Você tem 30 dias para o recurso administrativo",
        "consequencia": "ainda dá para ir à Justiça, mas o caminho muda",
        "tela": "30 DIAS PARA RECORRER",
        "passos": ["Leia o motivo da negativa na carta ou no Meu INSS",
                   "Junte o que faltou: laudos, carteira de trabalho, extrato do CNIS",
                   "Escolha entre o recurso no próprio INSS e a ação no Juizado Federal"],
        "documentos": ["Carta de indeferimento ou print do Meu INSS", "Extrato do CNIS", "Carteiras de trabalho",
                       "Laudos, exames e receitas, se for por doença", "Documento com foto e CPF"],
        "resposta": ("a negativa do INSS não é o fim: dá para recorrer no próprio INSS em 30 dias "
                     "ou pedir no Juizado Federal"),
        "palavra": "INSS",
        "hashtags": ["#inss", "#beneficionegado", "#direitoprevidenciario"],
        "termos": ["INSS", "negativa", "recurso"],
        "lei": "Lei 8.213/1991; Decreto 3.048/1999 (art. 305, prazo de 30 dias); STF, Tema 350",
    },
    "bpc": {
        "curto": "o BPC/LOAS",
        "nome": "BPC/LOAS",
        "area": "PREVIDENCIARIO",
        "gatilhos": ["bpc", "loas", "cadúnico", "cadunico", "deficiência", "deficiencia", "idoso"],
        "publico": "Idosos com 65 anos ou mais e pessoas com deficiência de baixa renda",
        "verdade": "o BPC/LOAS não exige que a pessoa tenha contribuído para o INSS",
        "erro_nao": "Não peça o BPC sem atualizar o CadÚnico",
        "correto": "Cadastro desatualizado leva a pedido negado",
        "mito": "ter contribuído para o INSS para receber o BPC/LOAS",
        "numero": "1/4 do salário mínimo por pessoa é a renda de referência do BPC/LOAS",
        "pergunta": "Quem nunca pagou INSS tem direito ao BPC?",
        "prazo": "O CadÚnico precisa ter sido atualizado nos últimos 2 anos para pedir o BPC",
        "consequencia": "o pedido costuma ser negado",
        "tela": "BPC SEM CONTRIBUIR",
        "passos": ["Atualize o CadÚnico no CRAS da sua cidade",
                   "Faça o pedido pelo Meu INSS ou pelo telefone 135",
                   "Se for por deficiência, separe laudos que mostrem as limitações do dia a dia"],
        "documentos": ["Documento com foto e CPF de todos da casa", "Comprovante do CadÚnico atualizado",
                       "Comprovante de residência", "Laudos médicos, se for por deficiência"],
        "resposta": ("o BPC/LOAS é para idosos a partir de 65 anos ou pessoas com deficiência de baixa renda, "
                     "e não exige contribuição ao INSS"),
        "palavra": "BPC",
        "hashtags": ["#bpc", "#loas", "#inss"],
        "termos": ["BPC", "CadÚnico", "Meu INSS"],
        "lei": "Lei 8.742/1993 (LOAS), art. 20",
    },
    "rural": {
        "curto": "aposentadoria rural",
        "nome": "Aposentadoria rural",
        "area": "PREVIDENCIARIO",
        "gatilhos": ["rural", "roça", "roca", "lavoura", "sítio", "sitio", "agricultor", "lavrador"],
        "publico": "Quem trabalhou na roça",
        "verdade": "dá para provar o trabalho na roça mesmo sem carteira assinada",
        "erro_nao": "Não ache que sem carteira assinada não existe aposentadoria rural",
        "correto": "Notas de venda da produção e declaração do sindicato servem de início de prova",
        "mito": "de carteira assinada para se aposentar como trabalhador rural",
        "numero": "15 anos de roça e 60 anos de idade para o homem, 55 para a mulher",
        "pergunta": "Trabalhei na roça sem registro, posso me aposentar?",
        "prazo": "",
        "consequencia": "",
        "tela": "ROÇA SEM CARTEIRA",
        "passos": ["Junte documentos antigos que mostrem a vida na roça",
                   "Peça a aposentadoria pelo Meu INSS",
                   "Testemunhas ajudam a confirmar o que os papéis mostram"],
        "documentos": ["Documento com foto e CPF", "Notas de venda da produção ou contrato de arrendamento",
                       "Certidão de casamento ou de nascimento dos filhos com a profissão de lavrador",
                       "Declaração do sindicato rural", "Ficha do posto de saúde ou da escola na zona rural"],
        "resposta": ("a aposentadoria rural pede 15 anos de trabalho no campo e 60 anos de idade para o homem "
                     "ou 55 para a mulher, e o trabalho pode ser provado sem carteira assinada"),
        "palavra": "ROÇA",
        "hashtags": ["#aposentadoriarural", "#inss", "#trabalhadorrural"],
        "termos": ["roça", "Meu INSS", "aposentadoria"],
        "lei": "Lei 8.213/1991, arts. 39, 48 e 55, § 3º",
    },
    "busca": {
        "curto": "busca e apreensão de carro",
        "nome": "Busca e apreensão de veículo",
        "area": "BUSCA_APREENSAO",
        "gatilhos": ["busca e apreensão", "busca e apreensao", "apreens", "carro", "moto", "veículo", "veiculo",
                     "financiamento", "financiado", "parcela", "prestação", "prestacao", "guincho", "banco"],
        "publico": "Quem está com parcelas do financiamento do carro ou da moto atrasadas",
        "verdade": "depois que o carro é apreendido, a lei dá 5 dias para pagar a dívida pendente e reaver o veículo",
        "erro_nao": "Não esconda o carro quando chegar a busca e apreensão",
        "correto": "Isso só piora a situação. Entenda o prazo e a sua defesa",
        "mito": "esperar o guincho chegar para entender o seu contrato",
        "numero": "5 dias é o prazo para pagar a dívida depois da apreensão do veículo",
        "pergunta": "Atrasei as parcelas do carro, o banco pode tomar?",
        "prazo": "Seu carro foi apreendido? Você tem 5 dias para pagar a dívida e 15 dias para se defender",
        "consequencia": "o banco pode vender o veículo",
        "tela": "5 DIAS PARA O CARRO",
        "passos": ["Confira se você recebeu a notificação de atraso",
                   "Conte os 5 dias a partir da apreensão do veículo",
                   "A defesa tem 15 dias, também contados da apreensão"],
        "documentos": ["Contrato do financiamento", "Comprovantes das parcelas pagas",
                       "Notificação de atraso que você recebeu (carta ou e-mail)",
                       "Mandado ou documento da apreensão, se já aconteceu", "Documento com foto e CPF"],
        "resposta": ("na busca e apreensão de veículo financiado, depois da apreensão há 5 dias para pagar "
                     "a dívida pendente e 15 dias para apresentar defesa"),
        "palavra": "CARRO",
        "hashtags": ["#buscaeapreensao", "#financiamento", "#direitodoconsumidor"],
        "termos": ["apreensão", "veículo", "defesa"],
        "lei": "Decreto-Lei 911/1969, art. 3º, §§ 1º a 3º; STJ, Tema 722",
    },
}

TEMAS_PADRAO = ["atermacao", "inss_negado", "busca", "bpc", "rural"]

# Fórmulas do hooks.json (ig-reel) que funcionam com conteúdo jurídico informativo.
FORMULAS: list[tuple[int, str, str]] = [
    (3, "Ninguém te conta", "Ninguém te conta que {verdade}."),
    (2, "Ordem negativa", "{erro_nao}. {correto}."),
    (20, "Permissão", "Você não precisa {mito}."),
    (23, "O número", "{numero}."),
    (16, "A pergunta literal", "\"{pergunta}\" Recebo essa pergunta toda semana."),
    (19, "O prazo", "{prazo}. Depois disso, {consequencia}."),
    (14, "O chamado", "{publico}, este vídeo é para você."),
    (11, "Lista com favorito", "3 coisas sobre {curto}. A número 2 quase ninguém sabe."),
]

SEMANA = [("Segunda", "Reel"), ("Terça", "Carrossel"), ("Quarta", "Stories"), ("Quinta", "Reel"),
          ("Sexta", "Carrossel")]


def normalizar(texto: str) -> str:
    """Minúsculas sem acento, para comparar."""
    base = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in base if not unicodedata.combining(c))


def tema_generico(nome: str) -> dict[str, Any]:
    """Tema digitado pelo usuário sem base pronta: só fórmulas que não dependem de fatos."""
    slug = re.sub(r"[^a-z0-9]+", "", normalizar(nome))[:30] or "tema"
    return {
        "nome": nome, "curto": nome.lower(), "area": "OUTRO", "gatilhos": [normalizar(nome)], "generico": True,
        "publico": f"Quem tem dúvida sobre {nome.lower()}",
        "verdade": f"{nome.lower()} tem prazos que pouca gente conhece",
        "erro_nao": "", "correto": "", "mito": "", "numero": "", "pergunta": f"Como funciona {nome.lower()}?",
        "prazo": "", "consequencia": "", "tela": nome.upper()[:28],
        "passos": ["Separe os documentos do caso", "Anote as datas importantes", "Procure orientação antes do prazo"],
        "documentos": ["Documento com foto e CPF", "Documentos e datas do caso"],
        "resposta": f"sobre {nome.lower()}, cada caso depende dos documentos e das datas",
        "palavra": slug.upper()[:12], "hashtags": [f"#{slug}"], "termos": [nome], "lei": "(revise a base legal)",
    }


def ler_temas(caminho: Path | None = None, texto: str | None = None) -> list[dict[str, Any]]:
    """Lê os temas (um por linha). Reconhece os temas prontos pelo nome ou por palavra-chave."""
    if texto is None:
        caminho = caminho or PASTA / "temas.txt"
        texto = caminho.read_text(encoding="utf-8") if caminho.exists() else ""
    linhas = [ln.strip() for ln in texto.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not linhas:
        return [dict(TEMAS[k], chave=k) for k in TEMAS_PADRAO]
    temas: list[dict[str, Any]] = []
    for linha in linhas:
        n = normalizar(linha)
        chave = next((k for k, t in TEMAS.items() if k == n or normalizar(t["nome"]) == n), None)
        if chave is None:
            chave = next((k for k, t in TEMAS.items() if any(normalizar(g) in n for g in t["gatilhos"])), None)
        tema = dict(TEMAS[chave], chave=chave) if chave else dict(tema_generico(linha), chave="generico")
        if all(t["nome"] != tema["nome"] for t in temas):
            temas.append(tema)
    return temas


# --------------------------------------------------------------------------- ganchos

_PALAVRA = re.compile(r"[\wÀ-ÿ/%$]+", re.UNICODE)
_NUMEROS_FALADOS = {"dois", "duas", "tres", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "quinze",
                    "vinte", "trinta", "sessenta", "cem", "mil", "metade", "dobro"}
_TENSAO = {"nao", "nunca", "erro", "errado", "perde", "perder", "perdeu", "negado", "negou", "negativa", "prazo",
           "cuidado", "ninguem", "so", "sem", "antes", "depois", "ate", "ainda", "pode", "precisa", "definitiva",
           "apreendido", "atrasadas", "esconda", "jogue", "fim", "final", "quase"}
_ABERTURAS_FRACAS = ["ola", "oi ", "gente", "pessoal", "hoje", "bom dia", "boa tarde", "boa noite", "neste video",
                     "nesse video", "vou te mostrar", "vou mostrar", "entao", "bem,", "e ai", "fala galera",
                     "voce sabia", "sabia que"]
_ELIMINATORIOS = [
    (re.compile(r"(?i)^\s*(?:para de rolar|pare de rolar|nao role)"), "Pede atenção em vez de ganhar atenção."),
    (re.compile(r"(?i)^\s*(?:ol[aá]|oi|bom dia|boa tarde|boa noite|fala)\b"), "Começa com cumprimento."),
    (re.compile(r"(?i)\b(?:neste|nesse) v[ií]deo\b|\bvou (?:te )?mostrar\b"), "Preâmbulo de vídeo."),
    (re.compile(r"#\w+"), "Hashtag no gancho."),
    (re.compile(r"[\U0001F300-\U0001FAFF☀-➿]"), "Emoji no gancho."),
]


def palavras(texto: str) -> list[str]:
    """Palavras faladas (números contam como uma)."""
    return _PALAVRA.findall(texto)


def nota_gancho(texto: str) -> dict[str, Any]:
    """Nota de 0 a 100 com as cinco checagens e a conta do ``hookscore.py``, adaptadas ao português."""
    ws = palavras(texto)
    norm = [normalizar(w) for w in ws]
    n = len(ws)
    tamanho = 100.0 if 5 <= n <= 12 else max(0.0, 100 - (5 - n) * 20 if n < 5 else 100 - (n - 12) * 11)
    if len(texto.strip()) > 60:
        tamanho = max(0.0, tamanho - 12)
    concretos = sum(1 for w in ws if re.search(r"\d", w)) + sum(1 for w in norm if w in _NUMEROS_FALADOS) \
        + len({w for i, w in enumerate(ws) if i and len(w) >= 3 and (w.isupper() or w[0].isupper())})
    especificidade = 15.0 if concretos == 0 else min(100.0, 45 + concretos * 30)
    marcas = {w for w in norm if w in _TENSAO}
    tensao = {0: 20.0, 1: 70.0}.get(len(marcas), 100.0)
    inicio = normalizar(texto.strip())
    fraca = any(inicio.startswith(a) for a in _ABERTURAS_FRACAS)
    carga = next((i for i, w in enumerate(norm) if w in _TENSAO or re.search(r"\d", w) or w in _NUMEROS_FALADOS), None)
    frente = (30.0 if carga is None else 100.0 if carga <= 3 else 70.0 if carga <= 6 else 40.0) - (30 if fraca else 0)
    if re.search(r"(?i)\b(voc[eê]|seu|sua|seus|suas|te)\b", texto):
        endereco = 100.0
    elif norm and norm[0] in {"nao", "nunca", "pare", "confira", "guarde", "junte", "leve"}:
        endereco = 90.0
    elif re.search(r"(?i)\b(eu|meu|minha|recebo|n[oó]s)\b", texto):
        endereco = 70.0
    else:
        endereco = 35.0
    checagens = {"TAMANHO": tamanho, "ESPECIFICIDADE": especificidade, "TENSÃO": tensao,
                 "ABERTURA": max(0.0, frente), "ENDEREÇAMENTO": endereco}
    eliminatorios = [motivo for rx, motivo in _ELIMINATORIOS if rx.search(texto)]
    valores = list(checagens.values())
    total = max(0.0, min(100.0, sum(valores) / len(valores) * 0.6 + min(valores) * 0.4 - len(eliminatorios) * 15))
    veredito = "FORTE" if total >= 70 and min(valores) >= 55 and not eliminatorios else "OK" if total >= 50 \
        else "FRACO"
    return {"nota": round(total, 1), "veredito": veredito, "checagens": checagens,
            "eliminatorios": eliminatorios, "mais_fraca": min(checagens, key=lambda k: checagens[k])}


def ganchos(tema: dict[str, Any]) -> list[dict[str, Any]]:
    """Todos os ganchos possíveis para o tema, do melhor para o pior."""
    saida = []
    for fid, nome, modelo in FORMULAS:
        campos = re.findall(r"{(\w+)}", modelo)
        if any(not tema.get(c) for c in campos):
            continue
        texto = modelo.format(**{c: tema[c] for c in campos})
        texto = re.sub(r"\.\.", ".", texto[0].upper() + texto[1:])
        saida.append({"formula": fid, "nome_formula": nome, "texto": texto, **nota_gancho(texto)})
    return sorted(saida, key=lambda g: -g["nota"])


def roteiro(gancho: str, tema: dict[str, Any], alvo: float = 30.0) -> dict[str, Any]:
    """Roteiro em batidas, com tempo estimado por linha (a lógica do ``beats.py``)."""
    pps = PALAVRAS_POR_MINUTO / 60
    brutas = [*re.split(r"(?<=[.?!])\s+|(?<=[.?!]\")\s+", gancho),
              *(f"{i}. {p}." for i, p in enumerate(tema["passos"], start=1)),
              "Confira a regra do seu caso." if tema.get("generico") else "Isso está na lei.",
              f"Comente {tema['palavra']} que eu te mando a lista de documentos por escrito."]
    falas: list[str] = []
    for fala in (f.strip() for f in brutas if f.strip()):
        if len(palavras(fala)) / pps <= BEAT_MAXIMO:
            falas.append(fala)
            continue
        atual = ""  # fala longa: quebra na vírgula, juntando pedaços até o limite de uma batida
        for parte in re.split(r"(?<=[,:])\s+", fala):
            junto = f"{atual} {parte}".strip()
            if atual and len(palavras(junto)) / pps > BEAT_MAXIMO:
                falas.append(atual)
                atual = parte
            else:
                atual = junto
        falas.append(atual)
    batidas: list[dict[str, Any]] = []
    notas: list[str] = []
    relogio = 0.0
    for i, fala in enumerate(falas, start=1):
        dur = len(palavras(fala)) / pps
        rotulo = "GANCHO" if relogio < JANELA_GANCHO else "CTA" if i == len(falas) else ""
        batidas.append({"n": i, "inicio": round(relogio, 1), "duracao": round(dur, 1), "rotulo": rotulo, "fala": fala})
        relogio += dur
    gancho_dur = float(batidas[0]["duracao"])
    if gancho_dur > JANELA_GANCHO:
        notas.append(f"O gancho leva {gancho_dur:.1f}s; corte para no máximo "
                     f"{int(JANELA_GANCHO * pps)} palavras ou mostre o texto na tela desde o primeiro quadro.")
    longas = [b["n"] for b in batidas if float(b["duracao"]) > BEAT_MAXIMO]
    if longas:
        notas.append(f"Batida(s) {', '.join(map(str, longas))} passam de {BEAT_MAXIMO:.0f}s: troque o que está "
                     "na tela no meio delas.")
    if abs(relogio - alvo) > alvo * 0.25:
        notas.append(f"Duração estimada {relogio:.0f}s contra {alvo:.0f}s de alvo.")
    return {"batidas": batidas, "total": round(relogio, 1), "notas": notas}


# --------------------------------------------------------------------------- legenda

_PEDIDOS = [
    (re.compile(r"(?i)\bcomente\b"), "comentar palavra-chave"),
    (re.compile(r"(?i)\bsalve\b"), "salvar"),
    (re.compile(r"(?i)\bcompartilhe\b|\bmande para\b|\benvie para\b"), "compartilhar"),
    (re.compile(r"(?i)\bsiga\b"), "seguir"),
    (re.compile(r"(?i)\blink na bio\b"), "link na bio"),
    (re.compile(r"(?i)\bme chama\b|\bchama no direct\b|\bmande (?:uma )?mensagem\b"), "chamar no direct"),
]
_CHECAGENS_PT = {"LENGTH": "TAMANHO", "FIRST LINE": "1ª LINHA", "HOOK IS CONCRETE": "GANCHO CONCRETO",
                 "HASHTAGS": "HASHTAGS", "TAG PLACEMENT": "LUGAR DAS TAGS", "LINKS": "LINKS",
                 "ONE ASK": "UMA CHAMADA", "EMOJI": "EMOJI", "SEARCH TERMS": "TERMOS DE BUSCA"}


def legenda(gancho: str, tema: dict[str, Any], formato: str) -> str:
    """Legenda: gancho na primeira linha, passos, aviso, uma chamada e até 3 hashtags."""
    passos = "\n".join(f"{i}. {p}." for i, p in enumerate(tema["passos"], start=1))
    chamada = (f"Comente {tema['palavra']} que eu te mando a lista de documentos por escrito."
               if formato != "Stories" else "Responda a caixinha com a sua dúvida.")
    return f"{gancho}\n\n{passos}\n\n{AVISO_INFORMATIVO}\n\n{chamada}\n\n{' '.join(tema['hashtags'][:3])}"


def conferir_legenda(texto: str, termos: list[str]) -> dict[str, Any]:
    """Roda o ``caption.analyse`` original e troca a checagem de chamada (feita em inglês) pela versão em português."""
    a: dict[str, Any] = ig_caption.analyse(texto, keywords=termos)
    pedidos = [nome for rx, nome in _PEDIDOS if rx.search(texto)]
    baixo = texto.lower()
    faltam = [t for t in termos if t.lower() not in baixo]
    detalhes = {
        "LENGTH": f"{a['characters']} de {a['limit']} caracteres",
        "FIRST LINE": f"1ª linha com {a['first_line_chars']} caracteres (o feed corta em {a['truncate_at']})",
        "HOOK IS CONCRETE": "número ou nome próprio antes do \"... mais\"",
        "HASHTAGS": f"{len(a['hashtags'])} hashtag(s), limite de {ig_caption.HASHTAG_LIMIT}",
        "TAG PLACEMENT": "hashtags fora da parte visível",
        "LINKS": f"{len(a['links'])} link(s) na legenda; link em legenda não é clicável",
        "EMOJI": f"{a['emoji']} emoji",
        "SEARCH TERMS": (f"{len(termos) - len(faltam)}/{len(termos)} termos de busca"
                         + (f"; faltam: {', '.join(faltam)}" if faltam else "")),
    }
    for c in a["checks"]:
        if c["check"] == "ONE ASK":
            c["status"] = "PASS" if len(pedidos) == 1 else "WARN"
            c["detail"] = (f"uma chamada: {pedidos[0]}" if len(pedidos) == 1
                           else "sem chamada" if not pedidos else f"{len(pedidos)} chamadas: {', '.join(pedidos)}")
        else:
            c["detail"] = detalhes.get(c["check"], c["detail"])
        c["checagem"] = _CHECAGENS_PT.get(c["check"], c["check"])
    falhas = sum(c["status"] == "FAIL" for c in a["checks"])
    avisos = sum(c["status"] == "WARN" for c in a["checks"])
    a["veredito"] = "CORRIGIR" if falhas else "REVISAR" if avisos else "PRONTA"
    return a


# --------------------------------------------------------------------------- revisão OAB / LGPD

_REGRAS_OAB: list[tuple[re.Pattern[str], str, str]] = [
    # (padrão, gravidade, motivo)
    (re.compile(r"(?i)\bgarant\w*|\b100\s?%|\bcom certeza (?:vai|voc[eê])|\bcausa ganha|\bvit[oó]ria certa|"
                r"\bganh(?:e|ar|a) (?:a causa|o processo|na justi[cç]a)"),
     "bloqueio", "Promessa de resultado (Provimento 205/2021 e Código de Ética)."),
    (re.compile(r"(?i)\bgr[aá]tis\b|\bgratuit\w*|\bsem custo\b|\bdesconto\w*|\bpromo[cç][aã]o\b|\bhonor[aá]rios?\b|"
                r"\bparcel\w* (?:os|seus) honor|\bconsulta (?:free|gr[aá]tis)"),
     "bloqueio", "Menção a valores, gratuidade ou desconto como forma de captação (Provimento 205/2021)."),
    (re.compile(r"(?i)\bmelhor(?:es)? advogad\w*|\bn[uú]mero 1\b|\bn[ºo°]\s?1\b|\bl[ií]der\b|\bimbat[ií]ve\w*|"
                r"\bo mais (?:experiente|competente|procurado)"),
     "bloqueio", "Autoengrandecimento ou comparação (Provimento 205/2021)."),
    (re.compile(r"(?i)\bespecialista\b"),
     "alerta", "\"Especialista\" só com título certificado (Provimento 205/2021)."),
    (re.compile(r"(?i)\bcontrat[ae]\w*\b|\bfeche (?:com|agora)|\bn[aã]o perca\b|\b[uú]ltimas vagas\b|\bs[oó] hoje\b|"
                r"\bcorra\b|\bchame agora\b|\batendimento imediato\b"),
     "alerta", "Linguagem de venda ou urgência: pode ser lida como captação (Código de Ética, art. 7º)."),
    (re.compile(r"(?i)\bmeu cliente\b|\bminha cliente\b|\bclientes? (?:@|\w+ \w+ (?:ganhou|conseguiu))"),
     "alerta", "Caso de cliente identificável: sigilo profissional e LGPD."),
    (re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"), "bloqueio", "CPF no texto (LGPD)."),
    (re.compile(r"\b\d{7}-?\d{2}\.?\d{4}\.?\d\.?\d{2}\.?\d{4}\b"),
     "bloqueio", "Número de processo no texto: não exponha casos (sigilo e LGPD)."),
    (re.compile(r"(?<!\d)(?:\(?\d{2}\)?\s?)?9\d{4}-?\d{4}(?!\d)"), "alerta", "Telefone no texto (LGPD)."),
]


@dataclass
class Revisao:
    """Resultado da Revisora."""

    texto: str
    nivel: str  # ok | alerta | bloqueio
    alertas: list[str] = field(default_factory=list)
    humano: float = 100.0
    trocas: int = 0

    def resumo(self) -> str:
        """Uma linha para o balão e o diário."""
        if not self.alertas:
            return "Revisão OAB/LGPD: nada a apontar."
        return "Revisão OAB/LGPD: " + " ".join(self.alertas)


_LEX: dict[str, Any] | None = None


def revisar(texto: str) -> Revisao:
    """Limpa o texto (travessões, invisíveis) e confere as regras de publicidade e LGPD."""
    global _LEX  # noqa: PLW0603 - léxico carregado uma vez
    if _LEX is None:
        _LEX = ig_humanize.load_lexicon()
    limpo, invis = ig_humanize.pass_invisible(texto, _LEX)
    limpo, tipo = ig_humanize.pass_typographic(limpo, _LEX)
    humano, _ = ig_detect.check_fingerprint(limpo)
    alertas, nivel = [], "ok"
    for rx, gravidade, motivo in _REGRAS_OAB:
        achado = rx.search(limpo)
        if achado:
            alertas.append(f"[{gravidade.upper()}] \"{achado.group(0).strip()}\": {motivo}")
            if gravidade == "bloqueio" or nivel == "ok":
                nivel = gravidade if nivel != "bloqueio" else nivel
    return Revisao(limpo, nivel, alertas, humano, sum(h["count"] for h in invis + tipo))


# --------------------------------------------------------------------------- comentários

_LINHA_COMENTARIO = re.compile(r"^\s*@?([\w.]{1,40})\s*(?::|\t|;| - | – )\s*(.+)$")
_RUIDO = re.compile(r"(?i)https?://|www\.|\bsigam?\b|\bseguidores\b|\brenda extra\b|\bganhe dinheiro\b|\bpix\b|"
                    r"\bpromo[cç][aã]o\b|\bconfira meu perfil\b|\bdm (?:me|pra)\b|\bparceria\b|\bfollow\b")
_LEAD = re.compile(r"(?i)\b(?:meu|minha|meus|minhas)\s+(?:benef[ií]cio|aux[ií]lio|bpc|loas|carro|moto|ve[ií]culo|"
                   r"aposentadoria|pens[aã]o|pai|m[aã]e|filh[oa]|marido|esposa|financiamento|parcelas?|processo|"
                   r"per[ií]cia|pedido)|\bfoi negad|\bnegaram\b|\bme negaram\b|\btomaram\b|\bpegaram meu\b|"
                   r"\bapreend\w+ (?:meu|minha)|\batrasei\b|\bestou com \w+ atrasad|\binss (?:negou|cortou)\b|"
                   r"\bcortaram\b|\bindeferi\w+|\btrabalhei na ro[cç]a\b|\bpassando por isso\b|\bmesma situa[cç][aã]o\b"
                   r"|\baconteceu comigo\b|\bestou nessa\b")
_DUVIDA = re.compile(r"\?|^\s*(?:como|quanto|qual|quais|quando|onde|pode|posso|precisa|preciso|tem como|e se)\b",
                     re.IGNORECASE)
_APOIO = re.compile(r"(?i)^\W*$|\b(?:[oó]timo|parab[eé]ns|top|obrigad[oa]|amei|excelente|muito bom|show|"
                    r"valeu|perfeito|incr[ií]vel|sensacional)\b|^\s*(?:@[\w.]+\s*)+$")

CATEGORIAS = ["PALAVRA-CHAVE", "LEAD", "DÚVIDA", "APOIO", "RUÍDO", "OUTRO"]


@dataclass
class Comentario:
    """Um comentário colado pelo usuário."""

    usuario: str
    texto: str
    categoria: str = "OUTRO"
    tema: str = ""
    area: str = ""

    @property
    def nome(self) -> str:
        """Primeiro nome provável a partir do @, ou vazio."""
        parte = re.split(r"[._\d]+", self.usuario)[0]
        return parte.title() if parte.isalpha() and len(parte) >= 3 else ""


def ler_comentarios(texto: str) -> list[Comentario]:
    """Uma linha por comentário: ``@usuario: texto`` (também ``usuario<TAB>texto`` ou ``usuario - texto``)."""
    saida, vistos = [], set()
    for linha in texto.splitlines():
        if not linha.strip() or linha.lstrip().startswith("#"):
            continue
        m = _LINHA_COMENTARIO.match(linha)
        usuario, corpo = (m.group(1), m.group(2).strip()) if m else ("anonimo", linha.strip())
        chave = (usuario.lower(), normalizar(corpo))
        if chave not in vistos:
            vistos.add(chave)
            saida.append(Comentario(usuario, corpo))
    return saida


def classificar(c: Comentario, temas: list[dict[str, Any]]) -> Comentario:
    """Decide a categoria (na ordem do ``ig-reply``) e o tema do comentário."""
    n = normalizar(c.texto)
    palavras_chave = {normalizar(t["palavra"]): t for t in temas}
    tema = next((t for p, t in palavras_chave.items() if re.fullmatch(rf"\W*{re.escape(p)}\W*", n)), None)
    if _RUIDO.search(c.texto):
        c.categoria = "RUÍDO"
    elif tema is not None:
        c.categoria = "PALAVRA-CHAVE"
    elif _LEAD.search(c.texto):
        c.categoria = "LEAD"
    elif _DUVIDA.search(c.texto):
        c.categoria = "DÚVIDA"
    elif _APOIO.search(c.texto) or len(palavras(c.texto)) <= 3:
        c.categoria = "APOIO"
    if tema is None:
        candidatos = [*temas, *(dict(t, chave=k) for k, t in TEMAS.items())]
        pontos = [(sum(normalizar(g) in n for g in t["gatilhos"]), i) for i, t in enumerate(candidatos)]
        melhor, i = max(pontos) if pontos else (0, 0)
        tema = candidatos[i] if melhor else None
    if tema is not None:
        c.tema, c.area = tema["nome"], tema["area"]
    return c


def tema_por_nome(nome: str, temas: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Acha o tema (da semana ou da base) pelo nome."""
    for t in [*temas, *TEMAS.values()]:
        if t["nome"] == nome:
            return t
    return None


def rascunhos(c: Comentario, tema: dict[str, Any] | None) -> list[dict[str, str]]:
    """Resposta pública e, quando a pessoa pediu ou contou o caso, um direct. Nunca para quem não escreveu."""
    nome = f"{c.nome}, " if c.nome else ""
    if c.categoria == "PALAVRA-CHAVE" and tema:
        docs = "\n".join(f"- {d}" for d in tema["documentos"])
        return [
            {"onde": "Resposta ao comentário", "texto": f"{c.nome + ', t' if c.nome else 'T'}e mandei no direct."},
            {"onde": "Direct", "texto": (f"Oi{', ' + c.nome if c.nome else ''}. Aqui está a lista que você pediu "
                                         f"sobre {tema['nome'].lower()}:\n{docs}\n\n{AVISO_INFORMATIVO} Se ficar "
                                         "alguma dúvida, pode responder por aqui.")},
        ]
    if c.categoria == "LEAD" and tema:
        return [
            {"onde": "Resposta ao comentário",
             "texto": (f"{nome}{tema['resposta']}. Não poste documentos nem dados pessoais aqui nos comentários. "
                       "Se quiser, me chama no direct que eu te explico os próximos passos.")},
            {"onde": "Direct (só se a pessoa chamar)",
             "texto": (f"Oi{', ' + c.nome if c.nome else ''}. Vi seu comentário sobre {tema['nome'].lower()}. "
                       f"Em resumo, {tema['resposta']}. Se quiser, me conte em poucas palavras o que aconteceu e "
                       "em que data, que eu te explico os caminhos possíveis.")},
        ]
    if c.categoria == "DÚVIDA":
        corpo = tema["resposta"] if tema else "depende do caso, e vale a pena olhar os documentos e as datas"
        return [{"onde": "Resposta ao comentário", "texto": f"{nome}{corpo}. {AVISO_INFORMATIVO}"}]
    return []


# --------------------------------------------------------------------------- expediente


class Expediente(threading.Thread):
    """Roda o segundo andar, passo a passo, publicando no ``Estado`` do painel."""

    def __init__(self, est: Any, temas: list[dict[str, Any]], comentarios: list[Comentario],
                 pasta: Path = PASTA, origem_comentarios: str = "") -> None:
        super().__init__(daemon=True)
        self.est, self.temas, self.comentarios, self.pasta = est, temas, comentarios, pasta
        self.origem = origem_comentarios
        self.posts: list[dict[str, Any]] = []
        self.respostas: list[dict[str, Any]] = []

    # -- utilidades
    def _ag(self, aid: str, estado: str, tarefa: str, feito: bool = False) -> None:
        self.est.agente(aid, estado, tarefa, feito)

    def _contar(self, chave: str, n: float = 1) -> None:
        with self.est.trava:
            self.est.contagem[chave] = self.est.contagem.get(chave, 0) + n

    def _aprovar(self, titulo: str, contexto: str, texto: str) -> tuple[bool, str, Revisao]:
        """Revisa, leva à sua mesa e revisa de novo o que você editar."""
        est = self.est
        self._ag("revisora", "trabalhando", f"[Revisando] {titulo}")
        rev = revisar(texto)
        if rev.trocas:
            est.registrar("Revisora OAB", f"{titulo}: {rev.trocas} travessão(ões)/caractere(s) invisível(is) tirados.")
        if rev.alertas:
            self._contar("alertas_oab", len(rev.alertas))
            est.registrar("Revisora OAB", f"{titulo}: {rev.resumo()}", "erro" if rev.nivel == "bloqueio" else "alerta")
        self._ag("revisora", "erro" if rev.nivel == "bloqueio" else "ocioso", rev.resumo()[:60], feito=True)
        for _ in range(3):
            if est.lote_auto and rev.nivel == "ok":
                est.registrar("Sua mesa", f"Aprovado sozinho (sem alerta): {titulo}")
                return True, rev.texto, rev
            ok, editado = est.pedir_aprovacao_texto(
                titulo, f"{contexto} {rev.resumo()} Nada é publicado nem enviado: você copia e posta.",
                rev.texto, "Aprovar", "Rejeitar")
            if not ok:
                return False, rev.texto, rev
            if editado.strip() == rev.texto.strip():
                return True, rev.texto, rev
            rev = revisar(editado)
            if rev.nivel != "bloqueio":
                return True, rev.texto, rev
            self._contar("alertas_oab", len(rev.alertas))
            est.registrar("Revisora OAB", f"Sua edição de \"{titulo}\" ainda tem bloqueio: {rev.resumo()}", "erro")
        return False, rev.texto, rev

    def run(self) -> None:
        """Pede a abertura na sua mesa, monta a pauta e tria os comentários."""
        est = self.est
        try:
            n_temas, n_com = len(self.temas), len(self.comentarios)
            if not est.pedir_aprovacao(
                "Abrir expediente do Andar 2",
                f"Montar a pauta com {n_temas} tema(s) e triar {n_com} comentário(s){self.origem}. "
                "O andar não entra no Instagram: tudo fica em rascunho até você aprovar e postar.",
                "Abrir expediente", "Cancelar",
            ):
                self._encerrar("parado", "Expediente cancelado na sua mesa.")
                return
            with est.trava:
                est.fase, est.inicio = "rodando", time.time()
                est.total_leads = len(SEMANA) + n_com
            self._pauta()
            if not est.parar.is_set():
                self._comentarios()
            self._encerrar("parado" if est.parar.is_set() else "concluido", "Expediente do Andar 2 encerrado.")
        except Exception as exc:  # noqa: BLE001 - o painel mostra o erro em vez de morrer calado
            est.registrar("Escritório", f"Erro inesperado no Andar 2: {exc}", "erro")
            self._encerrar("erro", f"Erro: {exc}")

    def _pauta(self) -> None:
        est = self.est
        self._ag("pauteira", "trabalhando", "[Montando] pauta da semana")
        pauta = [(dia, formato, self.temas[i % len(self.temas)]) for i, (dia, formato) in enumerate(SEMANA)]
        with est.trava:
            est.extra["pauta"] = [{"dia": d, "formato": f, "tema": t["nome"], "gancho": "", "nota": None,
                                   "status": "na fila", "alerta": ""} for d, f, t in pauta]
        est.registrar("Pauteira", "Pauta: " + "; ".join(f"{d} {f} ({t['nome']})" for d, f, t in pauta), "ok")
        self._ag("pauteira", "concluido", f"{len(pauta)} posts na pauta", feito=True)
        self._contar("posts", len(pauta))
        usados: dict[int, int] = {}
        for i, (dia, formato, tema) in enumerate(pauta):
            if est.parar.is_set():
                return
            self._um_post(i, dia, formato, tema, usados)
            with est.trava:
                est.lead_atual += 1

    def _um_post(self, i: int, dia: str, formato: str, tema: dict[str, Any], usados: dict[int, int]) -> None:
        est = self.est
        self._ag("roteirista", "trabalhando", f"[Escrevendo] ganchos: {tema['nome']}")
        opcoes = ganchos(tema)
        self._contar("ganchos", len(opcoes))
        # a semana não repete fórmula enquanto houver outra com nota parecida
        livres = [g for g in opcoes if g["formula"] not in usados]
        escolhido = livres[0] if livres and livres[0]["nota"] >= opcoes[0]["nota"] - 15 else opcoes[0]
        usados[escolhido["formula"]] = usados.get(escolhido["formula"], 0) + 1
        with est.trava:
            notas = est.extra.setdefault("_notas", [])
            notas.append(escolhido["nota"])
            est.contagem["nota_media"] = round(sum(notas) / len(notas), 1)
        est.registrar("Roteirista", f"{dia}: {len(opcoes)} ganchos testados; venceu \"{escolhido['texto']}\" "
                      f"(fórmula {escolhido['formula']}, {escolhido['nome_formula']}, nota {escolhido['nota']:.0f})",
                      "ok" if escolhido["veredito"] == "FORTE" else "info")
        rot = roteiro(escolhido["texto"], tema)
        for nota in rot["notas"]:
            est.registrar("Roteirista", f"{dia}: {nota}", "alerta")
        self._ag("roteirista", "ocioso", f"Gancho nota {escolhido['nota']:.0f} para {dia}", feito=True)

        self._ag("legendista", "trabalhando", f"[Legendando] {dia} · {formato}")
        texto = legenda(escolhido["texto"], tema, formato)
        lint = conferir_legenda(texto, tema["termos"])
        ruins = [f"{c['checagem']}: {c['detail']}" for c in lint["checks"] if c["status"] != "PASS"]
        est.registrar("Legendista", f"{dia}: legenda {lint['veredito']}" + (f" ({'; '.join(ruins)})" if ruins else ""),
                      "ok" if lint["veredito"] == "PRONTA" else "alerta")
        self._ag("legendista", "ocioso", f"Legenda {lint['veredito'].lower()} ({lint['characters']} car.)", feito=True)

        with est.trava:
            linha = est.extra["pauta"][i]
            linha.update(gancho=escolhido["texto"], nota=escolhido["nota"], status="na sua mesa")
        contexto = (f"{dia}, {formato} sobre {tema['nome']}. Gancho nota {escolhido['nota']:.0f} "
                    f"({escolhido['veredito']}); legenda {lint['veredito']}.")
        if tema.get("generico"):
            contexto += " Tema sem base pronta: revise o conteúdo jurídico."
        ok, final, rev = self._aprovar(f"Post de {dia.lower()} ({formato})", contexto, texto)
        post = {"dia": dia, "formato": formato, "tema": tema, "gancho": escolhido, "outros": opcoes,
                "roteiro": rot, "legenda": final, "lint": lint, "revisao": rev,
                "status": "aprovado" if ok else "rejeitado"}
        self.posts.append(post)
        self._contar("aprovados" if ok else "rejeitados")
        with est.trava:
            linha.update(status=post["status"], alerta=rev.nivel)
            if ok:
                est.extra["prontos"].insert(0, {"onde": f"Post de {dia.lower()} · {formato}", "para": tema["nome"],
                                                "texto": final})

    def _comentarios(self) -> None:
        est = self.est
        if not self.comentarios:
            est.registrar("Triagem", "Nenhum comentário para triar. Cole no painel ou salve em "
                          "instagram/comentarios.txt.")
            self._ag("triagem_ig", "ocioso", "Sem comentários")
            return
        self._ag("triagem_ig", "trabalhando", f"[Triando] {len(self.comentarios)} comentários")
        contagem = dict.fromkeys(CATEGORIAS, 0)
        for c in self.comentarios:
            classificar(c, self.temas)
            contagem[c.categoria] += 1
        self._contar("comentarios", len(self.comentarios))
        self._contar("leads", contagem["LEAD"] + contagem["PALAVRA-CHAVE"])
        self._contar("duvidas", contagem["DÚVIDA"])
        est.registrar("Triagem", " · ".join(f"{k} {v}" for k, v in contagem.items() if v), "ok")
        self._ag("triagem_ig", "concluido", f"{contagem['LEAD'] + contagem['PALAVRA-CHAVE']} leads, "
                 f"{contagem['DÚVIDA']} dúvidas", feito=True)
        ordem = {cat: i for i, cat in enumerate(CATEGORIAS)}
        for c in sorted(self.comentarios, key=lambda x: ordem[x.categoria]):
            if est.parar.is_set():
                return
            self._um_comentario(c)
            with est.trava:
                est.lead_atual += 1

    def _um_comentario(self, c: Comentario) -> None:
        est = self.est
        linha = {"usuario": "@" + c.usuario, "categoria": c.categoria, "area": c.area, "tema": c.tema,
                 "comentario": c.texto, "status": "sem resposta"}
        with est.trava:
            est.extra["leads"].insert(0, linha)
        if c.categoria == "DÚVIDA":
            est.registrar("Triagem", f"@{c.usuario} perguntou \"{c.texto[:60]}\": bom tema de Reel "
                          "(fórmula 16, pergunta literal).", "info")
        tema = tema_por_nome(c.tema, self.temas) if c.tema else None
        partes = rascunhos(c, tema)
        if not partes:
            linha["status"] = "curtir" if c.categoria == "APOIO" else "ignorar"
            return
        self._ag("atendente", "trabalhando", f"[Rascunhando] resposta para @{c.usuario}")
        texto = "\n\n".join(f"[{p['onde']}]\n{p['texto']}" for p in partes)
        self._ag("atendente", "aguardando", f"Rascunho de @{c.usuario} na sua mesa", feito=True)
        ok, final, rev = self._aprovar(
            f"Resposta para @{c.usuario}", f"{c.categoria} · {c.tema or 'sem tema'}: \"{c.texto[:120]}\".", texto)
        resposta = {"comentario": c, "texto": final, "status": "aprovado" if ok else "rejeitado", "revisao": rev}
        self.respostas.append(resposta)
        self._contar("aprovados" if ok else "rejeitados")
        with est.trava:
            linha["status"] = "pronto para enviar" if ok else "rejeitado"
            if ok:
                est.extra["prontos"].insert(0, {"onde": f"Responder @{c.usuario}", "para": c.categoria, "texto": final})
        self._ag("atendente", "ocioso", f"@{c.usuario}: {resposta['status']}")

    def _encerrar(self, fase: str, texto: str) -> None:
        est = self.est
        if self.posts or self.respostas:
            self._salvar()
        with est.trava:
            est.fase = fase
        for aid, ag in est.agentes.items():
            if ag.estado != "erro" and aid != "arquivista_ig":
                est.agente(aid, "concluido" if fase == "concluido" else "ocioso", texto)
        est.registrar("Escritório", texto, "ok" if fase == "concluido" else "alerta")

    def _salvar(self) -> None:
        est = self.est
        self._ag("arquivista_ig", "trabalhando", "[Gravando] planilha e roteiros")
        self.pasta.mkdir(parents=True, exist_ok=True)
        md = salvar_roteiros(self.pasta / "conteudo_semana.md", self.posts)
        xlsx = salvar_planilha(self.pasta / "leads_instagram.xlsx", self.posts, self.respostas, self.comentarios)
        with est.trava:
            est.saida = str(xlsx)
            est.extra["roteiros"] = str(md)
        est.registrar("Arquivista", f"Gravados {xlsx.name} e {md.name} na pasta instagram.", "ok")
        self._ag("arquivista_ig", "concluido", f"Planilha com {len(self.comentarios)} comentário(s)", feito=True)


# --------------------------------------------------------------------------- arquivos


def salvar_roteiros(caminho: Path, posts: list[dict[str, Any]]) -> Path:
    """Roteiros, legendas e o briefing de animação para o pacote motion-skills."""
    linhas = ["# Conteúdo da semana", "", f"Gerado em {time.strftime('%d/%m/%Y %H:%M')}. Nada foi publicado: "
              "copie, grave e poste você mesmo o que estiver aprovado.", ""]
    for p in posts:
        tema, g, rot, rev = p["tema"], p["gancho"], p["roteiro"], p["revisao"]
        linhas += [f"## {p['dia']} · {p['formato']} · {tema['nome']} ({p['status'].upper()})", "",
                   f"**Gancho** (fórmula {g['formula']}, {g['nome_formula']}, nota {g['nota']:.0f}): {g['texto']}", "",
                   f"**Texto na tela:** {tema['tela']}", ""]
        if p["formato"] == "Reel":
            linhas += ["| Tempo | Batida | Fala |", "| --- | --- | --- |"]
            linhas += [f"| {b['inicio']:.1f}s | {b['rotulo'] or b['n']} | {b['fala']} |" for b in rot["batidas"]]
            linhas += ["", f"Duração estimada: {rot['total']:.0f}s.", *(f"- {n}" for n in rot["notas"]), ""]
        elif p["formato"] == "Carrossel":
            slides = [g["texto"], *tema["passos"], f"Comente {tema['palavra']} para receber a lista de documentos."]
            linhas += [f"{i}. {s}" for i, s in enumerate(slides, start=1)] + [""]
        else:
            linhas += ["1. Enquete: " + tema["pergunta"], f"2. {g['texto']}",
                       *(f"{i}. {s}" for i, s in enumerate(tema["passos"], start=3)),
                       f"{len(tema['passos']) + 3}. Caixinha de perguntas: \"Qual é a sua dúvida sobre "
                       f"{tema['nome'].lower()}?\"", ""]
        linhas += ["**Legenda:**", "", "```", p["legenda"], "```", "", f"*{rev.resumo()}* Base: {tema['lei']}.", ""]
        if p["formato"] == "Reel":
            linhas += ["**Briefing para animar** (Claude Code com o pack `tiktok-video-skills` ou "
                       "`kinetic-typography-skills` do repositório motion-skills): vertical 1080x1920, "
                       f"cerca de {rot['total']:.0f}s, texto na tela \"{tema['tela']}\" até 0:01, uma batida por "
                       "linha da tabela acima com legenda grande, cores sóbrias, sem logotipo de terceiros, "
                       f"último quadro com \"Comente {tema['palavra']}\".", ""]
        outros = [f"{o['nota']:.0f} · {o['texto']}" for o in p["outros"] if o["texto"] != g["texto"]][:3]
        if outros:
            linhas += ["Outros ganchos testados:", *(f"- {o}" for o in outros), ""]
    caminho.write_text("\n".join(linhas), encoding="utf-8")
    return caminho


def salvar_planilha(caminho: Path, posts: list[dict[str, Any]], respostas: list[dict[str, Any]],
                    comentarios: list[Comentario]) -> Path:
    """Planilha com as abas Leads (acumula entre expedientes), Respostas e Pauta."""
    from openpyxl import Workbook, load_workbook  # noqa: PLC0415 - só quando grava
    from openpyxl.styles import Font  # noqa: PLC0415

    cab_leads = ["data", "usuario", "categoria", "area", "tema", "comentario", "status"]
    antigos: list[list[Any]] = []
    if caminho.exists():
        try:
            ws_velho = load_workbook(caminho, read_only=True)["Leads"]
            antigos = [list(r) for r in ws_velho.iter_rows(min_row=2, values_only=True) if r and r[1]]
        except (KeyError, OSError, ValueError):
            antigos = []
    status = {id(r["comentario"]): r["status"] for r in respostas}
    hoje = time.strftime("%d/%m/%Y")
    novos = [[hoje, "@" + c.usuario, c.categoria, c.area, c.tema, c.texto,
              "pronto para enviar" if status.get(id(c)) == "aprovado" else status.get(id(c)) or
              ("curtir" if c.categoria == "APOIO" else "ignorar" if c.categoria == "RUÍDO" else "sem resposta")]
             for c in comentarios]
    chaves = {(r[1], r[5]) for r in novos}
    linhas = [r for r in antigos if (r[1], r[5]) not in chaves] + novos

    wb = Workbook()
    ws = wb.active
    ws.title = "Leads"
    ws.append(cab_leads)
    for r in linhas:
        ws.append(r)
    ws2 = wb.create_sheet("Respostas")
    ws2.append(["usuario", "categoria", "status", "texto para copiar", "revisao"])
    for r in respostas:
        ws2.append(["@" + r["comentario"].usuario, r["comentario"].categoria, r["status"], r["texto"],
                    r["revisao"].resumo()])
    ws3 = wb.create_sheet("Pauta")
    ws3.append(["dia", "formato", "tema", "gancho", "nota", "status", "legenda", "revisao"])
    for p in posts:
        ws3.append([p["dia"], p["formato"], p["tema"]["nome"], p["gancho"]["texto"], p["gancho"]["nota"],
                    p["status"], p["legenda"], p["revisao"].resumo()])
    for aba in wb.worksheets:
        for cel in aba[1]:
            cel.font = Font(bold=True)
        for col, larg in zip("ABCDEFGH", [12, 18, 14, 16, 30, 60, 18, 50], strict=False):
            aba.column_dimensions[col].width = larg
    wb.save(caminho)
    return caminho


def comentarios_iniciais(pasta: Path = PASTA) -> tuple[str, str]:
    """Texto dos comentários do arquivo do usuário ou, na falta dele, o exemplo fictício."""
    real, exemplo = pasta / "comentarios.txt", pasta / "comentarios_exemplo.txt"
    if real.exists() and real.read_text(encoding="utf-8").strip():
        return real.read_text(encoding="utf-8"), " de instagram/comentarios.txt"
    if exemplo.exists():
        return exemplo.read_text(encoding="utf-8"), " do EXEMPLO fictício"
    return "", ""
