from __future__ import annotations

import pickle
import warnings

from app.services.text import (
    _INVARIANT_WORDS,
    PORTUGUESE_STOP_WORDS,
    build_vectorizer,
    stem,
    tokenize,
)

# Plurais regulares: cai na regra genérica "-s".
_REGULARES = {
    "formatos": "formato",
    "dias": "dia",
    "fases": "fase",
    "arquivos": "arquivo",
    "documentos": "documento",
    "chaves": "chave",
    "alertas": "alerta",
    "leis": "lei",
    "reis": "rei",
}

# Plurais irregulares: cada família tem regra própria, antes da genérica.
_IRREGULARES = {
    # -ns -> -m
    "homens": "homem",
    "bons": "bom",
    "imagens": "imagem",
    "mensagens": "mensagem",
    "fins": "fim",
    # -oes -> -ao
    "acoes": "acao",
    "versoes": "versao",
    "exportacoes": "exportacao",
    "informacoes": "informacao",
    "visoes": "visao",
    # -eis -> -el
    "papeis": "papel",
    "niveis": "nivel",
    "paineis": "painel",
    "disponiveis": "disponivel",
    "responsaveis": "responsavel",
    # -ais -> -al
    "canais": "canal",
    "materiais": "material",
    "gerais": "geral",
    "operacionais": "operacional",
    "semanais": "semanal",
    # -ois -> -ol
    "lencois": "lencol",
    # -is -> -il
    "perfis": "perfil",
    # -res -> -r
    "flores": "flor",
    "cores": "cor",
    "indicadores": "indicador",
    "anteriores": "anterior",
    # -zes -> -z
    "luzes": "luz",
    "vezes": "vez",
    "raizes": "raiz",
}

_NOMINALIZACOES = {
    "cancelamento": "cancelar",
    "cancelamentos": "cancelar",
    "processamento": "processar",
    "lamento": "lamento",
}

# Palavras que não podem ser tocadas: uma regra as levaria a colidir com outra
# palavra existente, ou o "s" final não é marca de plural.
_INVARIAVEIS = [
    "mes", "gas", "pais", "lapis", "tres", "mais", "seis", "atras", "dois",
    "depois", "cais", "pois", "status", "apenas", "virus", "onibus",
]

# Saídas sabidamente imprecisas, mas estáveis: o mesmo radical sai da pergunta e
# do documento, então a busca continua casando. Ficam fixadas de propósito, para
# qualquer edição futura nas regras aparecer como diff revisável.
_IMPRECISOES_ACEITAS = {
    "quais": "quai",       # é stopword, então é removida antes de pesar no score
    "uteis": "utei",       # não unifica com "util": ambiguidade -eis/-el vs -il
    "caracteres": "caracter",
    "faceis": "facel",
    "mares": "mar",
    "atlas": "atla",       # "Portal Atlas" -> estável nos dois lados
    "iris": "iri",         # "App Íris" -> estável nos dois lados
    "nimbus": "nimbu",
}


def test_stem_plurais_regulares():
    for token, expected in _REGULARES.items():
        assert stem(token) == expected, token


def test_stem_plurais_irregulares():
    for token, expected in _IRREGULARES.items():
        assert stem(token) == expected, token


def test_stem_nominalizacao_vira_verbo():
    for token, expected in _NOMINALIZACOES.items():
        assert stem(token) == expected, token


def test_stem_preserva_palavras_invariaveis():
    for token in _INVARIAVEIS:
        assert stem(token) == token, token
    # A lista inteira tem de ser ponto fixo, não só a amostra acima.
    for token in _INVARIANT_WORDS:
        assert stem(token) == token, token


def test_stem_nao_colide_palavras_distintas():
    for plural, outra in (("mes", "me"), ("pais", "pai"), ("seis", "sei"), ("cais", "cai")):
        assert stem(plural) != stem(outra), f"{plural} colidiu com {outra}"


def test_stem_imprecisoes_aceitas_sao_estaveis():
    for token, expected in _IMPRECISOES_ACEITAS.items():
        assert stem(token) == expected, token


def test_stem_e_idempotente():
    # Invariante que sustenta o "sem avisos": nenhuma substituição termina em "s",
    # então aplicar o stemmer duas vezes dá o mesmo resultado.
    todos = [
        *_REGULARES,
        *_IRREGULARES,
        *_NOMINALIZACOES,
        *_INVARIAVEIS,
        *_IMPRECISOES_ACEITAS,
        *PORTUGUESE_STOP_WORDS,
    ]
    for token in todos:
        radical = stem(token)
        assert stem(radical) == radical, token


def test_tokenize_aplica_stem_e_ignora_pontuacao():
    # tokenize() roda depois do preprocessor do sklearn, então recebe o texto já
    # em minúsculas e sem acento. Tokens de 1 caractere ("e") caem no padrão.
    assert tokenize("os formatos suportados sao pdf, docx e txt.") == [
        "os", "formato", "suportado", "sao", "pdf", "docx", "txt",
    ]


def test_analyzer_completo_minuscula_remove_acento_e_stopword():
    # Ponta a ponta: preprocessor (minúscula + acento) -> tokenize -> stopwords.
    analyzer = build_vectorizer().build_analyzer()
    assert analyzer("Quais FORMATOS são suportados?") == ["formato", "suportado"]


def test_build_vectorizer_nao_emite_avisos():
    # Trava duas decisões de uma vez: token_pattern=None (senão o sklearn avisa
    # que o padrão é ignorado) e a lista de stopwords stemizada (senão avisa que
    # as stopwords são inconsistentes com o preprocessing).
    with warnings.catch_warnings(record=True) as capturados:
        warnings.simplefilter("always")
        build_vectorizer().fit(
            ["Os formatos suportados são PDF e TXT.", "As exportações são CSV e JSON."]
        )
    assert [str(aviso.message) for aviso in capturados] == []


def test_build_vectorizer_unifica_singular_e_plural():
    vectorizer = build_vectorizer().fit(["os formatos suportados", "o formato aceito"])
    assert "formato" in vectorizer.vocabulary_
    assert "formatos" not in vectorizer.vocabulary_


def test_build_vectorizer_remove_stopword_flexionada():
    # "quais" só é filtrada porque a lista de stopwords também passou pelo stemmer.
    vectorizer = build_vectorizer().fit(["quais formatos o serviço aceita"])
    assert "quai" not in vectorizer.vocabulary_
    assert "quais" not in vectorizer.vocabulary_


def test_tokenize_e_picklavel():
    # O vetorizador ajustado é serializado em data/index.joblib, então o tokenizer
    # precisa ser função de módulo: lambda ou closure local quebrariam o pickle.
    vectorizer = build_vectorizer().fit(["os formatos suportados são PDF e TXT"])
    recarregado = pickle.loads(pickle.dumps(vectorizer))
    assert recarregado.vocabulary_ == vectorizer.vocabulary_
    assert recarregado.transform(["qual formato"]).shape == (1, len(vectorizer.vocabulary_))
