from __future__ import annotations

import re
from dataclasses import dataclass

from sklearn.metrics.pairwise import cosine_similarity

from app.models import Confidence
from app.services.prompt_guard import redact, sanitize_sentences
from app.services.retriever import RetrievedChunk
from app.services.text import build_vectorizer

NAO_SEI = "Não sei responder com base nos documentos disponíveis."
HIGH_CONFIDENCE_SCORE = 0.30
MAX_SENTENCES = 2
MAX_SOURCE_CHUNKS = 2
MIN_SENTENCE_CHARS = 15
# Com o stemmer, o radical compartilhado entre pergunta e frase baixa o IDF do
# termo que discrimina a resposta, então a 2ª frase perde peso relativo. 0.5
# descartaria a frase que responde à pergunta-vitrine do README; 0.4 a mantém.
SECONDARY_SENTENCE_RATIO = 0.4

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")


# Resultado da montagem da resposta. `used_chunks` traz somente os trechos de onde
# saiu alguma frase selecionada — é a única base legítima para o campo `sources`
# da API. Em toda resposta "Não sei" vem vazio, por construção.
@dataclass(frozen=True)
class GeneratedAnswer:
    answer: str
    confidence: Confidence
    used_chunks: tuple[RetrievedChunk, ...]


def generate_answer(question: str, chunks: list[RetrievedChunk]) -> GeneratedAnswer:
    if not chunks:
        return GeneratedAnswer(NAO_SEI, Confidence.none, ())

    top_doc = chunks[0].document_id
    source_chunks = [
        c for c in chunks[:MAX_SOURCE_CHUNKS] if c.document_id == top_doc
    ]

    extracted, used_chunks = _extract_answer(question, source_chunks)
    answer = redact(extracted)
    if not answer.strip():
        return GeneratedAnswer(NAO_SEI, Confidence.none, ())

    confidence = (
        Confidence.high
        if chunks[0].score >= HIGH_CONFIDENCE_SCORE
        else Confidence.low
    )

    return GeneratedAnswer(answer, confidence, used_chunks)


def _split_sentences(text: str) -> list[str]:
    sentences = _SENTENCE_BOUNDARY.split(text.strip())
    return [s.strip() for s in sentences if len(s.strip()) >= MIN_SENTENCE_CHARS]


def _is_well_formed(sentence: str) -> bool:
    # A sobreposição do chunking corta frases pela metade, e um trecho começa ou
    # termina no meio de uma frase. O pedaço truncado não serve como resposta
    # citável: uma frase completa começa com maiúscula (ou dígito) e termina em
    # pontuação final. Vale por frase, sem depender do trecho vizinho — que pode
    # nem ter sido recuperado.
    return (sentence[0].isupper() or sentence[0].isdigit()) and sentence[-1] in ".!?"


def _extract_answer(
    question: str, chunks: list[RetrievedChunk]
) -> tuple[str, tuple[RetrievedChunk, ...]]:
    # Frases candidatas junto da origem de cada uma (posição em `chunks`).
    # sanitize_sentences() é um filtro frase a frase, então aplicá-lo por trecho
    # dá exatamente a mesma lista que aplicá-lo ao total concatenado.
    sentences: list[str] = []
    origins: list[int] = []
    for position, chunk in enumerate(chunks):
        for sentence in sanitize_sentences(_split_sentences(chunk.content)):
            sentences.append(sentence)
            origins.append(position)

    # Descarta os fragmentos de sobreposição. Se sobrar nada, mantém a lista
    # original: documento sem pontuação final ainda é melhor que "não sei".
    keep = [i for i, s in enumerate(sentences) if _is_well_formed(s)]
    if keep:
        sentences = [sentences[i] for i in keep]
        origins = [origins[i] for i in keep]

    if not sentences:
        return "", ()

    try:
        vectorizer = build_vectorizer()
        analyze = vectorizer.build_analyzer()
        title_terms = set(analyze(chunks[0].title))
        focus = " ".join(t for t in analyze(question) if t not in title_terms)
        matrix = vectorizer.fit_transform([question, focus, *sentences])
    except ValueError:
        return "", ()

    scores = cosine_similarity(matrix[1], matrix[2:])[0]
    if not scores.any():
        scores = cosine_similarity(matrix[0], matrix[2:])[0]
    ranked = sorted(range(len(sentences)), key=lambda i: scores[i], reverse=True)

    top_score = scores[ranked[0]]
    if top_score <= 0:
        return "", ()

    selected: list[str] = []
    used: set[int] = set()
    for i in ranked:
        if scores[i] <= 0:
            break
        if selected and scores[i] < SECONDARY_SENTENCE_RATIO * top_score:
            break
        sentence = sentences[i]
        if not any(sentence in chosen for chosen in selected):
            selected.append(sentence)
            # Atribuição por frase: o trecho só é citado se a frase veio dele.
            used.add(origins[i])
        if len(selected) >= MAX_SENTENCES:
            break

    # `chunks` já chega ordenado por score de recuperação (desc), então ordenar
    # pelas posições preserva essa ordem nas fontes devolvidas.
    return " ".join(selected), tuple(chunks[position] for position in sorted(used))
