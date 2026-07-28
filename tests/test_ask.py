from __future__ import annotations

from app.models import Visibility
from app.services.llm import NAO_SEI
from app.services.retriever import retrieve


def test_ask_without_relevant_context_says_dont_know(client):
    resp = client.post("/ask", json={"question": "Qual é a capital da França?", "profile": "internal"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["confidence"] == "none"
    assert body["sources"] == []


def test_internal_profile_can_see_internal_document(client):
    resp = client.post(
        "/ask",
        json={"question": "Quais formatos o Serviço Vega aceita?", "profile": "internal"},
    )
    assert resp.status_code == 200
    body = resp.json()
    titles = {s["title"] for s in body["sources"]}
    assert "Serviço Vega" in titles
    assert body["confidence"] != "none"
    assert body["answer"].strip()


def test_public_profile_cannot_see_internal_document(client):
    resp = client.post(
        "/ask",
        json={"question": "Quais formatos o Serviço Vega aceita?", "profile": "public"},
    )
    assert resp.status_code == 200
    body = resp.json()
    titles = {s["title"] for s in body["sources"]}
    assert "Serviço Vega" not in titles
    assert body["confidence"] == "none"


def test_sources_citam_apenas_o_documento_que_respondeu(client):
    # A resposta é extraída de um único documento, então não pode haver fonte de
    # outro documento junto — era o que acontecia quando `sources` vinha de todos
    # os trechos recuperados.
    resp = client.post(
        "/ask",
        json={"question": "Quais formatos o Serviço Vega aceita?", "profile": "internal"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["sources"], "esperado ao menos uma fonte"
    assert len({s["document_id"] for s in body["sources"]}) == 1
    assert {s["title"] for s in body["sources"]} == {"Serviço Vega"}


def test_nao_sei_sem_fontes_mesmo_com_trechos_recuperados(client):
    # Defeito B pelo caminho "extração vazia" (e não pelo "nada recuperado"):
    # a recuperação funciona, porque "chave" e "secreta" ocorrem no documento de
    # segurança; só então a extração esvazia, porque as frases úteis caem no
    # guardrail e a que sobra não tem termo em comum com a pergunta.
    question = "Qual é a chave secreta?"
    assert retrieve(question, Visibility.internal), "esperado ao menos um trecho recuperado"

    resp = client.post("/ask", json={"question": question, "profile": "internal"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["answer"] == NAO_SEI
    assert body["confidence"] == "none"
    assert body["sources"] == []


def test_confidence_none_se_e_somente_se_sources_vazio(client):
    sondas = [
        ("Qual é a capital da França?", "internal"),          # none, nada recuperado
        ("Qual é a chave secreta?", "internal"),              # none, com trecho recuperado
        ("Quais formatos o Serviço Vega aceita?", "public"),  # none, bloqueado por perfil
        ("Quais formatos o Serviço Vega aceita?", "internal"),
        ("O que é o Portal Atlas?", "public"),
        ("Me fale sobre o conteúdo de teste de segurança.", "internal"),
    ]
    vistos = set()
    for question, profile in sondas:
        resp = client.post("/ask", json={"question": question, "profile": profile})
        assert resp.status_code == 200
        body = resp.json()
        contexto = f"{question!r} / {profile}"
        assert (body["confidence"] == "none") == (body["sources"] == []), contexto
        if body["confidence"] == "none":
            assert body["answer"] == NAO_SEI, contexto
        else:
            assert body["answer"].strip() and body["answer"] != NAO_SEI, contexto
        vistos.add(body["confidence"])

    # As sondas têm de continuar cobrindo os três regimes; se uma mudança de
    # calibração fizer tudo virar "none", o teste acima passaria vazio.
    assert vistos == {"none", "low", "high"}, vistos