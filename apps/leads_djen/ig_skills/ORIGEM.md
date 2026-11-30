# Origem

Arquivos copiados sem alteração de https://github.com/tionaza/instagram-agent-skill
(commit d03c56bb598be770c60b201f94237e5d1a4268a6), licença MIT (arquivo `LICENSE`).

| Arquivo | Skill original | Uso no segundo andar |
| --- | --- | --- |
| `caption.py` | `ig-caption` | Legendista: janela de 125 caracteres, hashtags, links, chamada única |
| `humanize.py`, `slop.json` | `ig-human` | Revisora: tira travessões, aspas curvas e caracteres invisíveis |
| `detect.py` | `ig-human` | Revisora: nota da "impressão digital" de texto de máquina |
| `hooks.json` | `ig-reel` | Roteirista: nomes e números das 26 fórmulas de gancho |

As listas de palavras em inglês (`pass_lexical`, `hookscore.py`) não servem para
português; o segundo andar tem a sua própria nota de gancho em `andar2_instagram.py`.
