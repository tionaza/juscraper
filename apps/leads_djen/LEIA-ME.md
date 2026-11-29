# Leads no DJEN

Programa que recebe uma lista de leads (um por linha, só o nome completo ou nome e CPF) e procura, no DJEN, o Diário de Justiça Eletrônico Nacional do CNJ, as intimações em que cada pessoa aparece como destinatária. O resultado é uma planilha com uma linha por lead e processo, que diz se há advogado nas intimações, se o processo é de Juizado Especial Federal (onde fica a atermação) e se é busca e apreensão.

## Como usar no Windows

1. Instale o Python 3.10 ou mais novo em https://www.python.org/downloads/ (marque "Add python.exe to PATH").
2. Coloque nesta pasta a lista como `leads.txt` ou `leads.xlsx`. Formatos aceitos por linha:
   - `MARIA JOSE DA SILVA`
   - `MARIA JOSE DA SILVA;123.456.789-09` (também vale vírgula, tab ou `|`, e o CPF antes do nome)
   - no `.xlsx`, nome numa coluna e CPF em outra, na primeira aba. Uma linha de cabeçalho (`NOME;CPF`) é ignorada.
3. Dê dois cliques em `executar_painel.bat` para acompanhar no navegador (veja abaixo), ou em `executar.bat` para rodar só na janela de texto. Ao fim sai `resultado_djen.xlsx`.

## Painel no navegador

Dê dois cliques em `executar_painel.bat` e o navegador abre o **Escritório de Leads**: um escritório em pixel art em que cada etapa da busca tem seu cubículo.

| Cubículo | O que faz |
| --- | --- |
| Leitora da Lista | lê a lista e remove repetidos |
| Pesquisador DJEN | consulta o DJEN, nome a nome |
| Analista de Nomes | confere o nome exato e o polo, descarta homônimos |
| Triagem | marca sem advogado, Juizado Federal e busca e apreensão |
| Arquivista | grava o cache e a planilha |

A luz e a tela de cada cubículo mostram o estado: **verde** trabalhando, **amarelo** esperando, **vermelho** erro ou limite do DJEN, **azul** concluído. Do lado ficam o painel de controle (progresso, consultas, achados, tempo restante e o ritmo de consultas), o diário do escritório e a tabela de achados com link para cada intimação.

**Sua mesa pede aprovação** num balão, com os botões Aprovar e Rejeitar, em três momentos:

1. antes de começar, com o número de consultas e o tempo estimado;
2. a cada lote de consultas (500 por padrão, `--lote 300` muda), para você não deixar a busca correndo sem controle. A caixa "aprovar lotes sozinho" dispensa essa pergunta;
3. quando o DJEN recusa pedidos várias vezes seguidas, propondo dobrar a pausa entre consultas.

Os botões PAUSAR e PARAR E SALVAR funcionam a qualquer momento, e a planilha é salva a cada 25 leads. Sem `leads.txt` ou `leads.xlsx` na pasta, o painel abre uma demonstração com nomes fictícios, que não acessa o DJEN (`python painel.py --demo`).

O painel só atende neste computador (endereço 127.0.0.1). Deixe a janela preta aberta enquanto a busca roda.

## Linha de comando

Pela linha de comando dá para filtrar:

```
python leads_djen.py leads.txt --tribunais TRF1 TRF5 --inicio 2025-01-01
python leads_djen.py leads.txt --somente-sem-advogado
python leads_djen.py leads.txt --buscar-cpf
```

Os mesmos filtros funcionam nos dois `.bat`, por exemplo `executar_painel.bat --tribunais TRF1 TRF5`.

## A planilha

Aba **Processos**, uma linha por lead e processo:

| Coluna | O que é |
| --- | --- |
| `processo`, `tribunal`, `classe`, `orgao` | dados da intimação |
| `polo_do_lead` | ATIVO (autor) ou PASSIVO (réu) |
| `sem_advogado` | SIM quando nenhuma intimação do processo saiu com advogado habilitado |
| `advogados_nas_intimacoes` | nome e OAB de quem foi intimado junto |
| `juizado_federal` | SIM quando é TRF e a classe ou o órgão é de Juizado Especial |
| `busca_e_apreensao` | SIM para as classes de busca e apreensão |
| `link_ultima_comunicacao` | link do documento da última intimação |
| `encontrado_por` | `nome` ou `cpf no texto` |

Aba **Resumo por lead**: status (ENCONTRADO, SEM RESULTADO ou ERRO) e contagens.

## Retomar e tempo de execução

Cada consulta feita fica gravada em `cache_djen.jsonl`. Se o programa parar (queda de internet, computador desligado), rode de novo e ele pula os nomes já consultados. Para consultar tudo do zero, apague esse arquivo.

Com a pausa padrão de 1 segundo, mil nomes levam por volta de 20 a 40 minutos. Se o DJEN pedir para ir mais devagar (HTTP 429), o programa espera e tenta de novo sozinho.

## Limites

- **O DJEN não traz CPF das partes.** A busca é pelo nome; o CPF da lista só aparece na planilha para você conferir homônimos. Com `--buscar-cpf`, o programa também procura o CPF dentro do texto das intimações, o que só acha os casos em que o tribunal escreveu o CPF no texto.
- **Homônimos.** A comparação é pelo nome exato (sem acento e sem diferença de maiúsculas). Nomes comuns podem trazer processos de outra pessoa com o mesmo nome; confira pelo processo antes de contatar.
- **Só processos com intimação publicada.** O DJEN reúne as comunicações a partir de 2023 e depende de cada tribunal publicar nele. Processo novo, ainda sem intimação, não aparece.
- **"Sem advogado" vale para as intimações.** O DJEN lista os advogados intimados em cada comunicação, sem dizer de qual polo são. Quando o lead está num polo e só a outra parte tem advogado, a coluna `sem_advogado` sai NAO. Confira na consulta pública do tribunal antes de concluir.
- **Arquivos com dados pessoais.** `leads.txt`, `cache_djen.jsonl` e `resultado_djen.xlsx` têm nome, CPF e processos dos seus clientes. Guarde-os só pelo tempo necessário e não envie para terceiros (LGPD).

## Testes

```
pip install pytest openpyxl requests
pytest apps/leads_djen/tests
```

Os testes usam respostas reais do DJEN já gravadas em `tests/comunica_cnj/samples/` e não acessam a rede.
