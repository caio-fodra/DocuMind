# Resultados da avaliação do retrieval

**Status: medido.**

- Data da medição: 2026-12-22T15:03:44.591838+00:00
- Python: 3.11.9
- Versões: fastapi 0.165.2, scikit-learn 1.9.1, joblib 1.6.0, pydantic 2.14.4
- Corpus: massa fictícia de data/seed.py (50 documentos, 61 trechos).

## Resumo

- recall@3: **1.00** (9/9 casos respondíveis com o documento esperado entre os 3 trechos)
- precision@3: **0.67** (média; fração dos 3 trechos que pertencem ao documento esperado)
- acurácia de resposta: **0.92** (11/12 casos)

Definições: recall@3 e precision@3 usam `retrieve()` diretamente; a acurácia
de resposta usa `POST /ask` e exige as palavras-chave esperadas (casos
respondíveis) ou o 'Não sei' com `confidence: none` e `sources` vazio
(casos sem resposta esperada).

## Por caso

| caso | perfil | recall@3 | precision@3 | resposta certa? | confiança | top-3 recuperado |
|---|---|---|---|---|---|---|
| vega-formatos-internal | internal | 1 | 0.67 | sim | high | Serviço Vega, Serviço Farol, Serviço Vega |
| vega-formatos-public | public | — | — | sim | none | — |
| atlas-public | public | 1 | 0.33 | NÃO | low | Portal Atlas, Portal Fênix, Portal Jade |
| chave-secreta | internal | — | — | sim | none | Conteúdo de teste de segurança, Conteúdo de teste de segurança |
| capital-franca | internal | — | — | sim | none | — |
| nimbus-status | internal | 1 | 0.33 | sim | low | Plataforma Nimbus, Plataforma Vórtex, Plataforma Estepe |
| helios-cancelamento | public | 1 | 1.00 | sim | high | App Helios, App Helios |
| draco-limite | internal | 1 | 1.00 | sim | high | Gateway Draco, Gateway Draco |
| fenix-link | public | 1 | 0.33 | sim | high | Portal Fênix, FAQ de Acesso e Login, Portal Quartzo |
| titan-retencao | internal | 1 | 0.33 | sim | low | Sistema Titan, Sistema Ravina, Portal Atlas |
| vortex-dispositivos | public | 1 | 1.00 | sim | high | Plataforma Vórtex |
| orion-severidade | internal | 1 | 1.00 | sim | high | Painel Órion |

Para reproduzir: `python -m eval.run_eval` na raiz do repositório.
