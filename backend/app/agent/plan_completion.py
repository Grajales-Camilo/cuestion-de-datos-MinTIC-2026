"""De la propuesta del modelo al plan que de verdad responde la pregunta (RF-205).

El modelo propone columnas y filtros; estas reglas completan lo que omitió y
corrigen lo que contradice a la pregunta. Lo que necesita el runtime:

- `ground_intent` e `intent_for_dataset`, antes de planear;
- `complete_plan`, para completar cada propuesta;
- `build_query_plan`, para rechazarla o convertirla en un `QueryPlan`.

El orden de las reglas importa y solo se decide en `complete_plan`.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from app.agent.column_roles import (
    GENERIC_ENTITY_TOKENS,
    GENERIC_QUANTITY_TOKENS,
    column_tokens,
    counts_action,
    dates_each,
    is_context_column,
    is_entity_column,
    is_generic_quantity_column,
    is_identifier_column,
    is_measure_column,
    is_rate_column,
    source_cutoff_part,
    temporal_rank,
)
from app.agent.llm_contracts import (
    EnumeratedPlanSelection,
    FilterChoice,
    IntentExtraction,
    MetricChoice,
    SortChoice,
    materialize_query_plan,
)
from app.agent.observed_filters import (
    ExploredColumnValues,
    validate_explored_filters,
    write_filters_as_observed,
)
from app.agent.query_plan import (
    ColumnDataType,
    ColumnOption,
    EnumeratedPlanningContext,
    FilterOperator,
    QueryOperation,
    QueryPlan,
    ScalarType,
    SortDirection,
    SortTargetKind,
)
from app.agent.question_constraints import omitted_constraints, restore_dropped_filters
from app.agent.question_reading import QuestionReading
from app.agent.spanish_text import SPANISH_MONTHS, normalized_phrase, semantic_tokens, words_of
from app.tools.soql_parser import MAX_LIMIT


def ground_intent(intent: IntentExtraction, question: QuestionReading) -> IntentExtraction:
    """Ajusta la intención a lo que dice la pregunta, sin conocer ninguna fuente."""

    return normalize_aggregate_intent(ground_intent_topic_in_question(intent, question), question)


def complete_plan(
    proposal: EnumeratedPlanSelection,
    *,
    intent: IntentExtraction,
    question: QuestionReading,
    context: EnumeratedPlanningContext,
    explored: tuple[ExploredColumnValues, ...] = (),
    carried_filters: tuple[FilterChoice, ...] = (),
) -> tuple[EnumeratedPlanSelection, IntentExtraction]:
    """Plan completo y la intención con la operación que finalmente aplica.

    `carried_filters` son los de la propuesta anterior, por si esta los olvidó.
    """

    plan = normalize_contains_value_type(normalize_metric_operation(proposal))
    plan = complete_filter_types(plan, context)
    intent = resolve_planned_operation(intent, plan, question=question, context=context)
    plan = normalize_system_owned_operation(plan, intent)
    # El orden se resuelve antes de agregar columnas, mientras sus posiciones
    # son todavía las que propuso el modelo.
    plan = normalize_omitted_sort_direction(plan, question=question)
    plan = normalize_sort_references(plan, context)
    plan = normalize_temporal_literals(plan)
    for rule in (
        # Las columnas que nombra la pregunta entran antes que las de contexto,
        # que solo ocupan el espacio sobrante.
        normalize_direct_quantity_lookup,
        normalize_lookup_total_column,
        # Los filtros de fecha quedan listos antes de mostrar sus columnas.
        normalize_explicit_date_filter,
        normalize_source_observation_cutoff_filters,
        normalize_lookup_output_columns,
        normalize_ranked_aggregate,
        normalize_extremum_sort_target,
    ):
        plan = rule(plan, question=question, context=context)
    plan = normalize_temporal_year_filters(plan, context)
    plan = normalize_distinct_count(plan, question=question, context=context)
    plan = normalize_missing_entity_filter(plan, intent=intent, context=context)
    plan = write_filters_as_observed(plan, explored)
    if plan.dataset_index < len(context.candidates):
        plan = restore_dropped_filters(
            plan,
            carried_filters,
            question=question,
            dataset=context.candidates[plan.dataset_index],
        )
    return plan, intent


def build_query_plan(
    plan: EnumeratedPlanSelection,
    *,
    intent: IntentExtraction,
    question: QuestionReading,
    context: EnumeratedPlanningContext,
    explored: tuple[ExploredColumnValues, ...],
) -> QueryPlan:
    """Convierte el plan completo, o explica con `ValueError` qué le falta."""

    _reject_total_for_a_breakdown(plan, question)
    _reject_sum_of_another_thing(plan, question, context)
    validate_explored_filters(plan, explored)
    _reject_omitted_constraints(plan, question, intent, context)
    return materialize_query_plan(plan, intent=intent, context=context)


# --- Intención ---------------------------------------------------------------


def ground_intent_topic_in_question(
    intent: IntentExtraction,
    question: QuestionReading,
) -> IntentExtraction:
    """Impide que un resumen del LLM borre términos literales de recuperación."""

    topic = " ".join(question.text.split()).strip()
    if not topic:
        return intent
    return intent.model_copy(update={"topic": topic[:300]})


def normalize_aggregate_intent(
    intent: IntentExtraction, question: QuestionReading
) -> IntentExtraction:
    """Distingue total acumulado de extremo de fila antes de planificar.

    Solo corrige MAX/MIN: un conteo, un promedio o una consulta directa son
    propuestas válidas para otras preguntas con las mismas palabras.
    """

    if (
        intent.operation in {QueryOperation.MAX, QueryOperation.MIN}
        and question.asks_accumulated
        and question.direction is not None
    ):
        return intent.model_copy(update={"operation": QueryOperation.SUM})
    return intent


def publishes_requested_measure(
    question: QuestionReading, context: EnumeratedPlanningContext
) -> bool:
    """¿El dataset ya publica como columna la cifra que nombra la pregunta?

    Es una pista del esquema, no una decisión: la misma columna puede ser una
    cifra ya cerrada (se consulta) o un parcial por fila (se suma).
    """

    if not context.candidates:
        return False
    columns = context.candidates[0].columns
    names = [semantic_tokens(column.field_name) for column in columns]
    has_total_concept = any(
        "total" in tokens and (tokens - {"total", "no"}) & question.tokens for tokens in names
    )
    has_gender_breakdown = (
        sum(bool(tokens & {"genero", "sexo", "hombre", "mujer"}) for tokens in names) >= 2
    )
    has_volume_column = any(tokens & {"tonelada", "volumen"} for tokens in names)
    return (
        (question.asks_quantity and has_total_concept)
        or (question.asks_by_gender and has_gender_breakdown)
        or (question.asks_rate and any(map(is_rate_column, columns)))
        or ("volumen" in question.tokens and has_volume_column)
        or _direct_quantity_column(question=question, context=context) is not None
    )


def intent_for_dataset(
    intent: IntentExtraction,
    *,
    question: QuestionReading,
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


def _grounded_institutional_term(
    intent: IntentExtraction,
    *,
    question: QuestionReading,
    columns: tuple[ColumnOption, ...],
) -> str | None:
    """Recupera una entidad omitida sin inventarla ni extraer texto libre."""

    if intent.entity is not None or not any(is_entity_column(column) for column in columns):
        return intent.entity
    grounded: list[tuple[int, int, str]] = []
    for term in intent.administrative_terms:
        normalized = normalized_phrase(term)
        tokens = semantic_tokens(term)
        if (
            normalized
            and normalized in question.phrase
            and len(tokens) >= 2
            and tokens.intersection(_INSTITUTION_HEAD_TOKENS)
        ):
            grounded.append((len(tokens), len(normalized), term))
    return max(grounded, default=(0, 0, None))[2]


_EXPLICIT_ROW_CARDINALITY_TOKENS = frozenset(
    {"registro", "fila", "dataset", "conjunto", "columna", "variable"}
)


def _names_quantity(word: str, token: str) -> bool:
    """ "visitante" nombra también la columna pegada `numvisitantes`."""

    return word == token or (len(word) >= 6 and token.endswith(word))


def _direct_quantity_column(
    *,
    question: QuestionReading,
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
    counted = question.counted
    if not question.asks_quantity or not counted:
        return None
    measures = [
        (column, column_tokens(column))
        for column in context.candidates[0].columns
        if is_measure_column(column)
    ]
    if not measures or counted & _EXPLICIT_ROW_CARDINALITY_TOKENS:
        return None
    scored = [
        (
            sum(
                any(_names_quantity(word, token) for token in tokens)
                for word in counted - GENERIC_QUANTITY_TOKENS
            ),
            column,
        )
        for column, tokens in measures
    ]
    best_score = max(score for score, _column in scored)
    if best_score > 0:
        # "becas de maestría" nombra `no_maestria` y no `no_maestria_virtual`:
        # a igual coincidencia gana la columna sin conceptos que nadie pidió.
        extra = {
            column.index: len(semantic_tokens(column.field_name) - counted)
            for column, _tokens in measures
        }
        best = [column for score, column in scored if score == best_score]
        fewest = min(extra[column.index] for column in best)
        best = [column for column in best if extra[column.index] == fewest]
        return best[0] if len(best) == 1 else None

    generic = [column for column, _tokens in measures if is_generic_quantity_column(column)]
    if not generic:
        generic = [column for column, _tokens in measures if counts_action(column, question.words)]
    return generic[0] if len(generic) == 1 else None


# --- Reglas ---


def _reject_total_for_a_breakdown(
    selection: EnumeratedPlanSelection, question: QuestionReading
) -> None:
    """Contar todas las filas no responde cómo se compone o distribuye algo."""

    if (
        selection.operation is QueryOperation.COUNT
        and not selection.dimension_column_indexes
        and question.asks_breakdown
    ):
        raise ValueError(
            "la pregunta pide un desglose y no un conteo total: "
            "agrupa por la categoría pedida o consulta sus columnas"
        )


def _has_something_to_sum(
    selection: EnumeratedPlanSelection, context: EnumeratedPlanningContext
) -> bool:
    columns = context.candidates[selection.dataset_index].columns
    return any(is_measure_column(column) and not is_rate_column(column) for column in columns)


def _rows_are_counted(question: QuestionReading, columns: tuple[ColumnOption, ...]) -> bool:
    """¿Cada fila es una de las cosas que la pregunta cuenta?"""

    return any(dates_each(column, question.counted_noun) for column in columns)


def _reject_sum_of_another_thing(
    selection: EnumeratedPlanSelection,
    question: QuestionReading,
    context: EnumeratedPlanningContext,
) -> None:
    """ "¿Cuántas suspensiones hubo?" no es la suma de los usuarios afectados.

    Solo actúa si cada fila es una de las cosas contadas, porque una columna le
    pone fecha, y la pregunta no nombra nada de la columna sumada.
    """

    if selection.operation is not QueryOperation.SUM or selection.dataset_index >= len(
        context.candidates
    ):
        return
    columns = context.candidates[selection.dataset_index].columns
    summed = [
        columns[item.column_index]
        for item in selection.metrics
        if item.column_index is not None and item.column_index < len(columns)
    ]
    if any(
        is_generic_quantity_column(column)
        or any(
            _names_quantity(word, token)
            for word in question.tokens
            for token in column_tokens(column)
        )
        for column in summed
    ) or not _rows_are_counted(question, columns):
        return
    raise ValueError(
        "la pregunta cuenta registros y el plan suma otra cosa "
        f"({', '.join(column.field_name for column in summed)}): usa count"
    )


def _reject_omitted_constraints(
    selection: EnumeratedPlanSelection,
    question: QuestionReading,
    intent: IntentExtraction,
    context: EnumeratedPlanningContext,
) -> None:
    """Una cifra de toda la tabla no responde por el lugar o periodo pedido."""

    if selection.dataset_index >= len(context.candidates):
        return
    missing = omitted_constraints(
        selection,
        question=question,
        intent=intent,
        dataset=context.candidates[selection.dataset_index],
    )
    if missing:
        raise ValueError(
            f"la pregunta restringe {' y '.join(missing)} y el plan no lo filtra; "
            "agrega el filtro en la columna que lo contiene"
        )


def normalize_metric_operation(selection: EnumeratedPlanSelection) -> EnumeratedPlanSelection:
    """La métrica manda sobre la etiqueta general del plan cuando discrepan.

    "¿Quién suma más?" llega a veces como `max` con una métrica `sum`: la
    métrica nombra la columna y el cálculo, así que es la propuesta concreta.
    """

    operations = {metric.operation for metric in selection.metrics}
    if selection.operation is QueryOperation.LOOKUP or len(operations) != 1:
        return selection
    return selection.model_copy(update={"operation": operations.pop()})


_COLUMN_SCALAR_TYPES = {
    ColumnDataType.NUMBER: ScalarType.NUMBER,
    ColumnDataType.INTEGER: ScalarType.INTEGER,
    ColumnDataType.BOOLEAN: ScalarType.BOOLEAN,
    ColumnDataType.DATE: ScalarType.DATE,
    ColumnDataType.DATETIME: ScalarType.DATETIME,
}


def complete_filter_types(
    selection: EnumeratedPlanSelection, context: EnumeratedPlanningContext
) -> EnumeratedPlanSelection:
    """Da a cada filtro el tipo de su columna si no lo trae o llama texto a una fecha."""

    if selection.dataset_index >= len(context.candidates):
        return selection
    columns = context.candidates[selection.dataset_index].columns

    def typed(item: FilterChoice) -> FilterChoice:
        if not item.values or item.column_index >= len(columns):
            return item
        kind = _COLUMN_SCALAR_TYPES.get(columns[item.column_index].data_type, ScalarType.TEXT)
        # Una fecha declarada como texto se exploraba como categoría y fallaba.
        date_as_text = (
            item.value_type is ScalarType.TEXT
            and item.operator is not FilterOperator.CONTAINS
            and kind in {ScalarType.DATE, ScalarType.DATETIME}
        )
        if item.value_type is not None and not date_as_text:
            return item
        return item.model_copy(update={"value_type": kind})

    return selection.model_copy(update={"filters": tuple(map(typed, selection.filters))})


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
    question: QuestionReading,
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
        (
            operation is QueryOperation.LOOKUP
            or (operation is QueryOperation.SUM and not _has_something_to_sum(selection, context))
        )
        and selection.operation is QueryOperation.COUNT
        and question.asks_how_many
        and not publishes_requested_measure(question, context)
    ):
        operation = QueryOperation.COUNT
    elif (
        # Cada fila es una de las cosas contadas: no hay nada que sumar.
        operation is QueryOperation.SUM
        and selection.operation is QueryOperation.COUNT
        and _rows_are_counted(question, context.candidates[selection.dataset_index].columns)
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
        and question.asks_how_much
    ):
        operation = QueryOperation.SUM
    columns = context.candidates[selection.dataset_index].columns
    if operation is QueryOperation.SUM and any(
        item.column_index is not None
        and item.column_index < len(columns)
        and is_rate_column(columns[item.column_index])
        for item in selection.metrics
    ):
        operation = QueryOperation.LOOKUP
    if operation is intent.operation:
        return intent
    return intent.model_copy(update={"operation": operation})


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


def normalize_omitted_sort_direction(
    selection: EnumeratedPlanSelection, *, question: QuestionReading
) -> EnumeratedPlanSelection:
    """Ordena según el extremo pedido cuando el modelo no dijo en qué sentido.

    El contrato asume ascendente: "¿qué municipio tiene la mayor tasa?"
    devolvía el menor como respuesta verificada. Un sentido explícito se respeta.
    """

    direction = question.direction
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


def normalize_direct_quantity_lookup(
    selection: EnumeratedPlanSelection,
    *,
    question: QuestionReading,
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


def normalize_lookup_total_column(
    selection: EnumeratedPlanSelection,
    *,
    question: QuestionReading,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Incluye la columna total en preguntas de cantidad, sin quitar las demás."""

    if selection.operation is not QueryOperation.LOOKUP or not question.asks_total:
        return selection
    if selection.dataset_index >= len(context.candidates):
        return selection
    columns = context.candidates[selection.dataset_index].columns
    totals = [
        column
        for column in columns
        if "total" in semantic_tokens(column.field_name)
        and question.tokens & semantic_tokens(column.field_name)
    ]
    if not totals:
        return selection
    best = max(
        totals,
        key=lambda column: (
            len(question.tokens & semantic_tokens(column.field_name)),
            -column.index,
        ),
    )
    return _with_dimensions(
        selection,
        tuple(dict.fromkeys((*selection.dimension_column_indexes, best.index)))[:8],
    )


