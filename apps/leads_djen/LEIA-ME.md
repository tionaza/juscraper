# Leads no DJEN

Programa que recebe uma lista de leads (um por linha, só o nome completo ou nome e CPF) e procura, no DJEN, o Diário de Justiça Eletrônico Nacional do CNJ, as intimações em que cada pessoa aparece como destinatária. O resultado é uma planilha com uma linha por lead e processo, que diz se há advogado nas intimações, se o processo é de Juizado Especial Federal (onde fica a atermação) e se é busca e apreensão.

## Como usar no Windows

1. Instale o Python 3.10 ou mais novo em https://www.python.org/downloads/ (marque "Add python.exe to PATH").
2. Coloque nesta pasta a lista como `leads.txt` ou `leads.xlsx`. Formatos aceitos por linha:
   - `MARIA JOSE DA SILVA`
   - `MARIA JOSE DA SILVA;123.456.789-09` (também vale vírgula, tab ou `|`, e o CPF antes do nome)
   - no `.xlsx`, nome numa coluna e CPF em outra, na primeira aba. Uma linha de cabeçalho (`NOME;CPF`) é ignorada.
3. Dê dois cliques em `executar.bat`. Ao fim sai `resultado_djen.xlsx`.

Pela linha de comando dá para filtrar:

```
python leads_djen.py leads.txt --tribunais TRF1 TRF5 --inicio 2025-01-01
python leads_djen.py leads.txt --somente-sem-advogado
python leads_djen.py leads.txt --buscar-cpf
```

Os mesmos filtros funcionam no `.bat`, por exemplo `executar.bat --tribunais TRF1 TRF5`.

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
