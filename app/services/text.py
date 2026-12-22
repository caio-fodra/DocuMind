# Processamento de texto compartilhado: stopwords, stemmer e a construção
# do TF-IDF. É o único ponto que monta o vetorizador, usado tanto na indexação
# (app/services/indexer.py) quanto na reordenação de frases (app/services/llm.py),
# então as duas etapas não podem divergir.

from __future__ import annotations

import re

from sklearn.feature_extraction.text import TfidfVectorizer

# Stopwords para reduzir ruído.
PORTUGUESE_STOP_WORDS = [
    "a", "ao", "aos", "aquela", "aquelas", "aquele", "aqueles", "aquilo", "as",
    "ate", "com", "como", "da", "das", "de", "dela", "delas", "dele", "deles",
    "depois", "do", "dos", "e", "ela", "elas", "ele", "eles", "em", "entre",
    "era", "eram", "essa", "essas", "esse", "esses", "esta", "estas", "este",
    "estes", "eu", "foi", "foram", "ha", "isso", "isto", "ja", "la", "lhe",
    "lhes", "mais", "mas", "me", "mesmo", "meu", "meus", "minha", "minhas",
    "muito", "na", "nao", "nas", "nem", "no", "nos", "nossa", "nossas", "nosso",
    "nossos", "num", "numa", "o", "os", "ou", "para", "pela", "pelas", "pelo",
    "pelos", "por", "qual", "quais", "quando", "que", "quem", "sao", "se",
    "sem", "sempre", "sendo", "ser", "seu", "seus", "so", "sob", "sobre", "sua",
    "suas", "tambem", "te", "tem", "tinha", "tu", "tua", "tuas", "um", "uma",
    "umas", "uns", "voce", "voces",
]

# Stemmer conservador de plural. Os tokens chegam já minúsculos e sem acento (o
# preprocessor do sklearn roda antes do tokenizer), então "papéis" chega como
# "papeis" e "não" como "nao". Sem acento não dá para distinguir o plural de
# "mês"/"país"/"gás" de um plural comum: daí a lista de invariáveis.
#
# INVARIANTE: nenhuma substituição termina em "s" e a função sai cedo quando o
# token não termina em "s" — logo stem(stem(t)) == stem(t). É isso que evita o
# aviso "stop_words may be inconsistent" do sklearn. Tem teste.

_MIN_AMENTO_LEN = 9
_MIN_LEN = 3  # tokens de até 3 letras nunca mudam ("mes", "gas", "nos", "uns")

# Invariáveis/ambíguas após remoção de acento: passam intactas porque uma regra
# as levaria a colidir com outra palavra ("pais"->"pai", "seis"->"sei").
_INVARIANT_WORDS = frozenset({
    "alias", "apenas", "apos", "atras", "atraves", "bonus", "cais", "campus",
    "demais", "depois", "dois", "ferias", "frances", "gas", "ingles", "jamais",
    "lapis", "mais", "mas", "menos", "mes", "oculos", "onibus", "pais", "pires",
    "pois", "portugues", "seis", "status", "tres", "virus",
})

# (sufixo, substituição, tamanho mínimo do prefixo restante). A ordem importa:
# as famílias específicas vêm antes do "-s" genérico.
_PLURAL_RULES: tuple[tuple[str, str, int], ...] = (
    ("oes", "ao", 2),  # exportacoes -> exportacao
    ("ns",  "m",  2),  # imagens -> imagem ; bons -> bom
    ("eis", "el", 3),  # niveis -> nivel ; papeis -> papel
    ("ais", "al", 3),  # canais -> canal
    ("ois", "ol", 3),  # lencois -> lencol
    ("is",  "il", 4),  # perfis -> perfil
    ("res", "r",  2),  # indicadores -> indicador ; flores -> flor
    ("zes", "z",  2),  # vezes -> vez ; luzes -> luz
    ("s",   "",   3),  # formatos -> formato ; leis -> lei
)


def stem(token: str) -> str:
    """Reduz plural e a nominalização -amento ao radical. Idempotente."""
    token = _singular(token)
    if token.endswith("amento") and len(token) >= _MIN_AMENTO_LEN:
        return token.removesuffix("mento") + "r"
    return token


def _singular(token: str) -> str:
    if len(token) <= _MIN_LEN or token in _INVARIANT_WORDS or not token.endswith("s"):
        return token
    for suffix, replacement, min_prefix in _PLURAL_RULES:
        if token.endswith(suffix) and len(token) - len(suffix) >= min_prefix:
            return token[: -len(suffix)] + replacement
    return token


_TOKEN_PATTERN = re.compile(r"(?u)\b\w\w+\b")  # mesmo default do sklearn


def tokenize(text: str) -> list[str]:
    # ATENÇÃO: esta função é serializada por referência dentro de
    # data/index.joblib (o pickle guarda "app.services.text.tokenize").
    # Renomear a função ou o módulo invalida índices já gravados: reindexe.
    return [stem(token) for token in _TOKEN_PATTERN.findall(text)]


# O sklearn remove as stopwords depois de tokenizar, então a lista precisa estar
# no mesmo formato que o tokenizer devolve. Com a lista crua, "quais" -> "quai"
# escaparia do filtro e distorceria o ranking.
_STEMMED_STOP_WORDS = sorted({stem(word) for word in PORTUGUESE_STOP_WORDS})


def build_vectorizer(ngram_range: tuple[int, int] = (1, 1)) -> TfidfVectorizer:
    """Único ponto de construção do TF-IDF (indexação e reordenação de frases)."""
    return TfidfVectorizer(
        strip_accents="unicode",
        stop_words=_STEMMED_STOP_WORDS,
        tokenizer=tokenize,
        token_pattern=None,  # sem isso o sklearn avisa que o padrão é ignorado
        ngram_range=ngram_range,
    )