def normalize_explicit_date_filter(
    selection: EnumeratedPlanSelection,
    *,
    question: QuestionReading,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Materializa una fecha diaria explícita sobre la mejor columna temporal."""

    if selection.dataset_index >= len(context.candidates):
        return selection
    moment = question.asked_moment
    if moment is None:
        return selection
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
        clock = moment.clock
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

    def score(column: ColumnOption) -> tuple[int, int]:
        tokens = column_tokens(column)
        overlap = sum(
            any(word == token or (len(word) >= 4 and word in token) for token in tokens)
            for word in question.tokens
        )
        return overlap, -column.index

    column = max(temporal, key=score)
    # "Calendar date" de Socrata llega como DATE pero guarda hora; si la
    # pregunta la da, se compara contra el instante y no contra el día.
    value_type = (
        ScalarType.DATE
        if column.data_type is ColumnDataType.DATE and moment.hour is None
        else ScalarType.DATETIME
    )
    day = moment.date
    if value_type is ScalarType.DATE:
        start, end = day.isoformat(), (day + timedelta(days=1)).isoformat()
    else:
        # Con hora explícita se acota a ese minuto; traer el día completo
        # devolvía mediciones de otras horas como si respondieran la pregunta.
        instant = datetime(day.year, day.month, day.day, moment.hour or 0, moment.minute or 0)
        width = timedelta(minutes=1) if moment.hour is not None else timedelta(days=1)
        start, end = instant.isoformat(), (instant + width).isoformat()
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


def normalize_source_observation_cutoff_filters(
    selection: EnumeratedPlanSelection,
    *,
    question: QuestionReading,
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
    cutoff = question.source_cutoff
    if cutoff is None:
        return selection
    observed = cutoff.date
    remaining = cutoff.remaining_phrase
    columns = context.candidates[selection.dataset_index].columns

    def derived_only_from_source_cutoff(item: FilterChoice) -> bool:
        if item.column_index >= len(columns) or not item.values:
            return False
        values = {str(value).casefold() for value in item.values}
        match source_cutoff_part(columns[item.column_index]):
            case "year":
                return str(observed.year) in values and not re.search(
                    rf"\b{observed.year}\b", remaining
                )
            case "week":
                return str(observed.isocalendar().week) in values and "semana" not in remaining
            case "month":
                return str(observed.month) in values and not (
                    cutoff.month_name in remaining or "mes" in remaining
                )
            case "day":
                return str(observed.day) in values and "dia" not in remaining
            case "date":
                return any(
                    value.startswith(observed.isoformat()) for value in values
                ) and not re.search(
                    r"\b\d{1,2}\s+de\s+(?:" + "|".join(SPANISH_MONTHS) + r")\s+de\s+\d{4}\b",
                    remaining,
                )
        return False

    filters = tuple(item for item in selection.filters if not derived_only_from_source_cutoff(item))
    return (
        selection
        if filters == selection.filters
        else selection.model_copy(update={"filters": filters})
    )


def _unasked_breakdowns(question: QuestionReading, columns: tuple[ColumnOption, ...]) -> set[int]:
    """Desgloses de una cifra general cuando la pregunta solo pide la general.

    "La deserción" es la columna `deserción`; `deserción_primaria` y
    `deserción_media` son partes que nadie pidió. Exige que la pregunta nombre
    entera la columna general y nada de lo que distingue a cada parte.
    """

    if question.wants_parts:
        return set()

    def asked(word: str) -> bool:
        return bool(semantic_tokens(word) & question.output_tokens)

    words = {
        column.index: words_of(column.display_name.replace("_", " "))
        for column in columns
        if is_measure_column(column)
    }
    parts: set[int] = set()
    for general in words.values():
        if general and all(map(asked, general)):
            parts |= {
                index
                for index, names in words.items()
                if general < names
                and not any(map(asked, names - general))
                # Un total o una tasa no es una parte: es otra forma de medir.
                and not semantic_tokens(" ".join(names - general)) & _OTHER_MEASURE_TOKENS
            }
    return parts


_OTHER_MEASURE_TOKENS = GENERIC_QUANTITY_TOKENS | {"tasa", "porcentaje", "promedio", "valor"}


def normalize_lookup_output_columns(
    selection: EnumeratedPlanSelection,
    *,
    question: QuestionReading,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Completa LOOKUP con lo que nombra la pregunta y su contexto.

    Las columnas que eligió el modelo se conservan, salvo un desglose que nadie
    pidió; las que agrega esta regla solo ocupan el espacio que quede.
    """

    if selection.operation is not QueryOperation.LOOKUP or not context.candidates:
        return selection
    columns = context.candidates[selection.dataset_index].columns
    if question.asks_whole_record:
        all_indexes = tuple(
            dict.fromkeys(
                (*selection.dimension_column_indexes, *(column.index for column in columns))
            )
        )[:8]
        return _with_dimensions(selection.model_copy(update={"metrics": ()}), all_indexes)
    words = question.output_tokens
    filter_indexes = tuple(
        item.column_index for item in selection.filters if item.column_index < len(columns)
    )
    tokens_by_column = {column.index: column_tokens(column) for column in columns}
    relevance = {
        column.index: sum(
            any(
                word == token or (len(word) >= 4 and word in token)
                for token in tokens_by_column[column.index]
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
            if any(word == token or word in token for token in tokens_by_column[column.index])
        ]
        if not matching:
            continue
        best = max(relevance[index] for index in matching)
        relevant_indexes.update(index for index in matching if relevance[index] == best)
    relevant = tuple(sorted(relevant_indexes, key=lambda index: (-relevance[index], index)))
    identifiers = tuple(column.index for column in columns if is_context_column(column))
    proposed = selection.dimension_column_indexes
    unasked = _unasked_breakdowns(
        question,
        tuple(columns[i] for i in dict.fromkeys((*relevant, *proposed)) if i < len(columns)),
    )
    # Una columna que filtra u ordena el resultado sigue siendo necesaria.
    unasked -= set(filter_indexes) | {
        proposed[item.target_index]
        for item in selection.order_by
        if item.target_kind is SortTargetKind.DIMENSION and item.target_index < len(proposed)
    }
    relevant = tuple(index for index in relevant if index not in unasked)
    proposed = tuple(index for index in proposed if index not in unasked)
    # Al enumerar valores, una fecha o un municipio que nadie pidió vuelve
    # distinta cada fila y oculta la lista.
    if question.lists_values and not selection.order_by:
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
    if not question.asks_latest:
        return normalized
    temporal = sorted(
        (rank, position)
        for position, index in enumerate(dimensions)
        if (rank := temporal_rank(columns[index])) is not None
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


#: Límite que trae el contrato cuando el modelo no acota el resultado.
_DEFAULT_SELECTION_LIMIT = 100


def normalize_ranked_aggregate(
    selection: EnumeratedPlanSelection,
    *,
    question: QuestionReading,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Completa la agrupación, el orden y el tope que el ranking dejó sin fijar.

    El orden por métrica y el tope que propone el modelo se respetan; solo un
    número explícito en la pregunta ("los cinco...") prevalece sobre su tope.
    """

    direction = question.direction
    if direction is None or not selection.metrics:
        return selection
    dimensions = selection.dimension_column_indexes
    if not dimensions and selection.dataset_index < len(context.candidates):
        candidates = [
            column
            for column in context.candidates[selection.dataset_index].columns
            if column.data_type is ColumnDataType.TEXT
        ]
        ranked = sorted(
            candidates,
            key=lambda column: (
                len(question.tokens & semantic_tokens(column.display_name)),
                -column.index,
            ),
            reverse=True,
        )
        if ranked and question.tokens & semantic_tokens(ranked[0].display_name):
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
    top_n = question.top_n
    if top_n is not None:
        update["limit"] = top_n
    elif selection.limit == _DEFAULT_SELECTION_LIMIT:
        update["limit"] = 1
    return selection.model_copy(update=update)


def normalize_extremum_sort_target(
    selection: EnumeratedPlanSelection,
    *,
    question: QuestionReading,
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
    direction = question.direction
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


def normalize_temporal_year_filters(
    selection: EnumeratedPlanSelection,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Expande `= YYYY` o `contains YYYY` sobre una fecha a un rango anual verificable."""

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
            item.operator in {FilterOperator.EQ, FilterOperator.CONTAINS}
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


def normalize_distinct_count(
    selection: EnumeratedPlanSelection,
    *,
    question: QuestionReading,
    context: EnumeratedPlanningContext,
) -> EnumeratedPlanSelection:
    """Agrupa por el elemento contado cuando la pregunta pide los distintos.

    COUNT cuenta registros: sin agrupar por la estación, "¿cuántas estaciones
    distintas...?" respondía cuántas filas hay. Prefiere el código sobre el
    nombre, que puede repetirse.
    """

    if selection.operation is not QueryOperation.COUNT:
        return selection
    noun = question.counted_distinct
    if not noun or selection.dataset_index >= len(context.candidates):
        return selection
    matching = [
        column
        for column in context.candidates[selection.dataset_index].columns
        if noun & column_tokens(column)
    ]
    proposed = selection.dimension_column_indexes
    if not matching or (
        proposed and (len(proposed) > 1 or proposed[0] not in {item.index for item in matching})
    ):
        return selection.model_copy(update={"limit": MAX_LIMIT}) if proposed else selection
    counted = min(
        matching,
        key=lambda column: (
            not is_identifier_column(column),
            column.index,
        ),
    )
    return selection.model_copy(
        update={"dimension_column_indexes": (counted.index,), "limit": MAX_LIMIT}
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
        if is_entity_column(column)
        and not is_identifier_column(column)
        and column.data_type is ColumnDataType.TEXT
    ]
    if len(entity_columns) != 1:
        return selection
    entity_tokens = semantic_tokens(entity)
    filtered = {item.column_index for item in selection.filters}
    if any(is_entity_column(columns[index]) for index in filtered if index < len(columns)) or any(
        entity_tokens & semantic_tokens(value) - GENERIC_ENTITY_TOKENS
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
