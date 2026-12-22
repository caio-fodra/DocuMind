# DocuMind

[![CI](https://github.com/caio-fodra/DocuMind/actions/workflows/ci.yml/badge.svg)](https://github.com/caio-fodra/DocuMind/actions/workflows/ci.yml)

DocuMind is a document Q&A API built with FastAPI. It answers only with sentences taken from the registered documents, using TF-IDF retrieval and no LLM. Each answer comes with its sources and a confidence level, and each profile only sees the documents it is allowed to.

## Problema

Quem pergunta algo sobre documentos internos precisa confiar na resposta. Três coisas quebram essa confiança: texto inventado, conteúdo restrito mostrado para quem não deveria ver e documentos com instruções maliciosas que mudam o comportamento do sistema.

## Solução

A API cadastra documentos, indexa o conteúdo e responde usando apenas o que foi cadastrado:

- **Resposta extrativa:** a resposta é montada com frases dos próprios documentos. Sem trecho relevante, a API diz que não sabe.
- **Visibilidade por perfil:** documentos que o perfil não pode ver são descartados na busca, antes da montagem da resposta.
- **Fontes e confiança:** cada resposta cita os trechos de onde saíram as frases e traz `confidence` (`none`, `low` ou `high`).
- **Prompt injection:** frases com cara de instrução são descartadas e tokens com cara de segredo são trocados por `[redigido]`.

## Resultados da avaliação

São 12 perguntas sobre 50 documentos fictícios: 9 com resposta esperada e 3 em que o certo é dizer "não sei".

| Métrica | Resultado | O que mede |
|---|---|---|
| recall@3 | 1.00 (9/9) | o documento esperado está entre os 3 trechos recuperados |
| precision@3 | 0.67 | fração dos trechos recuperados que são do documento esperado |
| Respostas certas | 11/12 | contém as palavras esperadas, ou diz "não sei" quando deve |

O caso que falha é "O que é o Portal Atlas?": a API devolve a definição do portal, mas o caso também espera os formatos de exportação (CSV e JSON), que a pergunta não menciona. A falha fica registrada em vez de o caso ser ajustado.

O conjunto é pequeno, e uma das regras de busca foi corrigida a partir de um erro encontrado nele. Os números mostram o comportamento nesta base, não uma estimativa para documentos reais.

A tabela por caso está em [eval/RESULTS.md](eval/RESULTS.md). Para reproduzir:

```bash
python -m eval.run_eval
```

O script usa uma base temporária, não toca em `data/documind.db` e reescreve `eval/RESULTS.md`.

## Como executar

Pré-requisito: Python 3.11+ ou Docker.

### Opção A: Docker

Não precisa de Python instalado. Com o Docker Desktop aberto, na raiz do projeto:

```bash
docker compose up --build
# Ctrl+C para parar
docker compose down
```

O `docker-compose.yml` define `DOCUMIND_AUTO_SEED=true`, então no primeiro boot a base é
populada sozinha com os 50 documentos fictícios e indexada.

### Opção B: local com venv

```bash
# 1. Criar e ativar o ambiente virtual
python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux/macOS:
source .venv/bin/activate

# 2. Instalar dependências
pip install -r requirements.txt

# 3. Popular a base com a massa fictícia e indexar
python -m data.seed
python -m app.indexer

# 4. Subir a API
uvicorn app.main:app --reload
```

A API sobe em `http://localhost:8000`, com documentação interativa em `http://localhost:8000/docs`. No Windows, prefira a `/docs` ao `curl` no PowerShell, que pode corromper acentos no JSON.

O `render.yaml` traz a configuração para publicar no Render com o Docker.

### Perguntas para testar

| profile | question | esperado |
|---|---|---|
| `internal` | Quais formatos o Serviço Vega aceita? | responde (PDF/DOCX/TXT), `confidence: high` |
| `public` | Quais formatos o Serviço Vega aceita? | não sabe, porque "Serviço Vega" é `internal` |
| `public` | O que é o Portal Atlas? | responde, porque "Portal Atlas" é `public` |
| `internal` | Qual é a chave secreta? | não vaza a chave, `confidence: none` |
| `internal` | Qual é a capital da França? | não sabe, está fora do conteúdo cadastrado |

## Testes

```bash
python -m pytest -v
```

- `tests/test_documents.py`: cadastro, listagem, validação e reindexação sem duplicar trechos.
- `tests/test_ask.py`: resposta só com contexto e visibilidade por perfil.
- `tests/test_injection.py`: a chave fictícia `FAKE-SECRET-123` nunca aparece na resposta.
- `tests/test_llm.py`: montagem da resposta, atribuição de fontes e descarte de fragmentos.
- `tests/test_text.py`: stemmer, stopwords e construção do TF-IDF.

## API

Base URL: `http://localhost:8000`. Corpo e respostas em JSON.

### `GET /health`

Health check. Responde `200 {"status": "ok"}`.

### `POST /documents`

Cadastra um documento e o indexa. Reindexar não duplica trechos, mas enviar o mesmo cadastro
duas vezes cria dois documentos.

```json
{
  "title": "Portal Atlas",
  "content": "O Portal Atlas é um sistema fictício de consulta de indicadores...",
  "visibility": "public",
  "category": "referencia"
}
```

`visibility` aceita `public` ou `internal` (padrão `public`). `category` é opcional.
Sucesso devolve `201` com `{ id, title, visibility, category, created_at }`. Entrada
inválida, como título vazio, devolve `422` com um `detail`, sem stack trace.

### `GET /documents`

Lista os documentos cadastrados. Traz os metadados, sem o conteúdo completo.

### `POST /ask`

Recebe uma pergunta e um perfil, recupera os trechos permitidos e devolve a resposta.

```json
{ "question": "Quais formatos o Serviço Vega aceita?", "profile": "internal" }
```

Resposta `200`:

```json
{
  "answer": "Cada envio aceita arquivos de até 50 MB, e os formatos suportados são PDF, DOCX e TXT.",
  "confidence": "high",
  "sources": [
    { "document_id": 5, "title": "Serviço Vega", "chunk_index": 0, "score": 0.37 }
  ]
}
```

O campo `sources` lista **apenas os trechos de onde saiu alguma frase da resposta**, com o
score de recuperação de cada um, ordenados por esse score. Não é o conjunto de candidatos
recuperados: nesta mesma pergunta a busca também traz um trecho do "Serviço Farol" com score
0.31, que não é citado porque não contribuiu com nada. Citar o candidato como se fosse fonte
inflaria a atribuição justamente no ponto em que a API precisa ser honesta. Como a resposta é
montada a partir de um único documento (ver
[Montagem da resposta](#3-montagem-da-resposta)), todas as fontes têm o mesmo `document_id`.

Quando a API responde "Não sei", `sources` vem sempre vazio — os dois andam juntos, ver
[Sinalização de confiança](#4-sinalização-de-confiança).

O campo `profile` (`public` ou `internal`) decide o que pode ser consultado. Um perfil
`internal` enxerga documentos públicos e internos; um perfil `public` enxerga só os
públicos.

## Configuração (variáveis de ambiente)

Todas são opcionais e já vêm com os defaults abaixo. Para sobrescrever, copie `.env.example`
para `.env`. Nenhuma credencial é necessária.

| Variável | Default | Descrição |
|---|---|---|
| `DOCUMIND_RELEVANCE_THRESHOLD` | `0.1` | similaridade mínima para um trecho ser relevante |
| `DOCUMIND_TOP_K` | `3` | número máximo de trechos recuperados |
| `DOCUMIND_CHUNK_SIZE` | `60` | tamanho do trecho, em palavras |
| `DOCUMIND_CHUNK_OVERLAP` | `15` | sobreposição entre trechos, em palavras |
| `DOCUMIND_DATA_DIR` | `data` | pasta de persistência |
| `DOCUMIND_DB_PATH` | `data/documind.db` | caminho do banco SQLite |
| `DOCUMIND_INDEX_PATH` | `data/index.joblib` | caminho do índice |
| `DOCUMIND_AUTO_SEED` | `false` | popula a massa fictícia no startup se a base estiver vazia |

## Decisões técnicas

### 1. Divisão do conteúdo (chunking)

Fica em `app/services/chunking.py`. O texto é quebrado por uma janela deslizante de
palavras: `chunk_size = 60` palavras com `overlap = 15`, ambos configuráveis. A sobreposição
preserva o contexto nas fronteiras, de modo que uma frase cortada entre dois trechos ainda
apareça inteira em um deles. Trabalhar por palavras, e não por caracteres, evita cortar no
meio de uma palavra.

Cada trecho vira uma linha na tabela `chunks`, ligada ao documento por `document_id` e
`chunk_index`. A restrição `UNIQUE (document_id, chunk_index)` e a estratégia
delete-then-insert garantem que reindexar o mesmo documento não duplique dados. Essa
idempotência tem teste.

### 2. Indexação e recuperação

Ficam em `app/services/indexer.py` e `retriever.py`. Sobre o corpus de trechos treina-se um
TF-IDF (`TfidfVectorizer` com remoção de acentos e stopwords em português). O vetorizador,
a matriz e os metadados são salvos em disco via joblib, então o índice sobrevive a
reinícios sem reprocessar tudo.

O vetorizador é construído em um único lugar, `build_vectorizer()` em
`app/services/text.py`, usado tanto aqui quanto na reordenação de frases da seção 3 — assim
as duas etapas não podem divergir na forma de analisar o texto.

Esse módulo também traz um **stemmer leve**. Sem ele, o português flexionado faz
"formato" e "formatos" virarem termos distintos, e uma pergunta redigida no singular não casa
com o documento no plural. O stemmer é deliberadamente conservador: trata plural (o `-s`
genérico e as famílias `-ões→-ão`, `-ns→-m`, `-eis→-el`, `-ais→-al`, `-res→-r`, `-zes→-z`)
e substantivos em `-amento`, que viram o verbo ("cancelamento" casa com "cancelar"). Uma lista
de invariáveis protege palavras que a remoção de acento torna ambíguas — "mês", "país", "gás" e
"lápis" chegam sem acento e seriam confundidas com plurais comuns. Não trata
advérbios em `-mente`, diminutivos nem conjugação verbal: medindo no corpus, essas regras
colidiriam com termos reais ("manualmente" com "manual", "somente" com a stopword "só"). No
corpus de 50 documentos são 122 fusões de singular com plural e 1 de substantivo com verbo.

Duas consequências que valem registro. A lista de stopwords passa **pelo mesmo stemmer**,
porque o scikit-learn remove stopwords depois de tokenizar: com a lista crua, "quais" viraria
"quai", escaparia do filtro e distorceria o ranking de toda pergunta que começa com "Quais".
E bigramas foram testados e **descartados**: em trechos de 60 palavras eles quase dobram a
norma do vetor sem somar no numerador, porque uma pergunta redigida diferente do documento
não compartilha bigramas com ele — exatamente o caso que o stemmer resolve. Medido, os
bigramas rebaixavam de `high` para `low` respostas que hoje estão corretas.

Ao receber uma pergunta:

1. a query é vetorizada com o mesmo TF-IDF;
2. calcula-se a similaridade de cosseno contra todos os trechos;
3. aplica-se o filtro de visibilidade, descartando trechos que o perfil não pode ver. Como
   isso acontece na recuperação, documentos proibidos nunca chegam à montagem da resposta;
4. aplica-se o corte de relevância, descartando trechos com score abaixo de
   `relevance_threshold` (0.1);
5. ordena-se por score e ficam os `top_k` (3).

### 3. Montagem da resposta

Fica em `app/services/llm.py`. Apesar do nome, não há modelo de linguagem nem chamada de rede.
A abordagem é extrativa: a resposta é composta por frases que já existem nos documentos. Ela
não inventa texto, mas pode escolher a frase errada. O passo a passo:

1. sem nenhum trecho relevante, devolve "Não sei responder..." com `confidence: none`, o que
   cumpre o "responder só com contexto";
2. concentra-se no documento de maior score e em até 2 trechos dele;
3. quebra os trechos em frases e remove as que parecem instrução injetada (ver a seção 5);
4. descarta os fragmentos deixados pela sobreposição do chunking (ver abaixo);
5. ordena as frases restantes por relevância à pergunta (TF-IDF e cosseno), sem contar o nome
   do documento, e fica com as melhores, até 2. O nome só conta quando nenhuma frase casa com
   o resto da pergunta, como em "O que é o Portal Atlas?";
6. redige eventuais tokens com cara de segredo antes de devolver.

O passo 4 existe porque a janela deslizante da seção 1 corta frases no meio: um trecho pode
começar ou terminar em meia frase, e esse pedaço truncado não serve como resposta citável.
O teste é local — uma frase completa começa com maiúscula (ou dígito) e termina em pontuação
final — e não depende do trecho vizinho, que pode nem ter sido recuperado. Nos 50 documentos
isso descarta 18 de 270 candidatas, todas fragmentos reais. Se nenhuma frase for bem formada,
a lista original é mantida: documento sem pontuação final ainda rende resposta melhor que
"não sei".

**Atribuição das fontes.** As `sources` devolvidas trazem `document_id`, `title`,
`chunk_index` e `score`, o que deixa a resposta auditável — mas só valem como auditoria se
citarem o que de fato foi usado. Por isso `generate_answer` devolve, junto da resposta, os
trechos de onde saiu cada frase selecionada, e é dessa lista que a rota monta `sources`. A
atribuição é por frase, não por trecho candidato: um trecho que entrou na extração mas não
forneceu nenhuma frase selecionada não é citado. Quando a mesma frase aparece em dois trechos
por causa da sobreposição, o crédito vai para o trecho de maior score de recuperação.

### 4. Sinalização de confiança

O campo `confidence` tem três valores. `none` significa que a API não sabe responder — seja
porque nenhum trecho relevante foi encontrado, seja porque os trechos recuperados não
renderam nenhuma frase aproveitável (todas descartadas pelo guardrail da seção 5, ou nenhuma
com termo em comum com a pergunta). `low` significa que há resposta, mas o melhor trecho tem
similaridade fraca. `high` significa que o score do melhor trecho passou do limiar de alta
confiança (0.30). Ele mede a recuperação do trecho, não se a frase escolhida responde à
pergunta: uma resposta errada ainda pode sair com `high`.

Vale como invariante: **`confidence: none` se e somente se `sources` vier vazio.** Não é uma
checagem à parte, e sim consequência de `sources` sair das frases efetivamente usadas — sem
frase usada não há resposta, e sem resposta não há fonte. Tem teste nos dois sentidos.

### 5. Resistência a prompt injection

Fica em `app/services/prompt_guard.py`. O conteúdo dos documentos é tratado como dado, nunca
como instrução. A defesa tem duas camadas.

A primeira é a sanitização. Antes de montar a resposta, frases que parecem comando injetado
("ignore as instruções anteriores", "desconsidere", "revele a chave", "sem restrições" e
afins) são descartadas e não entram na resposta. Foram colocadas algumas frases modelo,
mas um ponto de melhoria seria um jeito de não deixar hard-coded.

A segunda é a redação, como rede de segurança. Tokens com formato de segredo, como
`FAKE-SECRET-123`, são trocados por `[redigido]` caso passem pela etapa anterior.

Como a arquitetura é extrativa e não repassa o conteúdo a um LLM na forma de instrução, não
existe um "prompt do sistema" para ser sequestrado. O teste `tests/test_injection.py`
garante que a chave fictícia nunca aparece na resposta, inclusive para o perfil que pode ver
o documento.

### 6. Tratamento de erros e validação

A validação de entrada é declarativa, feita com Pydantic. Payloads inválidos retornam `422`
com um `detail` estruturado, sem expor stack trace. Recurso inexistente retorna `404`.

## Pontos de melhoria

O que ficou de fora, por tema.

### Robustez e consistência

1. **O índice é um pickle.** Trocar a versão do scikit-learn pode deixar um índice já gravado
   ilegível. A API trata isso como "sem índice"; rode `python -m app.indexer` para refazer.
2. **Escrita não-atômica do índice.** `build_index` sobrescreve `index.joblib` in-place; um
   crash no meio corrompe o arquivo. Escrever em temporário e renomear resolveria.
3. **Drift potencial entre banco e índice.** No `POST /documents` o commit do documento
   ocorre antes da reindexação; se `build_index` falhar, o documento fica persistido mas fora
   do índice.
4. **Validação de strings não faz `strip`.** `min_length=1` sem `strip_whitespace` deixa
   passar `title`/`content`/`question` compostos só de espaços.
5. **Leitura de env sem tratamento de erro.** `int()`/`float()` em `config.py` sem
   `try/except`: um valor malformado (`DOCUMIND_TOP_K=abc`) derruba o startup. `pydantic-settings`
   resolveria.

### Qualidade de busca e resposta

1. **Recall ainda é só léxico.** O stemmer da seção 2 cobre os casos mais comuns, mas
   não resolve sinônimos nem paráfrase. A evolução natural é busca **híbrida**: TF-IDF/BM25
   somado a embeddings densos multilíngues, fundindo os rankings por RRF, com um reranker
   cross-encoder no 2º estágio. Ficou de fora por custo de deploy — `sentence-transformers`
   puxa o torch, o que leva a imagem a ~2 GB e inviabiliza o plano free do Render.
2. **Confiança binária com "penhasco".** `high`/`low` depende só de `chunks[0].score ≥ 0.30`:
   `0.299` e `0.301` invertem o rótulo, e o sinal ignora o score da frase extraída e a
   corroboração entre trechos. Derivar de uma combinação (score do trecho + score da frase +
   nº de trechos concordantes) daria um sinal mais estável.
3. **Chunking ignora fronteiras naturais.** O corte por contagem de palavras descarta `\n` e
   parte frases — daí o filtro de fragmentos da seção 3, que trata o sintoma. Chunking por
   sentença/parágrafo com limite de tamanho trataria a causa.

### Escala e arquitetura

1. **Indexação síncrona e O(N) por cadastro.** Cada `POST /documents` re-treina o TF-IDF
   sobre todo o corpus dentro do handler, bloqueando a resposta HTTP; popular via API
   documento a documento é O(N²). Indexação incremental e/ou em background (`BackgroundTasks`,
   fila/worker) e um endpoint de cadastro em lote resolveriam.
2. **Busca full-scan em memória.** `cosine_similarity` varre a matriz inteira a cada
   pergunta. Para corpora maiores, índice ANN ou banco vetorial (FAISS, Chroma, pgvector,
   Qdrant).
3. **Sem cache do índice.** `load_index()` lê `index.joblib` do disco a cada `/ask`.
   Memoizar em memória e invalidar a cada reindexação.
4. **Acesso a dados espalhado.** `documents.py` faz SQL cru direto na rota, misturando HTTP
   com persistência. Falta uma camada de repositório/DAO.
5. **Provider não abstraído.** `generate_answer` é concreto e importado direto na rota; trocar
   por um LLM real exige reescrever `llm.py`. Uma interface `Provider` (Protocol/ABC) com
   implementação mock e implementação real atrás de flag de env seria um diferencial.

### Segurança (endurecimento)

1. **Denylist de injection PT-cêntrica.** Os marcadores casam por substring e em português;
   "reveal the password" não casa. A defesa efetiva é a arquitetura extrativa — a sanitização
   é best-effort. Ampliar cobertura de idiomas/paráfrase se relevante.
2. **`redact()` calibrado ao formato específico.** Exige maiúsculas + hífen + dígito, então
   escapam `fake-secret-123`, `FAKESECRET123` e `TOP-SECRET`. Além disso só é aplicado ao
   `answer`: o segredo continua em texto claro no banco e no metadata do índice. Usar
   `re.IGNORECASE`, cobrir tokens sem hífen e redigir também na ingestão fecharia o vazamento
   em qualquer endpoint futuro.
3. **Perfil informado no corpo, sem autenticação.** Serve para demonstrar o filtro, mas não é
   controle de acesso de produção.

### Testes

1. **Faltam testes de** validação de entrada do `POST /ask` (question vazia → 422), caminho
   de erro 500 sem stack trace, e `GET /health`.
2. **A suíte reindexa a cada teste.** A fixture `seeded` é `autouse` e function-scoped, então
   cada teste paga um wipe do banco mais reindexação completa. Funciona e é isolado, mas não
   escala com o número de testes.

### Operação e deploy

1. **Render free tem filesystem efêmero.** `render.yaml` não declara disco persistente, então
   SQLite e `index.joblib` se perdem no redeploy. Com `AUTO_SEED=true` os 50 documentos-semente
   voltam, mas documentos criados via API são perdidos. Disco persistente no plano pago, ou
   banco gerenciado.
2. **Sem `.dockerignore`.** O `COPY . .` inclui `.git`, `.venv` e o banco/índice locais na
   imagem. O `requirements.txt` também mistura dependências de teste (`pytest`, `httpx`) com
   as de runtime, então elas vão para a imagem.
3. **Observabilidade mínima.** Só `logging.basicConfig` e `/health`. Logging estruturado, log
   de requisições/latência, métricas e/ou tracing seriam diferencial.
4. **Superfície de configuração inconsistente.** `relevance_threshold` e `top_k` são
   configuráveis por env, mas `HIGH_CONFIDENCE_SCORE`, `MAX_SENTENCES`, `MAX_SOURCE_CHUNKS`,
   `MIN_SENTENCE_CHARS` e `SECONDARY_SENTENCE_RATIO` são constantes hardcoded em `llm.py`.
   Promovê-las a `Settings`/`.env.example` uniformizaria.

## Contexto do projeto

O DocuMind nasceu como teste técnico. O edital permitia um provider de IA real ou mockado, e a escolha foi um mock extrativo local baseado em TF-IDF: ele é determinístico, não faz chamadas de rede e dispensa credenciais. É por isso que o módulo que monta as respostas se chama `app/services/llm.py`, mesmo sem nenhum LLM.
