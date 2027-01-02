"""Filtros confrontados con los valores que la fuente tiene de verdad (RF-205)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.agent.llm_contracts import EnumeratedPlanSelection, FilterChoice
from app.agent.query_plan import FilterOperator, ScalarType
from app.agent.spanish_text import fold_text, spanish_month_number

#: Un nombre largo que solo difiere en una o dos letras es una errata; uno corto
#: puede ser otra entidad.
_MIN_MISSPELLED_LENGTH = 12
_MISSPELLING_RATIO = 0.94


@dataclass(frozen=True)
class ExploredColumnValues:
    column_index: int
    search_term: str
    values: tuple[str, ...]
    tool_calls: int = 1
    #: La fuente tiene más valores parecidos que los listados.
    truncated: bool = False


def needs_observed_values(item: FilterChoice) -> bool:
    """Solo EQ/IN sobre texto exigen un valor observado en la fuente (RF-205)."""

    return (
        item.value_type is ScalarType.TEXT
        and item.operator in {FilterOperator.EQ, FilterOperator.IN}
        and bool(item.values)
    )


def pending_exploration_filter(
    selection: EnumeratedPlanSelection,
    explored: tuple[ExploredColumnValues, ...],
) -> FilterChoice | None:
    """Siguiente filtro categórico cuyo valor falta confirmar en la fuente.

    Primero los exactos, que lo exigen; después los parciales, cuyo texto puede
    abarcar varias entidades ("COMFA" en COMFAMA y COMFANDI) o ninguna.
    """

    explored_indexes = {item.column_index for item in explored}
    pending = [item for item in selection.filters if item.column_index not in explored_indexes]
    return next(
        (item for item in pending if needs_observed_values(item)),
        next((item for item in pending if item.operator is FilterOperator.CONTAINS), None),
    )


def requires_exploration(
    selection: EnumeratedPlanSelection | None,
    explored: tuple[ExploredColumnValues, ...],
    *,
    budget_left: bool = True,
) -> bool:
    target = None if selection is None else pending_exploration_filter(selection, explored)
    # Un filtro parcial es válido sin explorar: solo se confirma si hay saldo.
    return target is not None and (budget_left or needs_observed_values(target))


def _names_whole_words(needle: str, value: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(fold_text(needle))}(?!\w)", fold_text(value)) is not None


def _spelling_with_accents(needle: str, values: list[str]) -> str:
    """`needle` con las tildes que la fuente le pone en alguno de sus valores.

    La consulta acepta cualquier letra donde hay tilde, así que esta grafía
    encuentra también los valores escritos sin ella.
    """

    folded = fold_text(needle)
    spelling = list(needle)
    for value in values:
        written = unicodedata.normalize("NFC", value)
        start = fold_text(written).find(folded)
        if start < 0 or not len(folded) == len(needle) or len(fold_text(written)) != len(written):
            continue
        for position, character in enumerate(written[start : start + len(needle)]):
            if spelling[position].casefold() == folded[position] != character.casefold():
                spelling[position] = character
    return "".join(spelling)


def confirm_partial_filter(item: FilterChoice, observed: ExploredColumnValues) -> FilterChoice:
    """Ajusta un `contains` a los valores que la fuente tiene de verdad.

    "COOPSUR" como texto parcial también suma "COOPSURESTE": si unos valores
    lo contienen como palabra completa y otros no, se piden solo los primeros.
    Si la fuente escribió el nombre con una errata, se usa su grafía.
    """

    needle = unicodedata.normalize("NFC", item.values[0].strip())
    containing = [value for value in observed.values if fold_text(needle) in fold_text(value)]
    if containing:
        whole = [value for value in containing if _names_whole_words(needle, value)]
        if observed.truncated or not whole or len(whole) == len(containing):
            spelling = _spelling_with_accents(needle, containing)
            return item if spelling == needle else item.model_copy(update={"values": (spelling,)})
        chosen = tuple(whole)
    else:
        close = [
            value
            for value in observed.values
            if len(needle) >= _MIN_MISSPELLED_LENGTH
            and SequenceMatcher(None, fold_text(needle), fold_text(value)).ratio()
            >= _MISSPELLING_RATIO
        ]
        if len(close) != 1:
            return item
        chosen = (close[0],)
    return item.model_copy(
        update={
            "operator": FilterOperator.EQ if len(chosen) == 1 else FilterOperator.IN,
            "value_type": ScalarType.TEXT,
            "values": chosen,
        }
    )


def write_filters_as_observed(
    selection: EnumeratedPlanSelection,
    explored: tuple[ExploredColumnValues, ...],
) -> EnumeratedPlanSelection:
    """Escribe cada filtro tal como aparece en la fuente.

    Un mismo valor puede estar guardado con varias grafías ("Sector Justicia"
    y "sector justicia"): quedarse con la primera omitía parte de las filas.
    """

    allowed = {item.column_index: item.values for item in explored}
    by_column = {item.column_index: item for item in explored}
    normalized = []
    for item in selection.filters:
        if item.operator is FilterOperator.CONTAINS and item.column_index in by_column:
            normalized.append(confirm_partial_filter(item, by_column[item.column_index]))
            continue
        observed_values = allowed.get(item.column_index)
        if not needs_observed_values(item) or not observed_values:
            normalized.append(item)
            continue
        values: list[str] = []
        for value in item.values:
            matches = [
                observed for observed in observed_values if fold_text(observed) == fold_text(value)
            ]
            if not matches and (month := spanish_month_number(value)) is not None:
                matches = [
                    observed
                    for observed in observed_values
                    if observed.isdecimal() and int(observed) == month
                ]
            values.extend(matches or [value])
        values = list(dict.fromkeys(values))
        operator = FilterOperator.IN if len(values) > 1 else item.operator
        normalized.append(item.model_copy(update={"values": tuple(values), "operator": operator}))
    # Un filtro confirmado que el modelo omite al replanificar se restaura solo
    # si el valor es inequívoco; elegir uno cualquiera respondía otra pregunta.
    normalized_indexes = {item.column_index for item in normalized}
    for item in explored:
        if item.column_index in normalized_indexes:
            continue
        exact = tuple(
            value for value in item.values if fold_text(value) == fold_text(item.search_term)
        )
        restored = exact or (item.values if len(item.values) == 1 else ())
        if restored:
            normalized.append(
                FilterChoice(
                    column_index=item.column_index,
                    operator=FilterOperator.EQ if len(restored) == 1 else FilterOperator.IN,
                    value_type=ScalarType.TEXT,
                    values=restored,
                )
            )
    return selection.model_copy(update={"filters": tuple(normalized)})


def validate_explored_filters(
    selection: EnumeratedPlanSelection,
    explored: tuple[ExploredColumnValues, ...],
) -> None:
    """Valida solo filtros categóricos EQ/IN que RF-205 manda observar.

    Comparaciones textuales como NE no usan el diccionario categórico y no
    deben consumir reparaciones ni bloquear una consulta verificable.
    """

    allowed = {item.column_index: {fold_text(value) for value in item.values} for item in explored}
    for item in selection.filters:
        if not needs_observed_values(item):
            continue
        values = allowed.get(item.column_index)
        if values is None:
            raise ValueError(f"column_index {item.column_index} requiere exploración")
        invalid = [value for value in item.values if fold_text(value) not in values]
        if invalid:
            raise ValueError(
                f"valores no observados para column_index {item.column_index}: {invalid}"
            )
