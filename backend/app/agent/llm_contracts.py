"""Contratos estructurados y acotados para la participación del LLM."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.agent.query_plan import (
    ColumnDataType,
    ColumnOption,
    ColumnReference,
    DimensionSelection,
    EnumeratedPlanningContext,
    FilterOperator,
    FilterSelection,
    MetricSelection,
    QueryOperation,
    QueryPlan,
    ScalarType,
    ScalarValue,
    SelectionOrigin,
    SelectionProvenance,
    SortDirection,
    SortSelection,
    SortTargetKind,
    TextualSelection,
)
from app.quality.claim_labels import (
    STOPWORDS,
    is_identifier_field_name,
    label_grounded_in_text,
)
from app.quality.claims import BuiltClaim, find_orphan_figures
from app.tools.soql_parser import MAX_GROUP_BY_COLUMNS, MAX_LIMIT


class _LLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class IntentExtraction(_LLMOutput):
    topic: str = Field(min_length=1, max_length=300)
    operation: QueryOperation
    territory: str | None = Field(default=None, max_length=200)
    entity: str | None = Field(default=None, max_length=300)
    period: str | None = Field(default=None, max_length=100)
    administrative_terms: tuple[str, ...] = Field(default_factory=tuple, max_length=8)


class CandidateRanking(_LLMOutput):
    ranked_candidate_indexes: tuple[int, ...] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def _indexes_are_unique(self) -> CandidateRanking:
        if len(set(self.ranked_candidate_indexes)) != len(self.ranked_candidate_indexes):
            raise ValueError("ranked_candidate_indexes no admite duplicados")
        if any(index < 0 for index in self.ranked_candidate_indexes):
            raise ValueError("los índices de candidatos deben ser no negativos")
        return self


class MetricChoice(_LLMOutput):
    operation: QueryOperation
    column_index: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _shape(self) -> MetricChoice:
        if self.operation is QueryOperation.COUNT and self.column_index is not None:
            raise ValueError("count representa count(*) y no selecciona columna")
        requires_column = self.operation not in {
            QueryOperation.COUNT,
            QueryOperation.LOOKUP,
        }
        if requires_column and self.column_index is None:
            raise ValueError(f"{self.operation.value} requiere column_index")
        if self.operation is QueryOperation.LOOKUP:
            raise ValueError("lookup se representa mediante dimension_column_indexes")
        return self


class FilterChoice(_LLMOutput):
    column_index: int = Field(ge=0)
    operator: FilterOperator
    value_type: ScalarType | None = None
    values: tuple[str, ...] = Field(default_factory=tuple, max_length=100)

    @model_validator(mode="after")
    def _shape(self) -> FilterChoice:
        if self.operator in {FilterOperator.IS_NULL, FilterOperator.IS_NOT_NULL}:
            if self.value_type is not None or self.values:
                raise ValueError("los filtros null no aceptan tipo ni valores")
        elif self.value_type is None:
            raise ValueError("un filtro con valores requiere value_type")
        return self


class SortChoice(_LLMOutput):
    target_kind: SortTargetKind
    target_index: int = Field(ge=0)
    direction: SortDirection = SortDirection.ASC


class QuantitativePlanSelection(_LLMOutput):
    """Contrato histórico exacto usado cuando la capacidad textual está apagada."""

    dataset_index: int = Field(ge=0)
    operation: QueryOperation
    dimension_column_indexes: tuple[int, ...] = Field(default_factory=tuple, max_length=8)
    metrics: tuple[MetricChoice, ...] = Field(default_factory=tuple, max_length=8)
    filters: tuple[FilterChoice, ...] = Field(default_factory=tuple, max_length=16)
    order_by: tuple[SortChoice, ...] = Field(default_factory=tuple, max_length=8)
    limit: int = Field(default=100, ge=1, le=5000)
    needs_value_exploration: bool = False


class EnumeratedPlanSelection(QuantitativePlanSelection):
    """Extensión interna opcional; el LLM solo propone solicitudes no confiables."""

    textual_requests: tuple[TextualSelection, ...] = Field(default_factory=tuple, max_length=8)

    @model_validator(mode="before")
    @classmethod
    def _recover_semantically_unambiguous_optional_shapes(cls, value: object) -> object:
        """Recupera solo dos representaciones inequívocas observadas en C9.

        La extensión textual es una propuesta opcional y no confiable. Una
        explicación libre dentro de su lista no puede convertirse en un hecho,
        pero tampoco debe invalidar un plan cuantitativo estructuralmente
        válido: se descarta exclusivamente ese elemento. Los objetos siguen
        validándose de forma estricta.

        Algunos proveedores expresan columnas de un LOOKUP como métricas con
        ``operation=lookup``. Si el elemento contiene únicamente operación e
        índice entero, se traslada el mismo índice a
        ``dimension_column_indexes``. No se infieren columnas, filtros,
        valores ni operaciones. Cualquier otra forma conserva el fallo normal
        de Pydantic.
        """

        if not isinstance(value, dict):
            return value
        recovered = dict(value)

        textual_requests = recovered.get("textual_requests")
        if isinstance(textual_requests, (list, tuple)):
            recovered["textual_requests"] = [
                item for item in textual_requests if isinstance(item, (dict, BaseModel))
            ]

        operation = recovered.get("operation")
        metrics = recovered.get("metrics")
        dimensions = recovered.get("dimension_column_indexes", ())
        if (
            operation in {QueryOperation.LOOKUP, QueryOperation.LOOKUP.value}
            and isinstance(metrics, (list, tuple))
            and isinstance(dimensions, (list, tuple))
        ):
            recovered_indexes: list[int] = []
            remaining_metrics: list[object] = []
            for item in metrics:
                if not isinstance(item, dict):
                    remaining_metrics.append(item)
                    continue
                item_operation = item.get("operation")
                column_index = item.get("column_index")
                recoverable_index = (
                    item_operation in {QueryOperation.LOOKUP, QueryOperation.LOOKUP.value}
                    and set(item) <= {"operation", "column_index"}
                    and isinstance(column_index, (int, float))
                    and not isinstance(column_index, bool)
                    and float(column_index).is_integer()
                    and column_index >= 0
                )
                if recoverable_index:
                    recovered_indexes.append(int(column_index))
                else:
                    remaining_metrics.append(item)
            if recovered_indexes:
                recovered["dimension_column_indexes"] = list(
                    dict.fromkeys([*dimensions, *recovered_indexes])
                )
                recovered["metrics"] = remaining_metrics

        return recovered


class GroundedSynthesis(_LLMOutput):
    answer: str = Field(min_length=1, max_length=8_000)
    cited_claim_indexes: tuple[int, ...] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def _unique_claims(self) -> GroundedSynthesis:
        if len(set(self.cited_claim_indexes)) != len(self.cited_claim_indexes):
            raise ValueError("cited_claim_indexes no admite duplicados")
        if any(index < 0 for index in self.cited_claim_indexes):
            raise ValueError("los índices de claims deben ser no negativos")
        return self


def validate_candidate_ranking(
    ranking: CandidateRanking, context: EnumeratedPlanningContext
) -> None:
    available = len(context.candidates)
    invalid = [index for index in ranking.ranked_candidate_indexes if index >= available]
    if invalid:
        raise ValueError(f"ranking contiene índices inexistentes: {invalid}")


def validate_grounded_synthesis(
    synthesis: GroundedSynthesis,
    claims: tuple[BuiltClaim, ...],
) -> None:
    invalid = [index for index in synthesis.cited_claim_indexes if index >= len(claims)]
    if invalid:
        raise ValueError(f"síntesis cita claims inexistentes: {invalid}")
    accepted = tuple(claims[index].display_value for index in synthesis.cited_claim_indexes)
    orphan_figures = find_orphan_figures(synthesis.answer, accepted)
    if orphan_figures:
        raise ValueError(f"síntesis contiene cifras huérfanas: {orphan_figures}")
    # RF-212 (T-617C-R1): cada claim citado con etiqueta verificada debe
    # mantener su asociación exacta claim_id → display_value → label en el
    # texto final. `label_grounded_in_text` exige que la ocurrencia de
    # etiqueta más cercana a cada valor citado sea la propia (no la de otro
    # claim citado), rechazando intercambios como "Hombres: 719; Mujeres: 764".
    cited_verified = [
        (index, claims[index])
        for index in synthesis.cited_claim_indexes
        if claims[index].label_status == "verified" and claims[index].label is not None
    ]
    all_labels = frozenset(claim.label for _, claim in cited_verified if claim.label)
    all_values = frozenset(claim.display_value for _, claim in cited_verified)
    mislabeled = [
        index
        for index, claim in cited_verified
        if not label_grounded_in_text(
            synthesis.answer,
            claim.label,
            claim.display_value,
            other_labels=all_labels - {claim.label},
            other_values=all_values - {claim.display_value},
        )
    ]
    if mislabeled:
        raise ValueError(f"síntesis no asocia la etiqueta verificada con su cifra: {mislabeled}")


def normalize_temporal_year_filters(
    selection: EnumeratedPlanSelection,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Expande igualdad temporal `YYYY` a un rango anual ISO verificable."""

    if selection.dataset_index >= len(context.candidates):
        return selection
    columns = context.candidates[selection.dataset_index].columns
    normalized: list[FilterChoice] = []
    for item in selection.filters:
        if item.column_index >= len(columns):
            normalized.append(item)
            continue
        column_type = columns[item.column_index].data_type
        is_year_eq = (
            item.operator is FilterOperator.EQ
            and len(item.values) == 1
            and len(item.values[0]) == 4
            and item.values[0].isdigit()
        )
        if not is_year_eq or column_type not in {
            ColumnDataType.DATE,
            ColumnDataType.DATETIME,
        }:
            normalized.append(item)
            continue
        year = item.values[0]
        if column_type is ColumnDataType.DATE:
            values = (f"{year}-01-01", f"{year}-12-31")
            value_type = ScalarType.DATE
        else:
            values = (f"{year}-01-01T00:00:00", f"{year}-12-31T23:59:59")
            value_type = ScalarType.DATETIME
        normalized.append(
            item.model_copy(
                update={
                    "operator": FilterOperator.BETWEEN,
                    "value_type": value_type,
                    "values": values,
                }
            )
        )
    return selection.model_copy(update={"filters": tuple(normalized)})


