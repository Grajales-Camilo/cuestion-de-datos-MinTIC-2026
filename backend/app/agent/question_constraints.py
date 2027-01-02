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
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.agent.column_roles import (
    column_words,
    is_code_column,
    is_date_column,
    is_month_column,
    is_naming_column,
    is_place_column,
    is_temporal_column,
    is_year_column,
)
from app.agent.llm_contracts import EnumeratedPlanSelection, FilterChoice, IntentExtraction
from app.agent.query_plan import ColumnDataType, ColumnOption, DatasetOption
from app.agent.question_reading import QuestionReading
from app.agent.spanish_text import SPANISH_MONTHS, normalized_phrase, semantic_tokens, words_of

#: Palabras que dicen qué clase de lugar o entidad es, no cuál.
_GENERIC_WORDS = frozenset(
    {
        *("ciudad", "corregimiento", "departamento", "distrito", "municipio", "pais", "region"),
        *("rural", "territorio", "urbana", "urbano", "vereda", "zona"),
        *("colombia", "colombiano", "colombiana", "nacional", "nacion", "republica"),
    }
)
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_MONTH_RE = re.compile(rf"\b(?:{'|'.join(SPANISH_MONTHS)})\b")


def _name_words(value: str) -> frozenset[str]:
    return frozenset(word for word in words_of(value) - _GENERIC_WORDS if len(word) > 1)


def _initials(value: str) -> str:
    """"Universidad Pedagógica y Tecnológica de Colombia" se cita como "UPTC"."""

    words = [word for word in re.findall(r"[a-z0-9]+", normalized_phrase(value)) if words_of(word)]
    return "".join(word[0] for word in words) if len(words) >= 3 else ""


def _source_is_about(name: str, dataset: DatasetOption) -> bool:
    """¿Título o publicador nombran `name` con su sigla o con las palabras unidas?"""

    written = words_of(f"{dataset.title} {dataset.publisher}")
    initials = _initials(dataset.publisher)
    if _initials(name) in written or (initials and initials == normalized_phrase(name)):
        return True
    # "nortedesantander" en el correo del publicador. Una sola palabra no basta:
    # "Santander" también está dentro.
    joined = re.sub(r"[^a-z0-9]", "", normalized_phrase(name))
    return len(_name_words(name)) > 1 and any(joined in word for word in written)


def _spells_out(acronym: str, text: str) -> bool:
    """¿`text` desarrolla la sigla? "Enfermedad Diarreica Aguda" por "EDA"."""

    written = re.findall(r"[a-z0-9]+", normalized_phrase(text))
    main = [word for word in written if words_of(word)]
    return any(acronym in "".join(word[0] for word in words) for words in (written, main))


def _omitted_acronyms(
    filters: _Filters,
    *,
    question: QuestionReading,
    dataset: DatasetOption,
) -> tuple[str, ...]:
    """Siglas de la pregunta que ni la fuente ni los filtros recogen.

    "Desmovilizados de las FARC" en una fuente que no distingue grupos da el
    total de todos. Se acepta cualquier indicio de que la fuente la conoce.
    """

    columns = dataset.columns
    told_apart = any(is_naming_column(column) and not is_place_column(column) for column in columns)
    texts = [
        dataset.title,
        dataset.publisher,
        *(column.field_name.replace("_", " ") for column in columns),
        *(column.display_name for column in columns),
        *(column.description or "" for column in columns),
        # Con una columna que distingue nombres, citarla no es filtrarla.
        *(() if told_apart else (dataset.description or "",)),
    ]
    known = words_of(" ".join(texts))
    missing = []
    for acronym in question.acronyms:
        name = normalized_phrase(acronym)
        if any(name in word for word in known) or any(_spells_out(name, text) for text in texts):
            continue
        if _omits_name(frozenset({name}), filters, question.words, frozenset()):
            missing.append(acronym)
    return tuple(missing)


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
            values |= words_of(value)
        if is_temporal_column(column):
            temporal.append(column)
            continue
        naming = is_naming_column(column)
        names.extend((words, naming) for value in item.values if (words := _name_words(value)))
        uses_code = uses_code or bool(
            is_code_column(column)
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
    question: QuestionReading,
    intent: IntentExtraction,
    dataset: DatasetOption,
) -> tuple[str, ...]:
    """Restricciones escritas en la pregunta que ninguna parte del plan aplica."""

    columns = dataset.columns
    question_words = question.words
    filters = _read_filters(selection.filters, columns)
    title = words_of(f"{dataset.title} {dataset.publisher}")
    missing: list[str] = []

    place = _requested_place(intent, question_words)
    has_place_column = any(map(is_place_column, columns))
    if (
        place
        and not _source_is_about(place, dataset)
        and _omits_name(
            _name_words(place),
            filters,
            question_words,
            title,
            only_naming_columns=has_place_column,
        )
    ):
        missing.append(f"el lugar «{place}»")

    entity = (intent.entity or "").strip()
    position = question.text.casefold().find(entity.casefold()) if entity else -1
    written = question.text[position : position + len(entity)] if position >= 0 else ""
    if entity != place and any(character.isupper() for character in written):
        about = title.union(*(column_words(column) for column in columns))
        words = _name_words(entity)
        # Si ninguna columna distingue entidades, la descripción dice de cuál es.
        described = not any(map(is_naming_column, columns)) and words <= words_of(
            dataset.description or ""
        )
        if (
            words
            and not words & about
            and not described
            and not _source_is_about(entity, dataset)
            and _omits_name(words, filters, question_words, about)
        ):
            missing.append(f"la entidad «{entity}»")

    shown = [columns[index] for index in selection.dimension_column_indexes]
    tells_apart = any(
        column.data_type is ColumnDataType.TEXT
        and not (is_place_column(column) or is_temporal_column(column) or is_code_column(column))
        for column in shown
    )
    # Si cada fila dice de quién es, no hay un total que confunda.
    missing.extend(
        f"la sigla «{acronym}»"
        for acronym in _omitted_acronyms(filters, question=question, dataset=dataset)
        if not tells_apart and not any(acronym in text for text in missing)
    )

    # "la fuente observada al 17 de junio" es el corte de la fuente, no un filtro.
    asked = words_of(question.phrase_without_cutoffs)
    period = " ".join(sorted(words_of(intent.period or "") & asked))
    applied = (*filters.temporal, *(column for column in shown if is_temporal_column(column)))
    years = set(_YEAR_RE.findall(period))

    def holds_year(column: ColumnOption) -> bool:
        return is_year_column(column) or is_date_column(column)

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
        and all(is_year_column(column) for column in applied)
        and any(is_month_column(c) or is_date_column(c) for c in columns if c not in applied)
    ):
        missing.append(f"el mes «{month.group()}»")
    return tuple(missing)


