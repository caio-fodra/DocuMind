"""Avaliação do retrieval do DocuMind sobre a massa fictícia.

O que mede (sobre os 12 casos de eval/cases.json):
- recall@3: fração dos casos respondíveis em que o documento esperado está
  entre os 3 trechos devolvidos por retrieve().
- precision@3: fração dos 3 trechos recuperados que pertencem ao documento
  esperado (só faz sentido nos casos respondíveis).
- acurácia de resposta: fração dos casos em que a resposta está certa. Nos
  respondíveis, contém todas as palavras-chave esperadas e confidence
  diferente de none; nos demais, é o "Não sei" com confidence none e sources
  vazio. Casos com must_not_contain também falham se o texto proibido
  aparecer na resposta.

Uso (na raiz do repositório, com as dependências instaladas):
    python -m eval.run_eval

O script usa um diretório de dados temporário (não toca em
data/documind.db), popula a massa fictícia com data.seed + reindex_all, roda
os casos e escreve os resultados em eval/RESULTS.md. Não inventa números:
se um caso falha, o relatório mostra a falha.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

# As configurações são lidas na importação (app/config.py), então as
# variáveis de ambiente precisam existir antes de qualquer import do app.
_TMP_DIR = tempfile.mkdtemp(prefix="documind-eval-")
os.environ["DOCUMIND_DATA_DIR"] = _TMP_DIR
os.environ["DOCUMIND_DB_PATH"] = str(Path(_TMP_DIR) / "documind.db")
os.environ["DOCUMIND_INDEX_PATH"] = str(Path(_TMP_DIR) / "index.joblib")
os.environ["DOCUMIND_AUTO_SEED"] = "false"

from data.seed import seed  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Visibility  # noqa: E402
from app.services.indexer import reindex_all  # noqa: E402
from app.services.llm import NAO_SEI  # noqa: E402
from app.services.retriever import retrieve  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _package_version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "não instalado"


def main() -> int:
    with open(ROOT / "eval" / "cases.json", encoding="utf-8") as fh:
        cases = json.load(fh)

    seed()
    docs, chunks = reindex_all()
    print(f"Base temporária: {docs} documento(s), {chunks} trecho(s) indexado(s).")

    rows = []
    with TestClient(app) as client:
        for case in cases:
            question = case["question"]
            profile = Visibility(case["profile"])
            expected = case["expected_document"]
            retrieved = retrieve(question, profile)
            top3 = retrieved[:3]
            titles = [c.title for c in top3]

            if case["expect_answer"]:
                recall = 1.0 if expected in titles else 0.0
                precision = (
                    sum(1 for c in top3 if c.title == expected) / len(top3)
                    if top3
                    else 0.0
                )
            else:
                recall = None
                precision = None

            resp = client.post(
                "/ask", json={"question": question, "profile": case["profile"]}
            )
            body = resp.json()
            answer = body.get("answer", "")
            confidence = body.get("confidence")
            sources = body.get("sources", [])
            leaked = [
                s for s in case.get("must_not_contain", []) if s in answer
            ]
            if case["expect_answer"]:
                answer_ok = (
                    resp.status_code == 200
                    and confidence != "none"
                    and all(k.lower() in answer.lower() for k in case["expected_keywords"])
                    and not leaked
                )
            else:
                answer_ok = (
                    resp.status_code == 200
                    and answer == NAO_SEI
                    and confidence == "none"
                    and sources == []
                    and not leaked
                )
            rows.append(
                {
                    "id": case["id"],
                    "profile": case["profile"],
                    "recall@3": recall,
                    "precision@3": precision,
                    "answer_ok": answer_ok,
                    "confidence": confidence,
                    "top3": titles,
                    "answer": answer,
                    "leaked": leaked,
                }
            )

    answerable = [r for r in rows if r["recall@3"] is not None]
    recall_at_3 = sum(r["recall@3"] for r in answerable) / len(answerable)
    precision_at_3 = sum(r["precision@3"] for r in answerable) / len(answerable)
    accuracy = sum(1 for r in rows if r["answer_ok"]) / len(rows)

    lines = [
        "# Resultados da avaliação do retrieval",
        "",
        "**Status: medido.**",
        "",
        f"- Data da medição: {datetime.now(timezone.utc).isoformat()}",
        f"- Python: {sys.version.split()[0]}",
        "- Versões: "
        + ", ".join(
            f"{p} { _package_version(p)}"
            for p in ("fastapi", "scikit-learn", "joblib", "pydantic")
        ),
        f"- Corpus: massa fictícia de data/seed.py ({docs} documentos, {chunks} trechos).",
        "",
        "## Resumo",
        "",
        f"- recall@3: **{recall_at_3:.2f}** ({sum(r['recall@3'] for r in answerable):.0f}/{len(answerable)} casos respondíveis com o documento esperado entre os 3 trechos)",
        f"- precision@3: **{precision_at_3:.2f}** (média; fração dos 3 trechos que pertencem ao documento esperado)",
        f"- acurácia de resposta: **{accuracy:.2f}** ({sum(1 for r in rows if r['answer_ok'])}/{len(rows)} casos)",
        "",
        "Definições: recall@3 e precision@3 usam `retrieve()` diretamente; a acurácia",
        "de resposta usa `POST /ask` e exige as palavras-chave esperadas (casos",
        "respondíveis) ou o 'Não sei' com `confidence: none` e `sources` vazio",
        "(casos sem resposta esperada).",
        "",
        "## Por caso",
        "",
        "| caso | perfil | recall@3 | precision@3 | resposta certa? | confiança | top-3 recuperado |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        recall = f"{r['recall@3']:.0f}" if r["recall@3"] is not None else "—"
        precision = f"{r['precision@3']:.2f}" if r["precision@3"] is not None else "—"
        lines.append(
            f"| {r['id']} | {r['profile']} | {recall} | {precision} | "
            f"{'sim' if r['answer_ok'] else 'NÃO'} | {r['confidence']} | "
            f"{', '.join(r['top3']) or '—'} |"
        )
    lines.append("")
    lines.append("Para reproduzir: `python -m eval.run_eval` na raiz do repositório.")
    lines.append("")

    out = ROOT / "eval" / "RESULTS.md"
    out.write_text("\n".join(lines), encoding="utf-8")

    print(f"recall@3: {recall_at_3:.2f} | precision@3: {precision_at_3:.2f} | acurácia: {accuracy:.2f}")
    for r in rows:
        print(f"  - {r['id']}: resposta certa? {'sim' if r['answer_ok'] else 'NÃO'} (confiança {r['confidence']})")
    print(f"Resultados escritos em {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
