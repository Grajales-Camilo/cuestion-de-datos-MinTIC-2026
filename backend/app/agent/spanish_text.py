"""Texto en español reducido a palabras comparables.

Cada función conserva algo distinto; usar la equivocada cambia qué coincide:
`words_of` separa palabras sin artículos y `semantic_tokens` agrega además el
singular de cada plural.
"""

from __future__ import annotations

import re
import unicodedata

SPANISH_MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}

_STOPWORDS = frozenset({"a", "al", "de", "del", "e", "el", "en", "la", "las", "los", "o", "y"})


def fold_text(value: str) -> str:
    """Sin mayúsculas ni tildes, conservando signos y espacios."""

    return "".join(
        character
        for character in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(character)
    )


def normalized_phrase(value: str) -> str:
    """Como `fold_text`, pero solo ASCII (sin "¿") y con espacios simples."""

    return " ".join(
        unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode().split()
    )


def semantic_tokens(value: str) -> set[str]:
    """Tokeniza y agrega, ADEMÁS del token literal, su variante singular.

    Hallazgo real (T-617B-C13-D5, pilot-018-transporte-ferreo/pilot-019-
    trafico-portuario, golden-v2): el plural español en "-es" ("concesiones"
    -> "concesion", "operadores" -> "operador", "sociedades" -> "sociedad")
    no se reduce quitando una sola "s" final -- eso solo cubre el plural
    regular en "-s" ("departamentos" -> "departamento"). Sin esto, ninguna
    función de coincidencia léxica (`normalize_lookup_output_columns` entre
    otras) reconocía "¿Qué concesiones y operadores...?"/"¿Qué sociedades
    portuarias...?" como referidas a las columnas `concesion`/`operador`/
    `sociedad_portuaria`, y el LOOKUP terminaba sin esas dimensiones.

    Se AGREGA el token singular sin retirar el original (nunca se pierde una
    coincidencia que ya funcionaba); el umbral de longitud evita strings
    cortos ambiguos.
    """

    plain = unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
    raw_tokens = set(re.findall(r"[a-z0-9]+", plain))
    tokens = set(raw_tokens)
    for token in raw_tokens:
        if token.endswith("es") and len(token) > 5:
            tokens.add(token[:-2])
        elif token.endswith("s") and len(token) > 4:
            tokens.add(token[:-1])
    return tokens


def words_of(value: str) -> frozenset[str]:
    """Palabras tal como están escritas, sin artículos ni preposiciones."""

    plain = unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
    return frozenset(re.findall(r"[a-z0-9]+", plain)) - _STOPWORDS


def spanish_month_number(value: str) -> int | None:
    """Mes nombrado por `value`, o ``None`` si no es solo un nombre de mes."""

    return SPANISH_MONTHS.get(normalized_phrase(value))