def restore_dropped_filters(
    selection: EnumeratedPlanSelection,
    proposed: Sequence[FilterChoice],
    *,
    question: QuestionReading,
    dataset: DatasetOption,
) -> EnumeratedPlanSelection:
    """Recupera lo que el plan anterior filtraba y el nuevo olvidó.

    Tras explorar un valor se planea de nuevo y el modelo a veces conserva
    solo ese filtro. Se restauran los que escriben algo de la pregunta, salvo
    que el plan nuevo ya lo aplique en otra columna.
    """

    question_words = question.words
    columns = dataset.columns
    filtered = {item.column_index for item in selection.filters}
    applied = _read_filters(selection.filters, columns)
    restored = []
    for item in proposed:
        if item.column_index in filtered or not item.values:
            continue
        words = frozenset().union(*(words_of(value) for value in item.values))
        column = columns[item.column_index]
        if is_temporal_column(column):
            # Las fechas ISO no repiten el texto de la pregunta: basta el año.
            grounded = bool(words & question_words) or bool(
                set(_YEAR_RE.findall(question.text)) & words
            )
            replaced = any(
                is_date_column(other) or column_words(other) == column_words(column)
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
    question: QuestionReading,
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

    asked = question.words - words_of(intent.territory or "")
    return any(
        len(words := _name_words(value)) >= 2 and words <= asked
        for index, values in observed
        if index < len(columns)
        and not is_temporal_column(columns[index])
        and not is_place_column(columns[index])
        for value in values
    )


def unconfirmed_years(
    question: QuestionReading, *, dataset_name: str, soql: str | None, rows: object
) -> tuple[str, ...]:
    """Años pedidos que ni la consulta, ni sus filas, ni el título de la fuente mencionan."""

    asked = question.phrase_without_cutoffs
    shown = f"{soql} {rows} {dataset_name}"
    return tuple(year for year in dict.fromkeys(_YEAR_RE.findall(asked)) if year not in shown)


def unapplied_conditions(
    question: QuestionReading,
    *,
    intent: IntentExtraction,
    source_text: str,
    soql: str | None,
    rows: object,
) -> tuple[str, ...]:
    """Calificadores de la pregunta que no dejaron rastro en la respuesta.

    Solo aplica a una cifra agregada: en un listado cada fila dice qué es. No
    se rechaza la consulta porque la fuente puede decirlo con otras palabras;
    se avisa. Lo que se cuenta, el lugar, la entidad y el periodo tienen sus
    propias reglas.
    """

    if not soql or not _AGGREGATE_RE.search(soql):
        return ()
    shown = semantic_tokens(f"{source_text} {soql} {rows}".replace("_", " "))
    elsewhere = question.counted_noun | semantic_tokens(
        f"{intent.territory or ''} {intent.entity or ''} {intent.period or ''}"
    )
    found = []
    for term in intent.administrative_terms:
        words = {word for word in _name_words(term) if len(word) >= 4}
        if (
            words
            and words <= question.words
            and not any(semantic_tokens(word) & elsewhere for word in words)
            and not any(
                word[:_STEM_LENGTH] in token for word in words for token in shown if len(token) >= 4
            )
        ):
            found.append(term.strip())
    return tuple(dict.fromkeys(found))


#: "aprobados" y "aprobación" son la misma idea.
_STEM_LENGTH = 5
_AGGREGATE_RE = re.compile(r"\b(?:count|sum|avg|max|min)\s*\(", re.IGNORECASE)