_SPANISH_MONTHS = {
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


_CLOCK_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")


def normalize_temporal_literals(selection: EnumeratedPlanSelection) -> EnumeratedPlanSelection:
    """Declara como DATETIME las fechas que el modelo escribió con hora.

    Rechazarlas por el tipo hacía que la reparación quitara la hora y se
    respondiera con otra medición del mismo día.
    """

    return selection.model_copy(
        update={
            "filters": tuple(
                item.model_copy(update={"value_type": ScalarType.DATETIME})
                if item.value_type is ScalarType.DATE
                and any(_CLOCK_RE.match(value) for value in item.values)
                else item
                for item in selection.filters
            )
        }
    )


def normalize_explicit_date_filter(
    selection: EnumeratedPlanSelection,
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Materializa una fecha diaria explícita sobre la mejor columna temporal."""

    if selection.dataset_index >= len(context.candidates):
        return selection
    normalized_question = _normalized_phrase(question)
    month_pattern = "|".join(_SPANISH_MONTHS)
    match = re.search(
        rf"\b(\d{{1,2}})\s+de\s+({month_pattern})\s+de\s+(\d{{4}})\b"
        r"(?:,?\s+a\s+las?\s+([01]?\d|2[0-3]):([0-5]\d)\b(?!\s*[ap]\.?\s*m\b))?",
        normalized_question,
    )
    if match is None:
        return selection
    day, month_name, year, hour, minute = match.groups()
    day_iso = f"{year}-{_SPANISH_MONTHS[month_name]:02d}-{int(day):02d}"
    columns = context.candidates[selection.dataset_index].columns
    temporal = [
        column
        for column in columns
        if column.data_type in {ColumnDataType.DATE, ColumnDataType.DATETIME}
    ]
    temporal_indexes = {column.index for column in temporal}
    proposed = [item for item in selection.filters if item.column_index in temporal_indexes]
    if not temporal:
        return selection
    if proposed:
        clock = f"{int(hour):02d}:{minute}" if hour is not None else None
        if clock is None or any(clock in value for item in proposed for value in item.values):
            return selection
        # La pregunta fija la hora y el plan solo filtra el día: se precisa.
        temporal = [column for column in temporal if column.index == proposed[0].column_index]
        selection = selection.model_copy(
            update={
                "filters": tuple(
                    item
                    for item in selection.filters
                    if item.column_index != proposed[0].column_index
                )
            }
        )
    question_words = _semantic_tokens(question)

    def score(column: ColumnOption) -> tuple[int, int]:
        tokens = _semantic_tokens(f"{column.field_name} {column.display_name}")
        overlap = sum(
            any(word == token or (len(word) >= 4 and word in token) for token in tokens)
            for word in question_words
        )
        return overlap, -column.index

    column = max(temporal, key=score)
    # "Calendar date" de Socrata llega como DATE pero guarda hora; si la
    # pregunta la da, se compara contra el instante y no contra el día.
    value_type = (
        ScalarType.DATE
        if column.data_type is ColumnDataType.DATE and hour is None
        else ScalarType.DATETIME
    )
    if value_type is ScalarType.DATE:
        start = day_iso
        end = (date.fromisoformat(day_iso) + timedelta(days=1)).isoformat()
    else:
        # Con hora explícita se acota a ese minuto; traer el día completo
        # devolvía mediciones de otras horas como si respondieran la pregunta.
        moment = datetime.fromisoformat(f"{day_iso}T{int(hour or 0):02d}:{minute or '00'}:00")
        width = timedelta(minutes=1) if hour is not None else timedelta(days=1)
        start, end = moment.isoformat(), (moment + width).isoformat()
    date_filters = (
        FilterChoice(
            column_index=column.index,
            operator=FilterOperator.GTE,
            value_type=value_type,
            values=(start,),
        ),
        FilterChoice(
            column_index=column.index,
            operator=FilterOperator.LT,
            value_type=value_type,
            values=(end,),
        ),
    )
    return selection.model_copy(update={"filters": (*selection.filters, *date_filters)})


_SOURCE_OBSERVATION_DATE_RE = re.compile(
    r"\b(?:fuente|datos|dataset|portal)\b"
    r"[^.?!]{0,36}\b(?:observad[oa]s?|consultad[oa]s?|actualizad[oa]s?|disponibles?)\b"
    r"\s+(?:con\s+corte\s+)?al\s+"
    r"(?P<day>\d{1,2})\s+de\s+"
    r"(?P<month>" + "|".join(_SPANISH_MONTHS) + r")\s+de\s+(?P<year>\d{4})\b"
)
_YEAR_COLUMN_TOKENS = frozenset({"ano", "anio", "year", "vigencia"})
_WEEK_COLUMN_TOKENS = frozenset({"semana", "week"})
_MONTH_COLUMN_TOKENS = frozenset({"mes", "month"})
_DAY_COLUMN_TOKENS = frozenset({"dia", "day"})
_DATE_COLUMN_TOKENS = frozenset({"fecha", "date", "datetime", "timestamp"})


def normalize_source_observation_cutoff_filters(
    selection: EnumeratedPlanSelection,
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """No convierte la fecha de observación de la fuente en periodo de filas.

    RF-211 distingue la cobertura/corte conocido de la fuente de una
    restricción pedida por el usuario. La regla es genérica y conservadora:
    solo actúa cuando la fecha está ligada explícitamente a
    ``fuente/datos/dataset/portal`` observados, consultados o actualizados.
    Si el mismo periodo aparece fuera de esa cláusula, conserva el filtro.
    """

    if selection.dataset_index >= len(context.candidates):
        return selection
    normalized_question = _normalized_phrase(question)
    match = _SOURCE_OBSERVATION_DATE_RE.search(normalized_question)
    if match is None:
        return selection

    day = int(match.group("day"))
    month = _SPANISH_MONTHS[match.group("month")]
    year = int(match.group("year"))
    observed_date = date(year, month, day)
    observed_week = observed_date.isocalendar().week
    residual = f"{normalized_question[: match.start()]} {normalized_question[match.end() :]}"
    columns = context.candidates[selection.dataset_index].columns

    def derived_only_from_source_cutoff(item: FilterChoice) -> bool:
        if item.column_index >= len(columns) or not item.values:
            return False
        column = columns[item.column_index]
        tokens = _semantic_tokens(f"{column.field_name} {column.display_name}")
        values = {str(value).casefold() for value in item.values}
        if tokens & _YEAR_COLUMN_TOKENS:
            return str(year) in values and not re.search(rf"\b{year}\b", residual)
        if tokens & _WEEK_COLUMN_TOKENS:
            return str(observed_week) in values and "semana" not in residual
        if tokens & _MONTH_COLUMN_TOKENS:
            return str(month) in values and not (
                match.group("month") in residual or "mes" in residual
            )
        if tokens & _DAY_COLUMN_TOKENS:
            return str(day) in values and "dia" not in residual
        if (
            column.data_type in {ColumnDataType.DATE, ColumnDataType.DATETIME}
            or tokens & _DATE_COLUMN_TOKENS
        ):
            day_iso = observed_date.isoformat()
            return any(value.startswith(day_iso) for value in values) and not re.search(
                r"\b\d{1,2}\s+de\s+(?:" + "|".join(_SPANISH_MONTHS) + r")\s+de\s+\d{4}\b",
                residual,
            )
        return False

    filters = tuple(item for item in selection.filters if not derived_only_from_source_cutoff(item))
    return (
        selection
        if filters == selection.filters
        else selection.model_copy(update={"filters": filters})
    )


def normalize_system_owned_operation(
    selection: EnumeratedPlanSelection,
    intent: IntentExtraction,
) -> EnumeratedPlanSelection:
    """Materializa operaciones sin columna cuya semántica ya fijó la intención."""

    if intent.operation is QueryOperation.COUNT:
        return selection.model_copy(
            update={
                "operation": QueryOperation.COUNT,
                "metrics": (MetricChoice(operation=QueryOperation.COUNT),),
            }
        )
    if intent.operation is QueryOperation.LOOKUP:
        proposed = selection.dimension_column_indexes
        metric_columns = tuple(item.column_index for item in selection.metrics)
        dimensions = tuple(
            dict.fromkeys((*proposed, *(index for index in metric_columns if index is not None)))
        )
        order_by: list[SortChoice] = []
        for item in selection.order_by:
            # Una métrica que pasa a columna conserva el orden pedido.
            column = None
            if item.target_kind is SortTargetKind.METRIC and item.target_index < len(
                metric_columns
            ):
                column = metric_columns[item.target_index]
            elif item.target_index >= len(proposed) and item.target_index in dimensions:
                column = item.target_index
            order_by.append(
                item
                if column is None
                else item.model_copy(
                    update={
                        "target_kind": SortTargetKind.DIMENSION,
                        "target_index": dimensions.index(column),
                    }
                )
            )
        return selection.model_copy(
            update={
                "operation": QueryOperation.LOOKUP,
                "dimension_column_indexes": dimensions,
                "metrics": (),
                "order_by": tuple(order_by),
            }
        )
    return selection


def _with_dimensions(
    selection: EnumeratedPlanSelection,
    dimensions: tuple[int, ...],
) -> EnumeratedPlanSelection:
    """Cambia las columnas de salida sin que el orden apunte a otra columna.

    `order_by` guarda posiciones, no columnas: reordenar o agregar columnas
    sin trasladarlas ordenaba el resultado por una columna distinta.
    """

    previous = selection.dimension_column_indexes
    order_by = tuple(
        item.model_copy(update={"target_index": dimensions.index(previous[item.target_index])})
        if item.target_kind is SortTargetKind.DIMENSION
        else item
        for item in selection.order_by
        if item.target_kind is not SortTargetKind.DIMENSION
        or (item.target_index < len(previous) and previous[item.target_index] in dimensions)
    )
    return selection.model_copy(
        update={"dimension_column_indexes": dimensions, "order_by": order_by}
    )


def normalize_sort_references(
    selection: EnumeratedPlanSelection,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Traduce índices de columna a posiciones enumeradas de dimensión/métrica."""

    normalized: list[SortChoice] = []
    dimensions = selection.dimension_column_indexes
    for item in selection.order_by:
        if item.target_kind is SortTargetKind.DIMENSION:
            if item.target_index < len(selection.dimension_column_indexes):
                normalized.append(item)
            elif item.target_index in dimensions:
                normalized.append(
                    item.model_copy(update={"target_index": dimensions.index(item.target_index)})
                )
            elif (
                selection.operation is QueryOperation.LOOKUP
                and selection.dataset_index < len(context.candidates)
                and item.target_index < len(context.candidates[selection.dataset_index].columns)
            ):
                dimensions = (*dimensions, item.target_index)
                normalized.append(item.model_copy(update={"target_index": len(dimensions) - 1}))
            continue
        if item.target_index < len(selection.metrics):
            normalized.append(item)
            continue
        metric_position = next(
            (
                index
                for index, metric in enumerate(selection.metrics)
                if metric.column_index == item.target_index
            ),
            None,
        )
        if metric_position is not None:
            normalized.append(item.model_copy(update={"target_index": metric_position}))
        elif not selection.metrics and item.target_index in dimensions:
            normalized.append(
                item.model_copy(
                    update={
                        "target_kind": SortTargetKind.DIMENSION,
                        "target_index": dimensions.index(item.target_index),
                    }
                )
            )
    return selection.model_copy(
        update={"dimension_column_indexes": dimensions, "order_by": tuple(normalized)}
    )


def _semantic_tokens(value: str) -> set[str]:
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


def _normalized_phrase(value: str) -> str:
    return " ".join(
        unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode().split()
    )


#: Comparaciones con un umbral ("más de 5", "mayor a 100") y expresiones hechas
#: que contienen un comparativo pero no piden el extremo de un ranking.
_NOT_SUPERLATIVE_RE = re.compile(
    r"\b(?:mayor\s+a\s+menor|menor\s+a\s+mayor)\b"
    r"|\b(?:mas|menos)\s+de\b(?!\s+lo)"
    r"|\b(?:mayor|menor)(?:es)?\s+(?:a|que|o\s+igual)\b"
    r"|\b(?:mayor|menor)(?:es)?\s+de\s+(?:\d|edad)"
    r"|\b(?:al|por\s+lo)\s+menos\b"
    r"|\bmas\s+o\s+menos\b"
    r"|\b(?:adult|person)[a-z]*\s+mayor(?:es)?\b"
    r"|\bmas\s+(?:reciente|antigu)[a-z]*"
)
_ASCENDING_RE = re.compile(
    r"\bmas\s+(?:baj|pequen|poc|escas)[a-z]*|\bmenos\b|\bmenor(?:es)?\b|\bminim[oa]s?\b"
)
_DESCENDING_RE = re.compile(r"\bmas\b|\bmayor(?:es)?\b|\bmaxim[oa]s?\b|\bconcentran?\b")
_TOP_N_WORDS = {
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "veinte": 20,
}
_TOP_N_RE = re.compile(r"\b(?:los|las|top)\s+(\d{1,2}|" + "|".join(_TOP_N_WORDS) + r")\b")
#: Límite que trae el contrato cuando el modelo no acota el resultado.
_DEFAULT_SELECTION_LIMIT = 100


def superlative_direction(question: str) -> SortDirection | None:
    """Sentido del extremo pedido, o ``None`` si no hay uno inequívoco."""

    text = _NOT_SUPERLATIVE_RE.sub(" ", _normalized_phrase(question))
    ascending = _ASCENDING_RE.search(text) is not None
    descending = _DESCENDING_RE.search(_ASCENDING_RE.sub(" ", text)) is not None
    if ascending == descending:
        return None
    return SortDirection.ASC if ascending else SortDirection.DESC


def normalize_omitted_sort_direction(
    selection: EnumeratedPlanSelection, *, question: str
) -> EnumeratedPlanSelection:
    """Ordena según el extremo pedido cuando el modelo no dijo en qué sentido.

    El contrato asume ascendente: "¿qué municipio tiene la mayor tasa?"
    devolvía el menor como respuesta verificada. Un sentido explícito se respeta.
    """

    direction = superlative_direction(question)
    if direction is None:
        return selection
    return selection.model_copy(
        update={
            "order_by": tuple(
                item
                if "direction" in item.model_fields_set
                else item.model_copy(update={"direction": direction})
                for item in selection.order_by
            )
        }
    )


def requested_top_n(question: str) -> int | None:
    """Tamaño explícito de un ranking ("los cinco departamentos con más...")."""

    if superlative_direction(question) is None:
        return None
    match = _TOP_N_RE.search(_normalized_phrase(question))
    if match is None:
        return None
    value = match.group(1)
    number = int(value) if value.isdigit() else _TOP_N_WORDS[value]
    return number or None


def normalize_aggregate_intent(intent: IntentExtraction, question: str) -> IntentExtraction:
    """Distingue total acumulado de extremo de fila antes de planificar.

    Solo corrige MAX/MIN: un conteo, un promedio o una consulta directa son
    propuestas válidas para otras preguntas con las mismas palabras.
    """

    cumulative = _semantic_tokens(question).intersection(
        {"volumen", "total", "acumulado", "cantidad", "reportado"}
    )
    if (
        intent.operation in {QueryOperation.MAX, QueryOperation.MIN}
        and cumulative
        and superlative_direction(question) is not None
    ):
        return intent.model_copy(update={"operation": QueryOperation.SUM})
    return intent


def ground_intent_topic_in_question(
    intent: IntentExtraction,
    question: str,
) -> IntentExtraction:
    """Impide que un resumen del LLM borre términos literales de recuperación."""

    topic = " ".join(question.split()).strip()
    if not topic:
        return intent
    return intent.model_copy(update={"topic": topic[:300]})


def normalize_ranked_aggregate(
    selection: EnumeratedPlanSelection,
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Completa la agrupación, el orden y el tope que el ranking dejó sin fijar.

    El orden por métrica y el tope que propone el modelo se respetan; solo un
    número explícito en la pregunta ("los cinco...") prevalece sobre su tope.
    """

    direction = superlative_direction(question)
    if direction is None or not selection.metrics:
        return selection
    dimensions = selection.dimension_column_indexes
    if not dimensions and selection.dataset_index < len(context.candidates):
        question_tokens = _semantic_tokens(question)
        candidates = [
            column
            for column in context.candidates[selection.dataset_index].columns
            if column.data_type is ColumnDataType.TEXT
        ]
        ranked = sorted(
            candidates,
            key=lambda column: (
                len(question_tokens.intersection(_semantic_tokens(column.display_name))),
                -column.index,
            ),
            reverse=True,
        )
        if ranked and question_tokens.intersection(_semantic_tokens(ranked[0].display_name)):
            dimensions = (ranked[0].index,)
    if not dimensions:
        return selection
    update: dict[str, object] = {"dimension_column_indexes": dimensions}
    if not any(item.target_kind is SortTargetKind.METRIC for item in selection.order_by):
        update["order_by"] = (
            SortChoice(
                target_kind=SortTargetKind.METRIC,
                target_index=0,
                direction=direction,
            ),
        )
    top_n = requested_top_n(question)
    if top_n is not None:
        update["limit"] = top_n
    elif selection.limit == _DEFAULT_SELECTION_LIMIT:
        update["limit"] = 1
    return selection.model_copy(update=update)


def normalize_extremum_sort_target(
    selection: EnumeratedPlanSelection,
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Redirige un `ORDER BY` que apunta a una dimensión ya fijada por un
    filtro de igualdad -- ordenar por un valor constante nunca es
    informativo -- hacia la única dimensión numérica no filtrada, cuando la
    pregunta pide un extremo por fila (no un agregado: ver
    `normalize_ranked_aggregate`, que ya cubre el caso con `metrics`).

    Hallazgo real (T-617B-C13-D3, pilot-001-educacion-magdalena, golden-v2,
    dataset `c4qb-ek68`): la pregunta pide el municipio con la MAYOR tasa de
    deserción de 2024; el plan crudo del LLM ordenó por `a_o` (el año, ya
    fijado por el filtro `a_o=2024`) en vez de por `tasa_de_deserci_n`,
    devolviendo una fila esencialmente arbitraria en vez del máximo real.

    La señal es puramente estructural (columna de orden == columna con
    filtro `EQ`) y nunca depende de `case_id`/`dataset_id`/el texto literal
    de una pregunta concreta. Ante ambigüedad -- ninguna o más de una
    dimensión numérica no filtrada disponible -- se abstiene de adivinar y
    conserva el plan tal cual, dejando que la validación normal lo repare o
    rechace.
    """

    if selection.operation is not QueryOperation.LOOKUP or not selection.order_by:
        return selection
    direction = superlative_direction(question)
    if direction is None:
        return selection
    if selection.dataset_index >= len(context.candidates):
        return selection
    columns = context.candidates[selection.dataset_index].columns
    dimensions = selection.dimension_column_indexes

    sort = selection.order_by[0]
    if sort.target_kind is not SortTargetKind.DIMENSION or sort.target_index >= len(dimensions):
        return selection
    sort_column_index = dimensions[sort.target_index]
    filtered_eq_columns = {
        item.column_index for item in selection.filters if item.operator is FilterOperator.EQ
    }
    if sort_column_index not in filtered_eq_columns:
        return selection

    numeric_positions = [
        position
        for position, index in enumerate(dimensions)
        if index not in filtered_eq_columns
        and index < len(columns)
        and columns[index].data_type in {ColumnDataType.NUMBER, ColumnDataType.INTEGER}
    ]
    if len(numeric_positions) != 1:
        return selection
    new_sort = sort.model_copy(
        update={
            "target_index": numeric_positions[0],
            "direction": direction,
        }
    )
    return selection.model_copy(update={"order_by": (new_sort, *selection.order_by[1:])})


def normalize_lookup_total_column(
    selection: EnumeratedPlanSelection,
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Incluye la columna total en preguntas de cantidad, sin quitar las demás."""

    words = _semantic_tokens(question)
    if selection.operation is not QueryOperation.LOOKUP or not words.intersection(
        {"cuanto", "cuanta", "total"}
    ):
        return selection
    if selection.dataset_index >= len(context.candidates):
        return selection
    columns = context.candidates[selection.dataset_index].columns
    totals = [
        column
        for column in columns
        if "total" in _semantic_tokens(column.field_name)
        and len(words.intersection(_semantic_tokens(column.field_name))) >= 1
    ]
    if not totals:
        return selection
    best = max(
        totals,
        key=lambda column: (
            len(words.intersection(_semantic_tokens(column.field_name))),
            -column.index,
        ),
    )
    return _with_dimensions(
        selection,
        tuple(dict.fromkeys((*selection.dimension_column_indexes, best.index)))[:8],
    )


_QUANTITY_QUESTION_TOKENS = frozenset({"cuanto", "cuanta"})
_EXPLICIT_ROW_CARDINALITY_TOKENS = frozenset(
    {"registro", "fila", "dataset", "conjunto", "columna", "variable"}
)
_NON_MEASURE_COLUMN_TOKENS = frozenset(
    {
        "ano",
        "anio",
        "vigencia",
        "mes",
        "dia",
        "semana",
        "fecha",
        "codigo",
        "id",
        "identificador",
    }
)
_GENERIC_QUANTITY_COLUMN_TOKENS = frozenset({"cantidad", "conteo", "total", "numero"})
_INSTITUTION_HEAD_TOKENS = frozenset(
    {
        "agencia",
        "alcaldia",
        "consejo",
        "contraloria",
        "corporacion",
        "direccion",
        "entidad",
        "fiscalia",
        "gobernacion",
        "institucion",
        "instituto",
        "ministerio",
        "organismo",
        "organizacion",
        "procuraduria",
        "secretaria",
        "superintendencia",
        "tribunal",
        "unidad",
    }
)
_QUANTITY_TARGET_STOP_TOKENS = frozenset(
    {
        "se",
        "hay",
        # El lugar y el momento ya no nombran lo que se cuenta.
        "en",
        "hubo",
        "habia",
        "habian",
        "tenia",
        "tenian",
        "existe",
        "existen",
        "existieron",
        "fue",
        "fueron",
        "aparece",
        "aparecen",
        "registra",
        "registran",
        "registro",
        "reporta",
        "reportan",
        "reporto",
        "habilitaron",
        "tiene",
        "tuvo",
    }
)


def _quantity_target_tokens(question: str) -> set[str]:
    normalized = _normalized_phrase(question)
    match = re.search(r"\bcuant[oa]s?\b", normalized)
    if match is None:
        return set()
    target: list[str] = []
    for token in re.findall(r"[a-z0-9]+", normalized[match.end() :]):
        if token in _QUANTITY_TARGET_STOP_TOKENS:
            break
        target.append(token)
    return _semantic_tokens(" ".join(target)) - STOPWORDS


def _names_quantity(word: str, token: str) -> bool:
    """"visitante" nombra también la columna pegada `numvisitantes`."""

    return word == token or (len(word) >= 6 and token.endswith(word))


_PLAIN_QUANTITY_RE = re.compile(r"(?:0|[1-9]\d*)(?:[.,]\d+)*")


def _holds_quantities(column: ColumnOption) -> bool:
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


def _direct_quantity_column(
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> ColumnOption | None:
    """Resuelve una medida publicada sin confundirla con cardinalidad de filas.

    La decisión usa exclusivamente pregunta y esquema observado. Prefiere una
    única columna numérica cuyo concepto aparece en la pregunta; como fallback
    admite una única columna explícitamente genérica (`cantidad`/`total`/
    `numero`) cuando el usuario no pidió contar registros, filas o variables.
    Ante empate o ambigüedad conserva COUNT: nunca elige una medida al azar.
    """

    if not context.candidates:
        return None
    words = _semantic_tokens(question)
    target_words = _quantity_target_tokens(question)
    if not words.intersection(_QUANTITY_QUESTION_TOKENS) or not target_words:
        return None
    columns = context.candidates[0].columns
    candidates: list[tuple[ColumnOption, set[str]]] = []
    for column in columns:
        if not _holds_quantities(column):
            continue
        tokens = _semantic_tokens(f"{column.field_name} {column.display_name}")
        if tokens.intersection(_NON_MEASURE_COLUMN_TOKENS) or is_identifier_field_name(
            column.field_name
        ):
            continue
        candidates.append((column, tokens))
    if not candidates:
        return None

    if target_words.intersection(_EXPLICIT_ROW_CARDINALITY_TOKENS):
        return None
    scored = [
        (
            sum(
                any(_names_quantity(word, token) for token in tokens)
                for word in target_words - _GENERIC_QUANTITY_COLUMN_TOKENS
            ),
            column,
        )
        for column, tokens in candidates
    ]
    best_score = max(score for score, _column in scored)
    if best_score > 0:
        # "becas de maestría" nombra `no_maestria` y no `no_maestria_virtual`:
        # a igual coincidencia gana la columna sin conceptos que nadie pidió.
        extra = {
            column.index: len(_semantic_tokens(column.field_name) - target_words)
            for column, _tokens in candidates
        }
        best = [column for score, column in scored if score == best_score]
        fewest = min(extra[column.index] for column in best)
        best = [column for column in best if extra[column.index] == fewest]
        return best[0] if len(best) == 1 else None

    generic = [
        column
        for column, tokens in candidates
        if tokens and tokens <= _GENERIC_QUANTITY_COLUMN_TOKENS
    ]
    return generic[0] if len(generic) == 1 else None


def _grounded_institutional_term(
    intent: IntentExtraction,
    *,
    question: str,
    columns: tuple[ColumnOption, ...],
) -> str | None:
    """Recupera una entidad omitida sin inventarla ni extraer texto libre."""

    if intent.entity is not None or not any(
        _is_entity_designating_column(column.field_name, column.display_name) for column in columns
    ):
        return intent.entity
    normalized_question = _normalized_phrase(question)
    grounded: list[tuple[int, int, str]] = []
    for term in intent.administrative_terms:
        normalized = _normalized_phrase(term)
        tokens = _semantic_tokens(term)
        if (
            normalized
            and normalized in normalized_question
            and len(tokens) >= 2
            and tokens.intersection(_INSTITUTION_HEAD_TOKENS)
        ):
            grounded.append((len(tokens), len(normalized), term))
    return max(grounded, default=(0, 0, None))[2]


_RATE_COLUMN_TOKENS = frozenset({"tasa", "porcentaje"})


def publishes_requested_measure(question: str, context: EnumeratedPlanningContext) -> bool:
    """¿El dataset ya publica como columna la cifra que nombra la pregunta?

    Es una pista del esquema, no una decisión: la misma columna puede ser una
    cifra ya cerrada (se consulta) o un parcial por fila (se suma).
    """

    if not context.candidates:
        return False
    words = _semantic_tokens(question)
    column_tokens = [
        _semantic_tokens(column.field_name) for column in context.candidates[0].columns
    ]
    has_total_concept = any(
        "total" in tokens and (tokens - {"total", "no"}).intersection(words)
        for tokens in column_tokens
    )
    has_gender_breakdown = (
        sum(
            bool(tokens.intersection({"genero", "sexo", "hombre", "mujer"}))
            for tokens in column_tokens
        )
        >= 2
    )
    has_rate_columns = any(tokens.intersection(_RATE_COLUMN_TOKENS) for tokens in column_tokens)
    has_volume_column = any(
        tokens.intersection({"tonelada", "volumen"}) for tokens in column_tokens
    )
    return (
        (bool(words.intersection(_QUANTITY_QUESTION_TOKENS)) and has_total_concept)
        or (bool(words.intersection({"sexo", "genero"})) and has_gender_breakdown)
        or (bool(words.intersection(_RATE_COLUMN_TOKENS)) and has_rate_columns)
        or ("volumen" in words and has_volume_column)
        or _direct_quantity_column(question=question, context=context) is not None
    )


def normalize_intent_for_observed_schema(
    intent: IntentExtraction,
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> IntentExtraction:
    """Evita contar filas cuando el dataset ya publica la cifra pedida."""

    if not context.candidates:
        return intent
    update: dict[str, object] = {}
    if intent.operation is QueryOperation.COUNT and publishes_requested_measure(question, context):
        update["operation"] = QueryOperation.LOOKUP
    entity = _grounded_institutional_term(
        intent, question=question, columns=context.candidates[0].columns
    )
    if entity is not None and entity != intent.entity:
        update["entity"] = entity
    return intent.model_copy(update=update) if update else intent


_COUNT_QUESTION_RE = re.compile(r"\bcuant[oa]s\b|\bnumero\s+de\b|\bcantidad\s+de\b")


_AMOUNT_QUESTION_RE = re.compile(r"\bcuant[oa]\b")


def normalize_metric_operation(selection: EnumeratedPlanSelection) -> EnumeratedPlanSelection:
    """La métrica manda sobre la etiqueta general del plan cuando discrepan.

    "¿Quién suma más?" llega a veces como `max` con una métrica `sum`: la
    métrica nombra la columna y el cálculo, así que es la propuesta concreta.
    """

    operations = {metric.operation for metric in selection.metrics}
    if selection.operation is QueryOperation.LOOKUP or len(operations) != 1:
        return selection
    return selection.model_copy(update={"operation": operations.pop()})


def normalize_contains_value_type(selection: EnumeratedPlanSelection) -> EnumeratedPlanSelection:
    """`contains` siempre compara texto, aunque el valor parezca número o fecha."""

    return selection.model_copy(
        update={
            "filters": tuple(
                item.model_copy(update={"value_type": ScalarType.TEXT})
                if item.operator is FilterOperator.CONTAINS
                else item
                for item in selection.filters
            )
        }
    )


def resolve_planned_operation(
    intent: IntentExtraction,
    selection: EnumeratedPlanSelection,
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> IntentExtraction:
    """Deja que el planificador, que sí ve el esquema, elija cómo usar la medida.

    La intención se extrae sin conocer las columnas. Cuando el dataset publica
    la medida pedida, consultarla, sumarla o promediarla son lecturas
    legítimas y decide el plan. Contar filas en su lugar no lo es, y sumar
    tasas o porcentajes nunca produce una tasa.
    """

    if selection.dataset_index >= len(context.candidates):
        return intent
    operation = intent.operation
    if (
        selection.operation not in {operation, QueryOperation.COUNT}
        and operation is not QueryOperation.COUNT
        and publishes_requested_measure(question, context)
    ):
        operation = selection.operation
    elif (
        # El grupo con el mayor total es un `sum` ordenado, no un `max`: la
        # intención solo sabe que se pide un extremo.
        operation in {QueryOperation.MAX, QueryOperation.MIN}
        and selection.operation is QueryOperation.SUM
        and selection.dimension_column_indexes
    ):
        operation = QueryOperation.SUM
    elif (
        # La fuente ya publica el promedio o el extremo: leerlo es mejor que
        # recalcularlo sobre filas que ya son un resumen.
        operation in {QueryOperation.AVG, QueryOperation.MAX, QueryOperation.MIN}
        and selection.operation is QueryOperation.LOOKUP
    ):
        operation = QueryOperation.LOOKUP
    elif (
        # La pregunta pide una cantidad que ninguna columna publica: contar
        # los registros es la única forma de responderla.
        operation is QueryOperation.LOOKUP
        and selection.operation is QueryOperation.COUNT
        and _COUNT_QUESTION_RE.search(_normalized_phrase(question))
        and not publishes_requested_measure(question, context)
    ):
        operation = QueryOperation.COUNT
    elif (
        operation is QueryOperation.LOOKUP
        and selection.operation is QueryOperation.SUM
        and any(item.column_index is not None for item in selection.metrics)
    ):
        operation = QueryOperation.SUM
    elif (
        # "¿Cuánto se pagó?" pide un monto: contar filas nunca lo responde y el
        # plan, que sí ve las columnas, ya eligió cuál sumar.
        operation is QueryOperation.COUNT
        and selection.operation is QueryOperation.SUM
        and any(item.column_index is not None for item in selection.metrics)
        and _AMOUNT_QUESTION_RE.search(_normalized_phrase(question))
    ):
        operation = QueryOperation.SUM
    columns = context.candidates[selection.dataset_index].columns
    if operation is QueryOperation.SUM and any(
        item.column_index is not None
        and item.column_index < len(columns)
        and _semantic_tokens(columns[item.column_index].field_name).intersection(
            _RATE_COLUMN_TOKENS
        )
        for item in selection.metrics
    ):
        operation = QueryOperation.LOOKUP
    if operation is intent.operation:
        return intent
    return intent.model_copy(update={"operation": operation})


def normalize_direct_quantity_lookup(
    selection: EnumeratedPlanSelection,
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Incluye la medida numérica inequívoca cuando COUNT se normalizó a LOOKUP."""

    if selection.operation is not QueryOperation.LOOKUP:
        return selection
    column = _direct_quantity_column(question=question, context=context)
    if column is None:
        return selection
    dimensions = tuple(dict.fromkeys((*selection.dimension_column_indexes, column.index)))
    return _with_dimensions(selection.model_copy(update={"metrics": ()}), dimensions[:8])


#: T-617B-C13 (RF-205, pilot-022-red-vial): una pregunta que pide
#: "características/atributos/información/detalles" de un registro no nombra
#: ningún indicador específico -- las únicas coincidencias léxicas que
#: produce el recorte de abajo terminan siendo palabras que describen el
#: TIPO de entidad consultada (p. ej. "tramo"/"vial" solapando con nombres de
#: columna del propio dataset, no con un indicador pedido), lo que excluye
#: columnas del `expected_fact` ("calzada"/"categoria") sin ninguna señal
#: real de que el usuario no las quería. Mismo patrón ya usado para
#: presupuestal/presupuesto: una solicitud genérica se sirve sin recorte.
#: `_semantic_tokens` recorta la "s" final de palabras >4 caracteres, así
#: que estas formas ya están en singular ("características" -> "caracteristica").
_GENERIC_LOOKUP_REQUEST_TOKENS = frozenset({"caracteristica", "atributo", "informacion", "detalle"})


def normalize_lookup_output_columns(
    selection: EnumeratedPlanSelection,
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Completa LOOKUP con lo que nombra la pregunta y su contexto.

    Las columnas que eligió el modelo se conservan siempre; las que agrega
    esta regla solo ocupan el espacio que quede.
    """

    if selection.operation is not QueryOperation.LOOKUP or not context.candidates:
        return selection
    words = _semantic_tokens(question)
    columns = context.candidates[selection.dataset_index].columns
    if words.intersection(_GENERIC_LOOKUP_REQUEST_TOKENS):
        all_indexes = tuple(
            dict.fromkeys(
                (*selection.dimension_column_indexes, *(column.index for column in columns))
            )
        )[:8]
        return _with_dimensions(selection.model_copy(update={"metrics": ()}), all_indexes)
    if "sexo" in words:
        words.update({"genero", "hombre", "mujer"})
    if "volumen" in words:
        words.update({"tonelada", "empresa"})
    if "planta" in words and words.intersection({"cuanto", "cantidad", "total"}):
        words.add("total")
    context_tokens = {
        "municipio",
        "departamento",
        "entidad",
        "empresa",
        "nombre",
        "codigo",
        "fecha",
        "estacion",
        "terminal",
        "ano",
        "anio",
        "mes",
    }
    columns = context.candidates[selection.dataset_index].columns
    filter_indexes = tuple(
        item.column_index for item in selection.filters if item.column_index < len(columns)
    )
    column_tokens = {
        column.index: _semantic_tokens(f"{column.field_name} {column.display_name}")
        for column in columns
    }
    relevance = {
        column.index: sum(
            any(
                word == token or (len(word) >= 4 and word in token)
                for token in column_tokens[column.index]
            )
            for word in words
        )
        for column in columns
    }
    relevant_indexes: set[int] = set()
    for word in sorted(words):
        if len(word) < 4:
            continue
        matching = [
            column.index
            for column in columns
            if any(word == token or word in token for token in column_tokens[column.index])
        ]
        if not matching:
            continue
        best = max(relevance[index] for index in matching)
        relevant_indexes.update(index for index in matching if relevance[index] == best)
    relevant = tuple(sorted(relevant_indexes, key=lambda index: (-relevance[index], index)))
    identifiers = tuple(
        column.index
        for column in columns
        if column_tokens[column.index].intersection(context_tokens)
        or column.field_name.startswith(("a_o", "ano", "anio"))
    )
    proposed = selection.dimension_column_indexes
    # Al enumerar valores, una fecha o un municipio que nadie pidió vuelve
    # distinta cada fila y oculta la lista.
    if requests_value_listing(question) and not selection.order_by:
        ranked = (*relevant, *proposed, *filter_indexes)
        required = proposed
    else:
        ranked = (*filter_indexes, *relevant, *identifiers, *proposed)
        required = tuple(dict.fromkeys((*proposed, *filter_indexes)))[:8]
    chosen = set(tuple(dict.fromkeys((*required, *ranked)))[:8])
    dimensions = tuple(index for index in dict.fromkeys(ranked) if index in chosen)
    if not dimensions:
        return selection
    normalized = _with_dimensions(selection.model_copy(update={"metrics": ()}), dimensions)
    if not _LATEST_RE.search(_normalized_phrase(question)):
        return normalized
    temporal = sorted(
        (rank, position)
        for position, index in enumerate(dimensions)
        if (rank := _temporal_rank(columns[index])) is not None
    )
    positions = {position for _rank, position in temporal}
    if not temporal or any(item.target_index in positions for item in normalized.order_by):
        return normalized
    return normalized.model_copy(
        update={
            "order_by": tuple(
                SortChoice(
                    target_kind=SortTargetKind.DIMENSION,
                    target_index=position,
                    direction=SortDirection.DESC,
                )
                for _rank, position in temporal
            ),
            "limit": 1,
        }
    )


#: "últimos cinco años" pide varios periodos; "el último mes", uno solo.
_LATEST_RE = re.compile(r"\bultim[oa]\b|\breciente\b")


def _temporal_rank(column: ColumnOption) -> int | None:
    """Orden de granularidad temporal: año, mes, fecha; ``None`` si no aplica."""

    tokens = _semantic_tokens(column.field_name)
    if tokens.intersection({"ano", "anio"}) or column.field_name.startswith(("a_o", "ano", "anio")):
        return 0
    if "mes" in tokens:
        return 1
    return 2 if "fecha" in tokens else None


_ENTITY_COLUMN_TOKENS = {
    "entidad",
    "empresa",
    "institucion",
    "organismo",
    "organizacion",
    "sujeto",
}
_IDENTIFIER_COLUMN_TOKENS = {"codigo", "id", "identificador"}

_GENERIC_ENTITY_TOKENS = {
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


def _is_entity_designating_column(field_name: str, display_name: str) -> bool:
    """Requiere semántica institucional explícita, no basta con `nombre` solo.

    `nombre_producto`, `nombre_proyecto`, `nombre_indicador` o un nombre
    personal no deben clasificarse como columna de entidad: `nombre` por sí
    solo no distingue una razón social de cualquier otro campo etiquetado.
    """

    tokens = _semantic_tokens(f"{field_name} {display_name}")
    return bool(tokens & _ENTITY_COLUMN_TOKENS)


def _is_identifier_designating_column(field_name: str, display_name: str) -> bool:
    """Reconoce claves explícitas capaces de anclar una entidad por código."""

    tokens = _semantic_tokens(f"{field_name} {display_name}")
    return bool(tokens & _IDENTIFIER_COLUMN_TOKENS)


def _entity_contains_explicit_identifier(entity: str) -> bool:
    """Distingue una referencia de código de un nombre o lugar ordinario.

    Una columna auxiliar ``codigo``/``id`` no basta para convertir cualquier
    ``intent.entity`` en un identificador obligatorio. La protección se activa
    cuando la propia entidad contiene un token alfanumérico inequívoco
    (``PRY00062``) o declara un concepto de identificador junto a un número.
    """

    tokens = _semantic_tokens(entity)
    has_alphanumeric_code = any(
        any(character.isalpha() for character in token)
        and any(character.isdigit() for character in token)
        for token in tokens
    )
    has_labeled_numeric_code = bool(tokens & _IDENTIFIER_COLUMN_TOKENS) and any(
        token.isdigit() for token in tokens
    )
    return has_alphanumeric_code or has_labeled_numeric_code


def _entity_grounded_in_value(entity: str, value: str) -> bool:
    """Compara `entity` y `value` tolerando mayúsculas, acentos y orden.

    Rechaza equivalencias basadas en un único término genérico de tipo
    institucional (`"Ministerio"`, `"Instituto"`, `"Entidad"`...): ese
    término por sí solo no identifica de forma inequívoca la entidad
    solicitada, así sea literalmente un sustring de una frase más larga.
    """

    entity_tokens = _semantic_tokens(entity)
    value_tokens = _semantic_tokens(value)
    if not entity_tokens or not value_tokens:
        return False
    if entity_tokens == value_tokens:
        return True
    if entity_tokens <= value_tokens:
        smaller = entity_tokens
    elif value_tokens <= entity_tokens:
        smaller = value_tokens
    else:
        return False
    if len(smaller) == 1 and smaller <= _GENERIC_ENTITY_TOKENS:
        return False
    return True


def _filter_unambiguously_grounds_entity(entity: str, values: tuple[str, ...]) -> bool:
    """Un filtro `IN` sólo cuenta si TODOS sus valores son la misma entidad.

    Que un solo valor de una lista coincida no basta: una lista que mezcla la
    entidad correcta con una distinta (p. ej. INPEC junto al Ministerio
    solicitado) es una restricción ambigua, no una equivalencia.
    """

    return bool(values) and all(_entity_grounded_in_value(entity, value) for value in values)


#: Forma societaria al final de un nombre: "AQUAMANA E.S.P." es "AQUAMANA".
_LEGAL_FORM_RE = re.compile(
    r"(?:[\s,.]+(?:s\.?\s*a\.?\s*s|s\.?\s*a|e\.?\s*s\.?\s*[pe]|e\.?\s*i\.?\s*c\.?\s*e|ltda)\.?)+$",
    re.IGNORECASE,
)


def _without_legal_form(entity: str) -> str:
    return _LEGAL_FORM_RE.sub("", entity) or entity


def _contains_names_entity(entity: str, value: str, column: ColumnOption) -> bool:
    value_tokens = _semantic_tokens(value)
    declared = _semantic_tokens(f"{column.field_name} {column.display_name}")
    return (
        bool(value_tokens - _GENERIC_ENTITY_TOKENS - declared)
        and _semantic_tokens(entity) - declared <= value_tokens
    )


def _entity_identified_by_question_code(
    plan: QueryPlan, question: str, columns: tuple[ColumnOption, ...]
) -> bool:
    """Acepta el código de la entidad que la propia pregunta escribe.

    "la empresa 82, ACUEDUCTO..." queda identificada por `id_empresa = 82`;
    exigir además el nombre descartaba la consulta correcta. Todos los filtros
    de entidad deben ser códigos así: uno con otro nombre sigue siendo ambiguo.
    """

    question_tokens = _semantic_tokens(question)
    entity_filters = [
        item
        for item in plan.filters
        if _is_entity_designating_column(
            columns[item.column.column_index].field_name,
            columns[item.column.column_index].display_name,
        )
    ]
    return bool(entity_filters) and all(
        item.operator is FilterOperator.EQ
        and any(character.isdigit() for character in item.values[0].value)
        and _semantic_tokens(item.values[0].value) <= question_tokens
        and _is_identifier_designating_column(
            columns[item.column.column_index].field_name,
            columns[item.column.column_index].display_name,
        )
        for item in entity_filters
    )


def normalize_missing_entity_filter(
    selection: EnumeratedPlanSelection,
    *,
    intent: IntentExtraction,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Agrega el filtro de entidad que el plan omitió, si la fuente lo admite.

    Solo cuando ningún filtro nombra la entidad y hay una única columna de
    texto que la designa. La exploración confirma después que el valor existe.
    """

    entity = (intent.entity or "").strip()
    if not entity or selection.dataset_index >= len(context.candidates):
        return selection
    # "presupuesto nacional" es el tema de la pregunta, no el nombre de una
    # entidad: filtrarlo como tal descartaba la fuente correcta.
    position = intent.topic.casefold().find(entity.casefold())
    written = intent.topic[position : position + len(entity)] if position >= 0 else entity
    if not any(character.isupper() or character.isdigit() for character in written):
        return selection
    columns = context.candidates[selection.dataset_index].columns
    entity_columns = [
        column
        for column in columns
        if _is_entity_designating_column(column.field_name, column.display_name)
        and not _is_identifier_designating_column(column.field_name, column.display_name)
        and column.data_type is ColumnDataType.TEXT
    ]
    if len(entity_columns) != 1:
        return selection
    entity_tokens = _semantic_tokens(entity)
    filtered = {item.column_index for item in selection.filters}
    if any(
        _is_entity_designating_column(columns[index].field_name, columns[index].display_name)
        for index in filtered
        if index < len(columns)
    ) or any(
        entity_tokens & _semantic_tokens(value) - _GENERIC_ENTITY_TOKENS
        for item in selection.filters
        for value in item.values
    ):
        return selection
    return selection.model_copy(
        update={
            "filters": (
                *selection.filters,
                FilterChoice(
                    column_index=entity_columns[0].index,
                    operator=FilterOperator.EQ,
                    value_type=ScalarType.TEXT,
                    values=(entity,),
                ),
            )
        }
    )


_DISTINCT_COUNT_RE = re.compile(
    r"\bcuant[oa]s\s+([a-z]{4,})\b[^.?!]*\b(?:distint|diferent)[oa]s\b"
    r"|\bcuant[oa]s\s+(?:distint|diferent)[oa]s\s+([a-z]{4,})\b"
)


def normalize_distinct_count(
    selection: EnumeratedPlanSelection,
    *,
    question: str,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Agrupa por el elemento contado cuando la pregunta pide los distintos.

    COUNT cuenta registros: sin agrupar por la estación, "¿cuántas estaciones
    distintas...?" respondía cuántas filas hay. Prefiere el código sobre el
    nombre, que puede repetirse.
    """

    if selection.operation is not QueryOperation.COUNT:
        return selection
    match = _DISTINCT_COUNT_RE.search(_normalized_phrase(question))
    if match is None or selection.dataset_index >= len(context.candidates):
        return selection
    noun = _semantic_tokens(match.group(1) or match.group(2))
    matching = [
        column
        for column in context.candidates[selection.dataset_index].columns
        if noun & _semantic_tokens(f"{column.field_name} {column.display_name}")
    ]
    proposed = selection.dimension_column_indexes
    if not matching or (
        proposed and (len(proposed) > 1 or proposed[0] not in {item.index for item in matching})
    ):
        return selection.model_copy(update={"limit": MAX_LIMIT}) if proposed else selection
    counted = min(
        matching,
        key=lambda column: (
            not _is_identifier_designating_column(column.field_name, column.display_name),
            column.index,
        ),
    )
    return selection.model_copy(
        update={"dimension_column_indexes": (counted.index,), "limit": MAX_LIMIT}
    )


def _require_entity_constraint_preserved(
    plan: QueryPlan,
    *,
    intent: IntentExtraction,
    context: EnumeratedPlanningContext,
) -> None:
    """Impide perder o contradecir una entidad explícita de alta confianza.

    Si la intención identifica una entidad específica, cualquier filtro
    inequívoco que preserve su valor cuenta como anclaje. Si no existe, una
    columna institucional o un identificador explícito en la propia entidad
    hacen obligatoria la restricción. La mera presencia de una columna auxiliar
    ``codigo``/``id`` no convierte un lugar o proyecto en identificador. No es
    una regla de pilot-005: es la frontera determinista que evita sustituir la
    entidad solicitada por otra sin bloquear filtros territoriales correctos.
    """

    entity = _without_legal_form((intent.entity or "").strip())
    if not entity:
        return
    candidate = context.candidates[plan.dataset_index]
    entity_column_indexes = {
        column.index
        for column in candidate.columns
        if _is_entity_designating_column(column.field_name, column.display_name)
    }
    identifier_column_indexes = {
        column.index
        for column in candidate.columns
        if _is_identifier_designating_column(column.field_name, column.display_name)
    }
    identifier_constraint_required = _entity_contains_explicit_identifier(entity)
    if not entity_column_indexes and not (
        identifier_column_indexes and identifier_constraint_required
    ):
        return
    # `contains` solo ancla la entidad si su texto la nombra completa: uno más
    # corto ("Justicia") dejaría pasar otras entidades.
    # La palabra que ya declara la columna ("sector") no hace falta en el valor.
    if any(
        item.operator is FilterOperator.CONTAINS
        and item.values
        and all(
            _contains_names_entity(
                entity, value.value, candidate.columns[item.column.column_index]
            )
            for value in item.values
        )
        for item in plan.filters
    ):
        return
    if _entity_identified_by_question_code(plan, intent.topic, candidate.columns):
        return
    grounded_filters = [
        item for item in plan.filters if item.operator in {FilterOperator.EQ, FilterOperator.IN}
    ]
    if any(
        _filter_unambiguously_grounds_entity(
            entity,
            tuple(value.value for value in item.values),
        )
        for item in grounded_filters
    ):
        return
    identifier_filters_relevant = bool(entity_column_indexes) or identifier_constraint_required
    matching_entity_filters = [
        item
        for item in plan.filters
        if item.column.column_index in entity_column_indexes
        and item.operator in {FilterOperator.EQ, FilterOperator.IN}
    ]
    matching_identifier_filters = [
        item
        for item in plan.filters
        if identifier_filters_relevant
        and item.column.column_index in identifier_column_indexes
        and item.operator in {FilterOperator.EQ, FilterOperator.IN}
    ]
    if not matching_entity_filters and not matching_identifier_filters:
        raise ValueError(
            "el plan omite la restricción de entidad requerida por la intención: "
            f"{entity!r} no aparece filtrado en ninguna columna de entidad o identificador "
            "del dataset"
        )
    raise ValueError(
        "el plan contradice o ambigua la entidad solicitada por la intención: "
        f"ningún filtro de entidad o identificador corresponde inequívocamente a {entity!r}"
    )


_VALUE_LISTING_RE = re.compile(
    r"^\W*(?:que|cuales(?:\s+son)?(?:\s+(?:los|las))?)\s+([a-z]{3,}[aeiou]s)\b"
)
_SINGLE_ANSWER_TOKENS = frozenset(
    {"mayor", "menor", "mas", "menos", "maximo", "minimo", "ultimo", "reciente"}
)


def requests_value_listing(question: str) -> bool:
    """Detecta preguntas que piden enumerar valores ("¿Qué clases de...?").

    Exige un sustantivo plural justo tras el interrogativo y descarta las que
    buscan un extremo o el último registro, que esperan una sola fila.
    """

    if _VALUE_LISTING_RE.match(_normalized_phrase(question).lstrip("¿ ")) is None:
        return False
    return not _semantic_tokens(question).intersection(_SINGLE_ANSWER_TOKENS)


def spanish_month_number(value: str) -> int | None:
    """Mes nombrado por `value`, o ``None`` si no es solo un nombre de mes."""

    return _SPANISH_MONTHS.get(_normalized_phrase(value))


def materialize_query_plan(
    selection: EnumeratedPlanSelection,
    *,
    intent: IntentExtraction,
    context: EnumeratedPlanningContext,
) -> QueryPlan:
    if selection.operation is not intent.operation:
        raise ValueError(
            "operation del plan debe coincidir con la intención: "
            f"{selection.operation.value} != {intent.operation.value}"
        )
    provenance = SelectionProvenance(
        origin=SelectionOrigin.INTENT,
        source_text=intent.topic,
    )
    plan = QueryPlan(
        dataset_index=selection.dataset_index,
        operation=selection.operation,
        dimensions=tuple(
            DimensionSelection(
                column=ColumnReference(column_index=index),
                provenance=provenance,
            )
            for index in selection.dimension_column_indexes
        ),
        metrics=tuple(
            MetricSelection(
                operation=item.operation,
                column=(
                    ColumnReference(column_index=item.column_index)
                    if item.column_index is not None
                    else None
                ),
                provenance=provenance,
            )
            for item in selection.metrics
        ),
        filters=tuple(
            FilterSelection(
                column=ColumnReference(column_index=item.column_index),
                operator=item.operator,
                values=tuple(
                    ScalarValue(type=item.value_type, value=value)
                    for value in item.values
                    if item.value_type is not None
                ),
                provenance=provenance,
            )
            for item in selection.filters
        ),
        order_by=tuple(
            SortSelection(
                target_kind=item.target_kind,
                target_index=item.target_index,
                direction=item.direction,
            )
            for item in selection.order_by
        ),
        textual_requests=selection.textual_requests,
        limit=selection.limit,
        needs_value_exploration=selection.needs_value_exploration,
        distinct=(
            selection.operation is QueryOperation.LOOKUP
            and not selection.order_by
            and len(selection.dimension_column_indexes) <= MAX_GROUP_BY_COLUMNS
            and requests_value_listing(intent.topic)
        ),
        purpose=f"{intent.operation.value}: {intent.topic}",
    )
    context.validate_references(plan)
    _require_entity_constraint_preserved(plan, intent=intent, context=context)
    return plan
