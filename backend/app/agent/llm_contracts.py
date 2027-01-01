"""Contratos estructurados y acotados para la participación del LLM."""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.agent.column_roles import (
    GENERIC_ENTITY_TOKENS,
    IDENTIFIER_TOKENS,
    column_tokens,
    is_entity_column,
    is_identifier_column,
)
from app.agent.query_plan import (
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
from app.agent.question_reading import QuestionReading
from app.agent.spanish_text import semantic_tokens
from app.quality.claim_labels import (
    label_grounded_in_text,
)
from app.quality.claims import BuiltClaim, find_orphan_figures
from app.quality.grounded_facts import GroundedSynthesisClosing, GroundedSynthesisConnector
from app.tools.soql_parser import MAX_GROUP_BY_COLUMNS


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

    @model_validator(mode="before")
    @classmethod
    def _count_ignores_its_column(cls, value: object) -> object:
        """`count` siempre es count(*): una columna sobrante no cambia el plan."""

        if isinstance(value, dict) and value.get("operation") in {
            QueryOperation.COUNT,
            QueryOperation.COUNT.value,
        }:
            return {key: item for key, item in value.items() if key != "column_index"}
        return value

    @model_validator(mode="after")
    def _shape(self) -> MetricChoice:
        requires_column = self.operation not in {
            QueryOperation.COUNT,
            QueryOperation.LOOKUP,
        }
        if requires_column and self.column_index is None:
            raise ValueError(f"{self.operation.value} requiere column_index")
        if self.operation is QueryOperation.LOOKUP:
            raise ValueError("lookup se representa mediante dimension_column_indexes")
        return self


#: Nombres de tipo que un modelo toma de JSON o SQL y no dicen si la columna es
#: texto, número o fecha: el tipo lo resuelve el esquema de la fuente.
_UNINFORMATIVE_TYPE_NAMES = frozenset({"string", "str", "varchar", "char"})


class FilterChoice(_LLMOutput):
    column_index: int = Field(ge=0)
    operator: FilterOperator
    value_type: ScalarType | None = None
    values: tuple[str, ...] = Field(default_factory=tuple, max_length=100)

    @model_validator(mode="before")
    @classmethod
    def _read_type_name(cls, value: object) -> object:
        """Lee el tipo sin importar mayúsculas; si no informa, queda sin tipo."""

        if not isinstance(value, dict) or not isinstance(value.get("value_type"), str):
            return value
        name = value["value_type"].strip().casefold()
        return {**value, "value_type": None if name in _UNINFORMATIVE_TYPE_NAMES else name}

    @model_validator(mode="after")
    def _shape(self) -> FilterChoice:
        if self.operator in {FilterOperator.IS_NULL, FilterOperator.IS_NOT_NULL}:
            if self.value_type is not None or self.values:
                raise ValueError("los filtros null no aceptan tipo ni valores")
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
            dropped_empty_metric = False
            for item in metrics:
                if not isinstance(item, dict):
                    remaining_metrics.append(item)
                    continue
                item_operation = item.get("operation")
                column_index = item.get("column_index")
                if item_operation in {
                    QueryOperation.LOOKUP,
                    QueryOperation.LOOKUP.value,
                } and {key for key, field in item.items() if field is not None} == {"operation"}:
                    # Repite la operación del plan sin nombrar columna: no pide nada.
                    dropped_empty_metric = True
                    continue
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
            if recovered_indexes or dropped_empty_metric:
                recovered["metrics"] = remaining_metrics

        return recovered


#: Más de tres fuentes plausibles es señal de que ninguna se distingue.
MAX_CHOSEN_SOURCES = 3


class SourceChoice(_LLMOutput):
    """Fuentes de una lista numerada que pueden contestar la pregunta, o ninguna."""

    source_indexes: tuple[int, ...] = Field(default_factory=tuple)


class SynthesisPoint(_LLMOutput):
    """Uno o dos hechos de la lista que se cuentan juntos."""

    facts: tuple[int, ...] = Field(min_length=1)
    connector: GroundedSynthesisConnector = GroundedSynthesisConnector.ADEMAS


class SynthesisOutline(_LLMOutput):
    """Orden de los hechos en la respuesta; el código arma y valida el plan."""

    points: tuple[SynthesisPoint, ...] = Field(min_length=1)
    closing: GroundedSynthesisClosing = GroundedSynthesisClosing.SIN_CIERRE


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


def _entity_contains_explicit_identifier(entity: str) -> bool:
    """Distingue una referencia de código de un nombre o lugar ordinario.

    Una columna auxiliar ``codigo``/``id`` no basta para convertir cualquier
    ``intent.entity`` en un identificador obligatorio. La protección se activa
    cuando la propia entidad contiene un token alfanumérico inequívoco
    (``PRY00062``) o declara un concepto de identificador junto a un número.
    """

    tokens = semantic_tokens(entity)
    has_alphanumeric_code = any(
        any(character.isalpha() for character in token)
        and any(character.isdigit() for character in token)
        for token in tokens
    )
    has_labeled_numeric_code = bool(tokens & IDENTIFIER_TOKENS) and any(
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

    entity_tokens = semantic_tokens(entity)
    value_tokens = semantic_tokens(value)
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
    if len(smaller) == 1 and smaller <= GENERIC_ENTITY_TOKENS:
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
    value_tokens = semantic_tokens(value)
    declared = column_tokens(column)
    return (
        bool(value_tokens - GENERIC_ENTITY_TOKENS - declared)
        and semantic_tokens(entity) - declared <= value_tokens
    )


def _entity_identified_by_question_code(
    plan: QueryPlan, question: QuestionReading, columns: tuple[ColumnOption, ...]
) -> bool:
    """Acepta el código de la entidad que la propia pregunta escribe.

    "la empresa 82, ACUEDUCTO..." queda identificada por `id_empresa = 82`;
    exigir además el nombre descartaba la consulta correcta. Todos los filtros
    de entidad deben ser códigos así: uno con otro nombre sigue siendo ambiguo.
    """

    entity_filters = [
        item
        for item in plan.filters
        if is_entity_column(columns[item.column.column_index])
    ]
    return bool(entity_filters) and all(
        item.operator is FilterOperator.EQ
        and any(character.isdigit() for character in item.values[0].value)
        and semantic_tokens(item.values[0].value) <= question.tokens
        and is_identifier_column(columns[item.column.column_index])
        for item in entity_filters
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
        if is_entity_column(column)
    }
    identifier_column_indexes = {
        column.index
        for column in candidate.columns
        if is_identifier_column(column)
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
    if _entity_identified_by_question_code(plan, QuestionReading(intent.topic), candidate.columns):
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
            and QuestionReading(intent.topic).lists_values
        ),
        purpose=f"{intent.operation.value}: {intent.topic}",
    )
    context.validate_references(plan)
    _require_entity_constraint_preserved(plan, intent=intent, context=context)
    return plan
