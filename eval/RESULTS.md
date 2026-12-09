# Resultados da avaliação do retrieval

**Status: ainda não medido.**

Esta avaliação foi adicionada em 2026-12-09 (ver `eval/run_eval.py` e
`eval/cases.json`). Os números abaixo serão preenchidos pela primeira
execução — nenhum valor foi estimado ou medido antes dela.

Para medir, na raiz do repositório, com as dependências instaladas:

```bash
python -m eval.run_eval
```

O script popula uma base temporária com a massa fictícia (não toca em
`data/documind.db`), roda os 12 casos e reescreve este arquivo com:

- recall@3 — documento esperado entre os 3 trechos recuperados;
- precision@3 — fração dos 3 trechos que pertencem ao documento esperado;
- acurácia de resposta — respostas com as palavras-chave esperadas, ou
  "Não sei" com `confidence: none` e `sources` vazio nos casos sem resposta
  esperada;
- a tabela por caso, para ver onde o retrieval erra.
