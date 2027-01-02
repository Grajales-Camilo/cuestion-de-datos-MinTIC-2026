"""Redacción determinista de una cifra verificada, lista para un documento.

El LLM no interviene: la frase sale del plan ya validado (operación, filtros y
agrupación) y de lo que la fuente publica sobre la columna. Si alguna condición
de la consulta no se sabe redactar, no hay frase: omitirla haría decir a la
cifra algo que la consulta no respalda (RF-208).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from app.agent.plan_validator import ValidatedFilter, ValidatedQueryPlan
from app.agent.query_plan import FilterOperator, QueryOperation
from app.agent.spanish_text import words_of
from app.quality.claim_labels import humanize_field_name, is_year_field_name

_MAX_INDICATOR_CHARS = 140
_YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")
#: De lo particular a lo general: "en Medellín, Antioquia". Solo nombres que
#: dicen el lugar sin más: "municipio_residencia" debe conservar su etiqueta.
_PLACE_FIELDS = (
    frozenset(
        {
            "municipio",
            "municipios",
            "mpio",
            "ciudad",
            "nombre_municipio",
            "nombre_del_municipio",
            "nombremunicipio",
            "nom_municipio",
        }
    ),
    frozenset(
        {
            "departamento",
            "departamentos",
            "departamen",
            "depto",
            "dpto",
            "nombre_departamento",
            "nombre_del_departamento",
            "nombredepartamento",
            "nom_departamento",
        }
    ),
)
_OPERATION_PHRASES = {
    QueryOperation.AVG: "el promedio de",
    QueryOperation.SUM: "la suma de",
    QueryOperation.MIN: "el valor mínimo de",
    QueryOperation.MAX: "el valor máximo de",
    QueryOperation.LOOKUP: "el valor de",
}
_SHORT_OPERATION = {
    QueryOperation.AVG: "promedio",
    QueryOperation.SUM: "suma",
    QueryOperation.MIN: "mínimo",
    QueryOperation.MAX: "máximo",
}
_COUNT_INDICATOR = "Número de registros"


@dataclass(frozen=True)
class ClaimPresentation:
    #: Texto que precede a la cifra. La frase completa es `lead` +
    #: `display_value` + "."; así la cifra nunca se busca dentro de la prosa.
    lead: str
    indicator: str
    conditions: tuple[tuple[str, str], ...]

    def as_dict(self) -> dict[str, object]:
        return {
            "lead": self.lead,
            "indicator": self.indicator,
            "conditions": [{"label": label, "value": value} for label, value in self.conditions],
        }


#: Así empieza una definición ("Es la relación entre..."), que no es un nombre.
_DEFINITION_RE = re.compile(
    r"(?:es|son|se|corresponde|indica|identifica|muestra|contiene|representa|hace|mide)\b",
    re.IGNORECASE,
)


def _naming_sentence(description: str | None, display_name: str | None) -> str | None:
    """Primera frase de una descripción larga, si nombra lo mismo que la columna.

    "Tasa de deserción del sector oficial en media. Identifica..." dice más que
    `DESERCIÓN_MEDIA`, que además se puede leer como un promedio.
    """

    sentence, separator, _rest = " ".join((description or "").split()).partition(". ")
    names = words_of((display_name or "").replace("_", " "))
    if not separator or not names or _DEFINITION_RE.match(sentence):
        return None
    return sentence if names <= words_of(sentence) else None


def _indicator(field_name: str, texts: Mapping[str, tuple[str | None, str | None]]) -> str | None:
    description, display_name = texts.get(field_name, (None, None))
    for candidate in (description, _naming_sentence(description, display_name), display_name):
        text = " ".join((candidate or "").split()).rstrip(" .:")
        # Un número dentro del nombre se leería como otra cifra del resultado.
        if text and len(text) <= _MAX_INDICATOR_CHARS and not re.search(r"\d", text):
            return text
    return humanize_field_name(field_name)


def _join(values: tuple[str, ...]) -> str:
    return values[0] if len(values) == 1 else f"{', '.join(values[:-1])} y {values[-1]}"


def _year(value: str) -> str | None:
    text = value.strip().removesuffix(".0")
    return text if _YEAR_RE.match(text) else None


def _year_range(filters: list[ValidatedFilter]) -> tuple[str, str] | None:
    """Frase y valor de un periodo anual, o `None` si no es inequívoco."""

    bounds: dict[FilterOperator, tuple[str, ...]] = {}
    for item in filters:
        years = tuple(_year(value.value) for value in item.values)
        if item.operator in bounds or not years or None in years:
            return None
        bounds[item.operator] = tuple(year for year in years if year is not None)
    operators = set(bounds)
    if operators == {FilterOperator.BETWEEN}:
        start, end = bounds[FilterOperator.BETWEEN]
    elif operators == {FilterOperator.GTE, FilterOperator.LTE}:
        (start,), (end,) = bounds[FilterOperator.GTE], bounds[FilterOperator.LTE]
    elif operators in ({FilterOperator.EQ}, {FilterOperator.IN}):
        text = _join(next(iter(bounds.values())))
        return f"en {text}", text
    else:
        return None
    if start == end:
        return f"en {start}", start
    return f"entre {start} y {end}", f"{start} a {end}"


def build_claim_presentation(
    plan: ValidatedQueryPlan,
    *,
    operation: QueryOperation,
    field_name: str | None,
    row_dimensions: Mapping[str, object],
    column_texts: Mapping[str, tuple[str | None, str | None]],
) -> ClaimPresentation | None:
    """`row_dimensions` son los valores de agrupación de la fila del claim;
    `column_texts`, la descripción y el nombre visible de cada columna."""

    if operation is QueryOperation.COUNT:
        if field_name is not None:
            return None
        indicator, subject = _COUNT_INDICATOR, "el número de registros"
    else:
        if field_name is None or is_year_field_name(field_name):
            return None
        found = _indicator(field_name, column_texts)
        if found is None:
            return None
        indicator, subject = found, f"{_OPERATION_PHRASES[operation]} «{found}»"

    year_filters: dict[str, list[ValidatedFilter]] = {}
    exact: list[tuple[str, str]] = []
    for item in plan.filters:
        if item.field_name in row_dimensions:
            # El valor de la fila ya es más preciso que el filtro.
            continue
        if item.operator is FilterOperator.IS_NOT_NULL and item.field_name == field_name:
            continue
        if is_year_field_name(item.field_name):
            year_filters.setdefault(item.field_name, []).append(item)
        elif item.operator in (FilterOperator.EQ, FilterOperator.IN) and item.values:
            exact.append((item.field_name, _join(tuple(value.value for value in item.values))))
        else:
            return None

    period: tuple[str, str] | None = None
    for group in year_filters.values():
        if period is not None or (period := _year_range(group)) is None:
            return None
    for name, value in row_dimensions.items():
        if value is None or not str(value).strip():
            return None
        if is_year_field_name(name):
            year = _year(str(value))
            if year is None or period is not None:
                return None
            period = f"en {year}", year
        else:
            exact.append((name, str(value).strip()))

    places: list[tuple[int, str]] = []
    others: list[str] = []
    conditions: list[tuple[str, str]] = []
    seen: set[str] = set()
    for name, value in exact:
        label = humanize_field_name(name)
        if label is None or name in seen:
            return None
        seen.add(name)
        conditions.append((label, value))
        level = next((i for i, fields in enumerate(_PLACE_FIELDS) if name in fields), None)
        if re.search(r"\d", value):
            # Un código o un conteo no es el nombre de un lugar: "en 47675".
            level = None
        if level is None:
            others.append(f"con {label.lower()} «{value}»")
        else:
            places.append((level, value))
    if period is not None:
        conditions.append(("Periodo", period[1]))

    where = f" en {', '.join(value for _level, value in sorted(places))}" if places else ""
    extra = f" {_join(tuple(others))}" if others else ""
    lead = f"{subject}{where}{extra} fue de "
    if period is not None:
        lead = f"{period[0]}, {lead}"
    return ClaimPresentation(
        lead=lead[0].upper() + lead[1:],
        indicator=(
            f"{indicator} ({_SHORT_OPERATION[operation]})"
            if operation in _SHORT_OPERATION
            else indicator
        ),
        conditions=tuple(conditions),
    )
