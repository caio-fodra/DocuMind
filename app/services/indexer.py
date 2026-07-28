# Indexação com TF-IDF: chunking, persistência em disco e reindexação idempotente.

from __future__ import annotations

import logging
from typing import Any

import joblib

from app.config import settings
from data.database import get_connection
from app.services.chunking import chunk_text
from app.services.text import build_vectorizer

logger = logging.getLogger(__name__)


def reindex_document(document_id: int) -> int:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT content FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Documento {document_id} não encontrado")

        conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
        pieces = chunk_text(row["content"], settings.chunk_size, settings.chunk_overlap)
        conn.executemany(
            "INSERT INTO chunks (document_id, chunk_index, content) VALUES (?, ?, ?)",
            [(document_id, i, piece) for i, piece in enumerate(pieces)],
        )
        conn.commit()
        return len(pieces)
    finally:
        conn.close()


def build_index() -> int:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT c.id AS chunk_id, c.document_id, c.chunk_index, c.content,
                   d.title, d.visibility, d.category
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            ORDER BY c.document_id, c.chunk_index
            """
        ).fetchall()
    finally:
        conn.close()

    settings.index_path.parent.mkdir(parents=True, exist_ok=True)

    if not rows:
        if settings.index_path.exists():
            settings.index_path.unlink()
        return 0

    corpus = [r["content"] for r in rows]
    vectorizer = build_vectorizer()
    matrix = vectorizer.fit_transform(corpus)

    metadata = [
        {
            "chunk_id": r["chunk_id"],
            "document_id": r["document_id"],
            "chunk_index": r["chunk_index"],
            "title": r["title"],
            "visibility": r["visibility"],
            "category": r["category"],
            "content": r["content"],
        }
        for r in rows
    ]

    joblib.dump(
        {"vectorizer": vectorizer, "matrix": matrix, "metadata": metadata},
        settings.index_path,
    )
    return len(rows)


def load_index() -> dict[str, Any] | None:
    if not settings.index_path.exists():
        return None
    try:
        return joblib.load(settings.index_path)
    except Exception:
        # O pickle guarda o tokenizer por referência ("app.services.text.tokenize"),
        # então um índice antigo pode ficar ilegível se o módulo mudar de nome.
        # Melhor degradar para "sem índice" — e retrieve() já trata None — do que
        # devolver 500 no /ask. Reindexe com `python -m app.indexer`.
        logger.warning(
            "Índice em %s ilegível; tratando como ausente. Reindexe.",
            settings.index_path,
            exc_info=True,
        )
        return None


def reindex_all() -> tuple[int, int]:
    conn = get_connection()
    try:
        doc_ids = [r["id"] for r in conn.execute("SELECT id FROM documents ORDER BY id")]
    finally:
        conn.close()

    for doc_id in doc_ids:
        reindex_document(doc_id)
    indexed = build_index()
    return len(doc_ids), indexed
