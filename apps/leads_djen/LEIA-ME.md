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

## Segundo andar: captação pelo Instagram

No topo do painel, o botão **ANDAR 2 · CAPTAÇÃO NO INSTAGRAM** sobe para o segundo andar. Para abrir direto nele, sem lista de leads do DJEN, dê dois cliques em `executar_instagram.bat` (ou `python painel.py --andar 2`).

**O andar não entra no Instagram.** Não faz login, não lê o feed, não segue, não curte, não publica e não manda mensagem. Ele escreve e organiza; você aprova na sua mesa, copia e posta. Assim o perfil do escritório fica longe da regra do Instagram que proíbe automação e coleta de dados, e cada texto passa por você antes de sair (Provimento 205/2021 da OAB).

| Cubículo | O que faz | Skill de origem |
| --- | --- | --- |
| Pauteira | monta a pauta da semana (segunda a sexta: Reel, Carrossel, Stories) a partir de `instagram/temas.txt` | `ig-plan` |
| Roteirista | escreve um gancho por fórmula, dá nota de 0 a 100 e monta o roteiro com o tempo de cada fala | `ig-reel` |
| Legendista | escreve a legenda e confere a janela de 125 caracteres, hashtags (até 5), links e chamada única | `ig-caption` |
| Revisora OAB | tira travessões e caracteres invisíveis e aponta promessa de resultado, preço ou gratuidade, autoelogio, "especialista", urgência de venda, caso de cliente, CPF, número de processo e telefone | `ig-human` |
| Triagem | separa os comentários em palavra-chave, lead, dúvida, apoio e ruído, e liga cada um ao tema | `ig-reply` |
| Atendente de DM | rascunha a resposta pública e o direct só para quem comentou primeiro; nunca envia | `ig-dm` |
| Arquivista | grava `instagram/leads_instagram.xlsx` e `instagram/conteudo_semana.md` | |

As skills vêm do repositório `instagram-agent-skill` (cópia em `ig_skills/`, licença MIT). O roteiro de cada Reel sai com um briefing para animar o vídeo com os packs do repositório `motion-skills` (`tiktok-video-skills` ou `kinetic-typography-skills`) no Claude Code.

### Como usar

1. Na caixa **Temas da semana**, deixe os cinco temas prontos (Atermação no JEF, Benefício do INSS negado, Busca e apreensão de veículo, BPC/LOAS, Aposentadoria rural) ou escreva outros. Tema fora dessa lista sai com texto genérico e aviso para revisar o conteúdo jurídico.
2. Na caixa **Comentários**, cole os comentários dos seus posts, um por linha, no formato `@usuario: comentário`. Também dá para salvar em `instagram/comentarios.txt`. Enquanto não houver comentários seus, a caixa mostra um exemplo fictício.
3. Clique **ABRIR EXPEDIENTE** e aprove na sua mesa. Cada post e cada resposta aparece no balão, **editável**: o que você mudar volta para a Revisora, e se a edição tiver bloqueio (por exemplo "resultado garantido") o balão pergunta de novo.
4. O que você aprovar vai para **Prontos para você postar ou enviar**, com botão COPIAR. Os botões PLANILHA DE LEADS e ROTEIROS baixam os arquivos.

A caixa "aprovar sozinho o que não tiver alerta" pula o balão só quando a Revisora não apontou nada. A aba **Leads** da planilha acumula os comentários de um expediente para o outro.

### Regras que o andar segue (e que valem para você)

- **Responder só quem chegou primeiro.** Comentou a palavra-chave, contou o caso ou perguntou: recebe resposta. Ninguém recebe direct sem ter escrito antes, e nada é enviado em massa. Mandar mensagem para pessoas encontradas em processos (como as do primeiro andar) seria captação de clientela, vedada pelo Código de Ética da OAB (art. 7º).
- **Conteúdo informativo.** Sem promessa de resultado, sem valores, gratuidade ou desconto, sem "melhor advogado" e sem "especialista" sem título. Os temas prontos citam prazos e leis (Lei 10.259/2001, Lei 8.213/1991, Lei 8.742/1993, Decreto-Lei 911/1969); confira antes de publicar, porque lei muda.
- **Sem robôs.** Ferramentas que seguem, curtem ou mandam direct sozinhas violam os termos do Instagram e podem derrubar o perfil. Se quiser automatizar a entrega da palavra-chave, use as ferramentas do próprio Instagram ou de um parceiro oficial da Meta.
- **LGPD.** Comentários, @ e casos contados são dados pessoais. `comentarios.txt` e a planilha ficam só neste computador e não vão para o GitHub (`.gitignore`). Não peça documentos nos comentários; o rascunho público já orienta a pessoa a não postar dados.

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

`tests/test_andar2.py` cobre o segundo andar: nota dos ganchos, revisão OAB/LGPD, triagem dos comentários, o expediente com edição no balão e a API.

Os testes usam respostas reais do DJEN já gravadas em `tests/comunica_cnj/samples/` e não acessam a rede.
