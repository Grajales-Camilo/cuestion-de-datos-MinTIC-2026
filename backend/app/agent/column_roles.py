"""Qué representa cada columna de una fuente, según su nombre y su tipo.

Único lugar donde se decide si una columna es un año, un lugar, un código o
una medida. Los nombres de año son `YEAR_TOKENS`; `temporal_rank` e
`is_context_column` omiten `year` y `vigencia`, que no usaban.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.agent.query_plan import ColumnDataType, ColumnOption
from app.agent.spanish_text import semantic_tokens, words_of
from app.quality.claim_labels import YEAR_TOKENS, is_identifier_field_name, names_yearly_amount

_DATE_TYPES = frozenset({ColumnDataType.DATE, ColumnDataType.DATETIME})
#: Socrata escribe "año" como `a_o`.
_YEAR_FIELD_PREFIXES = ("a_o", "ano", "anio", "anno")


def column_tokens(column: ColumnOption) -> set[str]:
    """Palabras del nombre técnico y del visible, también en singular."""

    return semantic_tokens(f"{column.field_name} {column.display_name}")


def column_words(column: ColumnOption) -> frozenset[str]:
    """Palabras del nombre técnico y del visible, tal como están escritas."""

    return words_of(column.field_name.replace("_", " ")) | words_of(column.display_name)


# --- Tiempo -----------------------------------------------------------------

_MONTH_WORDS = frozenset({"mes", "month"})
_DATE_WORDS = frozenset({"fecha", "date", "dia", "semana", "periodo", "trimestre", "semestre"})


def is_year_column(column: ColumnOption) -> bool:
    if names_yearly_amount(column.field_name):
        return False
    return bool(column_words(column) & YEAR_TOKENS) or column.field_name.startswith("a_o")


def is_month_column(column: ColumnOption) -> bool:
    return bool(column_words(column) & _MONTH_WORDS)


def is_date_column(column: ColumnOption) -> bool:
    return column.data_type in _DATE_TYPES or bool(column_words(column) & _DATE_WORDS)


def is_temporal_column(column: ColumnOption) -> bool:
    return is_year_column(column) or is_month_column(column) or is_date_column(column)


_CUTOFF_PARTS = (
    ("year", YEAR_TOKENS),
    ("week", frozenset({"semana", "week"})),
    ("month", frozenset({"mes", "month"})),
    ("day", frozenset({"dia", "day"})),
    ("date", frozenset({"fecha", "date", "datetime", "timestamp"})),
)


def source_cutoff_part(column: ColumnOption) -> str | None:
    """Parte de una fecha que guarda la columna: year, week, month, day o date."""

    tokens = column_tokens(column)
    if names_yearly_amount(column.field_name):
        tokens -= YEAR_TOKENS
    for part, names in _CUTOFF_PARTS:
        if tokens & names:
            return part
    return "date" if column.data_type in _DATE_TYPES else None


def temporal_rank(column: ColumnOption) -> int | None:
    """Orden de granularidad temporal: año, mes, fecha; ``None`` si no aplica."""

    tokens = semantic_tokens(column.field_name)
    if tokens & {"ano", "anio", "anno"} or column.field_name.startswith(_YEAR_FIELD_PREFIXES):
        return 0
    if "mes" in tokens:
        return 1
    return 2 if "fecha" in tokens else None


# --- Lugares, entidades y códigos -------------------------------------------

_PLACE_WORDS = frozenset(
    {
        *("ciudad", "departamento", "departamentos", "depto", "dpto", "localidad", "mpio"),
        *("municipio", "municipios", "region", "territorio"),
    }
)
#: Columnas cuyo valor puede nombrar un lugar o una entidad sin repetir su texto.
_NAMING_WORDS = _PLACE_WORDS | frozenset(
    {"empresa", "entidad", "estacion", "institucion", "nombre", "organizacion", "sigla", "sujeto"}
)
_CODE_WORDS = frozenset({"cod", "codigo", "dane", "divipola", "id", "nit"})
_ENTITY_TOKENS = frozenset(
    {"entidad", "empresa", "institucion", "organismo", "organizacion", "sujeto"}
)
IDENTIFIER_TOKENS = frozenset({"codigo", "id", "identificador"})
#: Clases de institución: solas no dicen de cuál se trata.
GENERIC_ENTITY_TOKENS = frozenset(
    {
        "alcaldia",
        "contraloria",
        "ministerio",
        "instituto",
        "entidad",
        "empresa",
        "organismo",
        "institucion",
        "organizacion",
        "direccion",
        "secretaria",
        "agencia",
        "fondo",
        "unidad",
        "superintendencia",
        "corporacion",
        "comision",
        "consejo",
        "fiscalia",
        "gobernacion",
        "procuraduria",
        "tribunal",
    }
)


def is_place_column(column: ColumnOption) -> bool:
    return bool(column_words(column) & _PLACE_WORDS)


def is_naming_column(column: ColumnOption) -> bool:
    """Su valor puede nombrar un lugar o una entidad sin repetir el texto pedido."""

    return bool(column_words(column) & _NAMING_WORDS)


def is_code_column(column: ColumnOption) -> bool:
    return bool(column_words(column) & _CODE_WORDS)


def is_entity_column(column: ColumnOption) -> bool:
    """Requiere semántica institucional explícita, no basta con `nombre` solo.

    `nombre_producto`, `nombre_proyecto`, `nombre_indicador` o un nombre
    personal no deben clasificarse como columna de entidad: `nombre` por sí
    solo no distingue una razón social de cualquier otro campo etiquetado.
    """

    return bool(column_tokens(column) & _ENTITY_TOKENS)


def is_identifier_column(column: ColumnOption) -> bool:
    """Reconoce claves explícitas capaces de anclar una entidad por código."""

    return bool(column_tokens(column) & IDENTIFIER_TOKENS)


def dates_each(column: ColumnOption, noun: frozenset[str]) -> bool:
    """Le pone fecha a cada `noun` (`fecha_de_suspension`): cada fila es uno.

    Un código no basta: `id_empresa` se repite en cada suspensión de la empresa.
    """

    return bool(column_tokens(column) & noun) and is_date_column(column)


_CONTEXT_TOKENS = frozenset(
    {
        *("municipio", "departamento", "entidad", "empresa", "nombre", "codigo"),
        *("fecha", "estacion", "terminal", "ano", "anio", "anno", "mes"),
    }
)


def is_context_column(column: ColumnOption) -> bool:
    """Dice de quién, dónde o cuándo es una fila; acompaña al dato consultado."""

    return bool(column_tokens(column) & _CONTEXT_TOKENS) or column.field_name.startswith(
        _YEAR_FIELD_PREFIXES
    )


# --- Medidas ----------------------------------------------------------------

_RATE_TOKENS = frozenset({"tasa", "porcentaje"})
_NON_MEASURE_TOKENS = YEAR_TOKENS | frozenset(
    {
        "mes",
        "dia",
        "semana",
        "fecha",
        "codigo",
        "id",
        "identificador",
    }
)
GENERIC_QUANTITY_TOKENS = frozenset({"cantidad", "conteo", "total", "numero"})
_PLAIN_QUANTITY_RE = re.compile(r"(?:0|[1-9]\d*)(?:[.,]\d+)*")


def is_rate_column(column: ColumnOption) -> bool:
    """Tasa o porcentaje: sumarla nunca produce una tasa."""

    return bool(semantic_tokens(column.field_name) & _RATE_TOKENS)


def holds_quantities(column: ColumnOption) -> bool:
    """Columna numérica, o de texto cuyos ejemplos son todos cantidades.

    Muchas fuentes publican cifras como texto. Un cero inicial delata un código.
    """

    if column.data_type in {ColumnDataType.NUMBER, ColumnDataType.INTEGER}:
        return True
    return (
        column.data_type is ColumnDataType.TEXT
        and bool(column.sample_values)
        and all(_PLAIN_QUANTITY_RE.fullmatch(value.strip()) for value in column.sample_values)
    )


_FILING_NUMBER_RE = re.compile(r"(?:19|20)\d{2}\d{4,10}")


def _holds_filing_numbers(column: ColumnOption) -> bool:
    """Radicados como 2019000903: un año y un consecutivo de largo fijo."""

    values = {value.strip() for value in column.sample_values}
    return (
        len(values) > 1
        and len({len(value) for value in values}) == 1
        and all(_FILING_NUMBER_RE.fullmatch(value) for value in values)
    )


def is_measure_column(column: ColumnOption) -> bool:
    """Publica una cantidad, y no un código ni una parte de una fecha."""

    tokens = column_tokens(column)
    if names_yearly_amount(column.field_name):
        tokens -= YEAR_TOKENS
    return (
        holds_quantities(column)
        and not tokens & _NON_MEASURE_TOKENS
        and not is_identifier_field_name(column.field_name)
        and not _holds_filing_numbers(column)
    )


_COUNT_PREFIX_RE = re.compile(
    r"^(?:(?:numero|n_mero|cantidad|total|num|cant)_?|(?:no|nro)_)(?:de_)?(?=[a-z])"
)
_ACTION_ENDING_RE = re.compile(r"(?:ad[oa]s?|id[oa]s?|aron|ieron)$")
_MIN_ACTION_STEM = 5


def action_stems(words: Iterable[str]) -> set[str]:
    """Raíz común de "atendidos" y "atendieron"."""

    stems = {_ACTION_ENDING_RE.sub("", word) for word in words if _ACTION_ENDING_RE.search(word)}
    return {stem for stem in stems if len(stem) >= _MIN_ACTION_STEM}


def counts_action(column: ColumnOption, words: frozenset[str]) -> bool:
    """`no_sfv_asignados` cuenta lo que la pregunta dice que "se asignaron".

    Exige un plural: `numero_contrato` identifica uno, no cuenta varios.
    """

    counted = _COUNT_PREFIX_RE.sub("", column.field_name)
    if counted == column.field_name or not counted.endswith("s"):
        return False

    return bool(action_stems(counted.split("_")) & action_stems(words))


def is_generic_quantity_column(column: ColumnOption) -> bool:
    """`cantidad`, `numerocasos`...: una medida que no dice de qué."""

    if _COUNT_PREFIX_RE.sub("", column.field_name) in {"caso", "casos"}:
        return True
    tokens = column_tokens(column)
    return bool(tokens) and tokens <= GENERIC_QUANTITY_TOKENS
