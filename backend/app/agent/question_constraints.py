"""Lugar, periodo y entidad de la pregunta que la consulta debe conservar (RF-205/RF-211).

Un plan puede ser válido para el esquema y, aun así, responder otra pregunta:
contar toda la tabla cuando se pidió Amazonas, o dar la tasa del departamento
cuando se pidió un municipio. Aquí solo se detecta la **omisión**; un filtro
que no se sabe relacionar con la pregunta ("ICBF" guardado con su nombre
completo) cuenta a favor del plan, porque rechazarlo descartaría consultas
correctas.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.agent.llm_contracts import (
    _SOURCE_OBSERVATION_DATE_RE,
    EnumeratedPlanSelection,
    FilterChoice,
    IntentExtraction,
    _normalized_phrase,
)
from app.agent.query_plan import ColumnDataType, ColumnOption, DatasetOption

_STOPWORDS = frozenset({"a", "al", "de", "del", "e", "el", "en", "la", "las", "los", "o", "y"})
#: Palabras que dicen qué clase de lugar o entidad es, no cuál.
_GENERIC_WORDS = frozenset(
    {
        *("ciudad", "corregimiento", "departamento", "distrito", "municipio", "pais", "region"),
        *("rural", "territorio", "urbana", "urbano", "vereda", "zona"),
        *("colombia", "colombiano", "colombiana", "nacional", "nacion", "republica"),
    }
)
_YEAR_WORDS = frozenset({"ano", "anio", "anno", "year", "vigencia"})
_MONTH_WORDS = frozenset({"mes", "month"})
_DATE_WORDS = frozenset({"fecha", "date", "dia", "semana", "periodo", "trimestre", "semestre"})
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
_MONTHS = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre"
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_MONTH_RE = re.compile(rf"\b(?:{_MONTHS})\b")


def _words(value: str) -> frozenset[str]:
    plain = unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
    return frozenset(re.findall(r"[a-z0-9]+", plain)) - _STOPWORDS


def _name_words(value: str) -> frozenset[str]:
    return frozenset(word for word in _words(value) - _GENERIC_WORDS if len(word) > 1)


def _column_words(column: ColumnOption) -> frozenset[str]:
    return _words(column.field_name.replace("_", " ")) | _words(column.display_name)


def _is_year_column(column: ColumnOption) -> bool:
    return bool(_column_words(column) & _YEAR_WORDS) or column.field_name.startswith("a_o")


def _is_month_column(column: ColumnOption) -> bool:
    return bool(_column_words(column) & _MONTH_WORDS)


def _is_date_column(column: ColumnOption) -> bool:
    return column.data_type in {ColumnDataType.DATE, ColumnDataType.DATETIME} or bool(
        _column_words(column) & _DATE_WORDS
    )


def _is_temporal(column: ColumnOption) -> bool:
    return _is_year_column(column) or _is_month_column(column) or _is_date_column(column)


@dataclass(frozen=True)
class _Filters:
    """Filtros del plan vistos como texto, separados por lo que restringen."""

    temporal: tuple[ColumnOption, ...]
    names: tuple[tuple[frozenset[str], bool], ...]
    uses_code: bool
    values: frozenset[str]


def _read_filters(filters: Iterable[FilterChoice], columns: Sequence[ColumnOption]) -> _Filters:
    temporal: list[ColumnOption] = []
    names: list[tuple[frozenset[str], bool]] = []
    uses_code = False
    values: set[str] = set()
    for item in filters:
        column = columns[item.column_index]
        for value in item.values:
            values |= _words(value)
        if _is_temporal(column):
            temporal.append(column)
            continue
        naming = bool(_column_words(column) & _NAMING_WORDS)
        names.extend((words, naming) for value in item.values if (words := _name_words(value)))
        uses_code = uses_code or bool(
            _column_words(column) & _CODE_WORDS
            and any(character.isdigit() for value in item.values for character in value)
        )
    return _Filters(tuple(temporal), tuple(names), uses_code, frozenset(values))


def _omits_name(
    name: frozenset[str],
    filters: _Filters,
    question: frozenset[str],
    about: frozenset[str],
    *,
    only_naming_columns: bool = False,
) -> bool:
    """¿Ningún filtro nombra `name` ni puede ser otra forma de escribirlo?"""

    if name <= about or filters.uses_code:
        return False
    return not any(
        words <= name
        or name <= words
        or (not words & question and (naming or not only_naming_columns))
        for words, naming in filters.names
    )


def _requested_place(intent: IntentExtraction, question: frozenset[str]) -> str | None:
    """Parte más específica del lugar: "Remolino" en "Remolino, Magdalena"."""

    for part in re.split(r"[,()/;]", intent.territory or ""):
        if words := _name_words(part):
            return part.strip() if words <= question else None
    return None


def omitted_constraints(
    selection: EnumeratedPlanSelection,
    *,
    question: str,
    intent: IntentExtraction,
    dataset: DatasetOption,
) -> tuple[str, ...]:
    """Restricciones escritas en la pregunta que ninguna parte del plan aplica."""

    columns = dataset.columns
    question_words = _words(question)
    filters = _read_filters(selection.filters, columns)
    title = _words(f"{dataset.title} {dataset.publisher}")
    missing: list[str] = []

    place = _requested_place(intent, question_words)
    has_place_column = any(_column_words(column) & _PLACE_WORDS for column in columns)
    if place and _omits_name(
        _name_words(place),
        filters,
        question_words,
        title,
        only_naming_columns=has_place_column,
    ):
        missing.append(f"el lugar «{place}»")

    entity = (intent.entity or "").strip()
    position = question.casefold().find(entity.casefold()) if entity else -1
    written = question[position : position + len(entity)] if position >= 0 else ""
    if entity != place and any(character.isupper() for character in written):
        about = title.union(*(_column_words(column) for column in columns))
        words = _name_words(entity)
        if words and not words & about and _omits_name(words, filters, question_words, about):
            missing.append(f"la entidad «{entity}»")

    # "la fuente observada al 17 de junio" es el corte de la fuente, no un filtro.
    asked = _words(_SOURCE_OBSERVATION_DATE_RE.sub(" ", _normalized_phrase(question)))
    period = " ".join(sorted(_words(intent.period or "") & asked))
    shown = [columns[index] for index in selection.dimension_column_indexes]
    applied = (*filters.temporal, *(column for column in shown if _is_temporal(column)))
    years = set(_YEAR_RE.findall(period))

    def holds_year(column: ColumnOption) -> bool:
        return _is_year_column(column) or _is_date_column(column)

    # "2018 - 2024" en el título es la cobertura, no el año pedido.
    title_years = set(_YEAR_RE.findall(" ".join(title)))
    covered = filters.values | (title_years if len(title_years) == 1 else set())
    if years and not years & covered and not any(map(holds_year, applied)):
        if any(map(holds_year, columns)):
            missing.append(f"el periodo «{intent.period}»")
    elif (
        (month := _MONTH_RE.search(period))
        and month.group() not in filters.values
        and applied
        and all(_is_year_column(column) for column in applied)
        and any(_is_month_column(c) or _is_date_column(c) for c in columns if c not in applied)
    ):
        missing.append(f"el mes «{month.group()}»")
    return tuple(missing)


def restore_dropped_filters(
    selection: EnumeratedPlanSelection,
    proposed: Sequence[FilterChoice],
    *,
    question: str,
    dataset: DatasetOption,
) -> EnumeratedPlanSelection:
    """Recupera lo que el plan anterior filtraba y el nuevo olvidó.

    Tras explorar un valor se planea de nuevo y el modelo a veces conserva
    solo ese filtro. Se restauran los que escriben algo de la pregunta, salvo
    que el plan nuevo ya lo aplique en otra columna.
    """

    question_words = _words(question)
    columns = dataset.columns
    filtered = {item.column_index for item in selection.filters}
    applied = _read_filters(selection.filters, columns)
    restored = []
    for item in proposed:
        if item.column_index in filtered or not item.values:
            continue
        words = frozenset().union(*(_words(value) for value in item.values))
        column = columns[item.column_index]
        if _is_temporal(column):
            # Las fechas ISO no repiten el texto de la pregunta: basta el año.
            grounded = bool(words & question_words) or bool(set(_YEAR_RE.findall(question)) & words)
            replaced = any(
                _is_date_column(other) or _column_words(other) == _column_words(column)
                for other in applied.temporal
            )
        else:
            grounded = bool(words) and words <= question_words
            replaced = words <= applied.values
        if grounded and not replaced:
            restored.append(item)
    if not restored:
        return selection
    return selection.model_copy(update={"filters": (*selection.filters, *restored)})


def names_a_topic_value(
    question: str,
    *,
    intent: IntentExtraction,
    columns: Sequence[ColumnOption],
    observed: Iterable[tuple[int, Sequence[str]]],
) -> bool:
    """¿La fuente contiene, tal cual, algo específico por lo que se pregunta?

    Un valor de varias palabras escrito en la pregunta ("intoxicación por
    plaguicidas") prueba que la fuente trata del tema aunque su título sea
    genérico. Un lugar no lo prueba: está en casi cualquier tabla.
    """

    asked = _words(question) - _words(intent.territory or "")
    return any(
        len(words := _name_words(value)) >= 2 and words <= asked
        for index, values in observed
        if index < len(columns)
        and not _is_temporal(columns[index])
        and not _column_words(columns[index]) & _PLACE_WORDS
        for value in values
    )


def unconfirmed_years(
    question: str, *, dataset_name: str, soql: str | None, rows: object
) -> tuple[str, ...]:
    """Años pedidos que ni la consulta, ni sus filas, ni el título de la fuente mencionan."""

    asked = _SOURCE_OBSERVATION_DATE_RE.sub(" ", _normalized_phrase(question))
    shown = f"{soql} {rows} {dataset_name}"
    return tuple(year for year in dict.fromkeys(_YEAR_RE.findall(asked)) if year not in shown)
