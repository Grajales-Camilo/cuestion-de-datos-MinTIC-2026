"""Recuperación multiquery determinista para candidatos del catálogo.

Satisface RF-201/RF-302/RF-303: amplía cobertura usando únicamente partes
estructuradas de la intención, deduplica por ID real y conserva trazabilidad
de las consultas que aportaron cada candidato.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.agent.llm_contracts import IntentExtraction
from app.agent.source_selection import spread_candidates
from app.catalog.search import CatalogSearchItem, CatalogSearchSummary
from app.quality.claim_labels import STOPWORDS

#: Fuentes consultables que cada consulta puede aportar fuera del ranking general.
RESERVED_PER_QUERY = 3

CatalogSearcher = Callable[[str, int], Awaitable[CatalogSearchSummary]]


@dataclass(frozen=True)
class RetrievedCandidate:
    item: CatalogSearchItem
    score: float
    matched_queries: tuple[str, ...]
    best_rank: int
    #: Solo apareció al buscar entre las fuentes consultables: no compitió con
    #: todo el catálogo, así que su posición no prueba que trate del tema.
    reserved: bool = False
    #: La mejor entre las comparadas al elegir fuentes (`source_selection`).
    first_choice: bool = False


@dataclass(frozen=True)
class MultiQueryRetrievalResult:
    queries: tuple[str, ...]
    candidates: tuple[RetrievedCandidate, ...]
    #: Llamadas al modelo que costó elegirlas; cuentan en el presupuesto.
    llm_calls: int = 0


def build_query_variants(intent: IntentExtraction) -> tuple[str, ...]:
    """Construye variantes acotadas sin tesauros ni texto generado libre."""

    topic = intent.topic.strip()
    qualifiers = tuple(
        value.strip()
        for value in (intent.entity, intent.territory, intent.period)
        if value and value.strip()
    )
    administrative = tuple(
        value.strip() for value in intent.administrative_terms if value.strip()
    )
    words = _intent_tokens(intent)
    structural: tuple[str, ...] = ()
    if "sexo" in words and words.intersection({"planta", "empleo", "entidad", "ministerio"}):
        structural += ("caracterizacion empleo publico genero hombre mujer",)
    if "volumen" in words and "limpieza" in words:
        structural += ("toneladas limpieza urbana residuos",)
    raw = (
        " ".join((topic, *qualifiers)),
        topic,
        " ".join((topic, *administrative)),
        " ".join((topic, intent.operation.value)),
        *structural,
    )
    normalized = (" ".join(value.split()) for value in raw)
    return tuple(dict.fromkeys(value for value in normalized if len(value) >= 3))


def _intent_tokens(intent: IntentExtraction) -> set[str]:
    value = " ".join((intent.topic, intent.entity or "", *intent.administrative_terms))
    plain = unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
    return set(re.findall(r"[a-z0-9]+", plain))


def _candidate_score(item: CatalogSearchItem, *, rank: int, matches: int) -> float:
    reciprocal_rank = 1.0 / (rank + 1)
    official = 0.08 if item.publisher_verification_status == "verified" else 0.0
    eligible = 0.08 if item.eligibility_status == "eligible" else -0.60
    freshness = -0.08 if item.index_stale else 0.0
    coverage = min(0.12, max(0, matches - 1) * 0.04)
    score = item.similarity + reciprocal_rank * 0.15
    return round(score + official + eligible + freshness + coverage, 8)


def _explicit_intent_boost(item: CatalogSearchItem, intent: IntentExtraction) -> float:
    """Premia el vocabulario que comparten la intención y el dataset (RF-302).

    Los conectores ("de", "la", "por"...) no cuentan: casi todo título en
    español los contiene, así que sumaban puntos a datasets de otro tema y
    podían agotar el tope antes que una coincidencia real (T-617, pilot-002).
    """

    def tokens(value: str) -> set[str]:
        plain = unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
        observed = set(re.findall(r"[a-z0-9]+", plain)) - STOPWORDS
        return {
            token[:-1] if token.endswith("s") and len(token) > 4 else token
            for token in observed
        }

    searchable = tokens(" ".join((item.name, *(item.columns_all or item.columns_preview))))
    explicit = tokens(
        " ".join(
            (
                intent.topic,
                intent.entity or "",
                *intent.administrative_terms,
            )
        )
    )
    if "sexo" in explicit:
        explicit.update({"genero", "hombre", "mujer"})
    if "volumen" in explicit:
        explicit.update({"tonelada"})
    overlap = len(searchable.intersection(explicit))
    return min(1.5, overlap * 0.26)


async def retrieve_candidates_multiquery(
    intent: IntentExtraction,
    *,
    searcher: CatalogSearcher,
    eligible_searcher: CatalogSearcher | None = None,
    per_query: int = 25,
    reserved_per_query: int = RESERVED_PER_QUERY,
    limit: int = 10,
) -> MultiQueryRetrievalResult:
    if not 1 <= per_query <= 25:
        raise ValueError("per_query debe estar entre 1 y 25")
    if not 1 <= limit <= 25:
        raise ValueError("limit debe estar entre 1 y 25")

    queries = build_query_variants(intent)
    reserved: set[str] = set()
    observed: dict[str, tuple[CatalogSearchItem, list[str], int]] = {}
    for query in queries:
        summary = await searcher(query, per_query)
        for rank, item in enumerate(summary.results):
            previous = observed.get(item.dataset_id)
            if previous is None:
                observed[item.dataset_id] = (item, [query], rank)
                continue
            best_item, matched, best_rank = previous
            if query not in matched:
                matched.append(query)
            if item.similarity > best_item.similarity:
                best_item = item
            observed[item.dataset_id] = (best_item, matched, min(best_rank, rank))
    if eligible_searcher is not None:
        # El catálogo tiene miles de fuentes que no se pueden consultar y
        # llenaban todos los cupos. Las consultables más afines entran siempre.
        for query in queries:
            summary = await eligible_searcher(query, reserved_per_query)
            for item in summary.results:
                previous = observed.get(item.dataset_id)
                if previous is None:
                    # Sin premio por posición: no compitió con el resto.
                    observed[item.dataset_id] = (item, [query], per_query)
                    reserved.add(item.dataset_id)
                elif item.dataset_id in reserved and query not in previous[1]:
                    previous[1].append(query)

    candidates = [
        RetrievedCandidate(
            item=item,
            score=round(
                _candidate_score(item, rank=best_rank, matches=len(matched))
                + _explicit_intent_boost(item, intent),
                8,
            ),
            matched_queries=tuple(matched),
            best_rank=best_rank,
            reserved=item.dataset_id in reserved,
        )
        for item, matched, best_rank in observed.values()
    ]
    candidates.sort(key=lambda candidate: (-candidate.score, candidate.item.dataset_id))
    spread = spread_candidates(candidates, question=intent.topic)
    return MultiQueryRetrievalResult(queries=queries, candidates=tuple(spread[:limit]))
