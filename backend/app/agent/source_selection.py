"""Qué fuentes del catálogo vale la pena revisar para una pregunta (RF-302).

La búsqueda ordena por parecido de palabras; con más de mil fuentes abiertas,
muchas se parecen sin servir: otra ciudad, otra entidad o un inventario de
documentos. Aquí se ordena esa lista y se lee, una sola vez, cuáles contestan.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from app.agent.column_roles import action_stems
from app.agent.llm_contracts import MAX_CHOSEN_SOURCES, SourceChoice
from app.agent.question_reading import QuestionReading
from app.agent.spanish_text import fold_text, semantic_tokens, words_of
from app.quality.claim_labels import (
    classify_column_relevance,
    column_is_explicitly_requested,
    humanize_field_name,
    intent_relevance_tokens,
)

if TYPE_CHECKING:
    from app.agent.multiquery_retrieval import MultiQueryRetrievalResult, RetrievedCandidate

#: Fuentes consultables que se comparan antes de revisar alguna a fondo.
SOURCES_TO_COMPARE = 20
#: Integrantes de una serie (misma entidad, mismas columnas) que compiten juntos.
MAX_PER_SERIES = 3
_DESCRIPTION_MAX_CHARS = 150
_COLUMNS_SHOWN = 10

#: Listas que la ley de transparencia obliga a publicar: describen documentos
#: de la entidad, no la actividad que estos registran.
_ADMINISTRATIVE_INVENTORY_RE = re.compile(
    r"\bactivos?\s+(?:de\s+)?(?:la\s+)?informacion\b"
    r"|\binformacion\s+(?:publica\s+)?(?:clasificada|reservada)\b"
    r"|\bclasificada\s+y\s+reservada\b"
    r"|\besquema\s+de\s+publicacion\b"
    r"|\bretencion\s+documental\b"
)


def is_administrative_inventory(text: str) -> bool:
    return _ADMINISTRATIVE_INVENTORY_RE.search(fold_text(text)) is not None


def spread_candidates(
    ranked: Sequence[RetrievedCandidate], *, question: str
) -> list[RetrievedCandidate]:
    """Deja espacio a fuentes distintas sin descartar ninguna.

    Los integrantes sobrantes de una misma serie pasan atrás y los inventarios
    administrativos al final, salvo que la pregunta sea por uno de ellos.
    """

    wants_inventory = is_administrative_inventory(question)
    seen: Counter[tuple[str | None, tuple[str, ...]]] = Counter()
    first, repeated, inventories = [], [], []
    for candidate in ranked:
        item = candidate.item
        if not wants_inventory and is_administrative_inventory(item.name):
            inventories.append(candidate)
            continue
        if item.columns_all:
            series = (item.publisher, tuple(sorted(item.columns_all)))
            seen[series] += 1
            if seen[series] > MAX_PER_SERIES:
                repeated.append(candidate)
                continue
        first.append(candidate)
    return [*first, *repeated, *inventories]


def comparable_sources(retrieval: MultiQueryRetrievalResult) -> tuple[RetrievedCandidate, ...]:
    """Las primeras fuentes que sí se pueden consultar."""

    return tuple(
        candidate
        for candidate in retrieval.candidates
        if candidate.item.eligibility_status == "eligible"
    )[:SOURCES_TO_COMPARE]


def _requested_columns(candidate: RetrievedCandidate, question: QuestionReading) -> list[str]:
    """Columnas cuyo nombre entero está en la pregunta: `hallazgos_administrativos`.

    Al menos dos palabras, y ninguna ajena: `precio_promedio_publicado` no
    prueba que la fuente trate del precio por el que se pregunta.
    """

    item = candidate.item
    found = []
    for name in item.columns_all or item.columns_preview:
        if classify_column_relevance(name) != "primary":
            continue
        words = words_of(humanize_field_name(name) or name)
        actions = action_stems(question.words)
        if len(words) >= 2 and all(
            semantic_tokens(word) & question.tokens or action_stems((word,)) & actions
            for word in words
        ):
            found.append(name)
    return found


def source_cards(
    candidates: Sequence[RetrievedCandidate], *, question: str = ""
) -> list[dict[str, Any]]:
    """Ficha corta de cada fuente; las columnas repetidas se citan una vez.

    Llegan en orden alfabético y solo caben unas pocas: van primero las que
    comparten palabras con la pregunta.
    """

    asked = intent_relevance_tokens(question, ())

    cards: list[dict[str, Any]] = []
    shown: dict[tuple[str, ...], int] = {}
    for index, candidate in enumerate(candidates):
        item = candidate.item
        card: dict[str, Any] = {"index": index, "title": item.name, "publisher": item.publisher}
        about = " ".join((item.description or "").split())
        if about and fold_text(about) != fold_text(item.name):
            card["about"] = about[:_DESCRIPTION_MAX_CHARS]
        columns = tuple(item.columns_all or item.columns_preview)
        if columns in shown:
            card["same_columns_as"] = shown[columns]
        elif columns:
            shown[columns] = index
            named = _requested_columns(candidate, QuestionReading(question))
            related = [
                name
                for name in columns
                if column_is_explicitly_requested(
                    humanize_field_name(name) or name, requested_tokens=asked
                )
            ]
            ordered = dict.fromkeys((*named, *related, *columns))
            card["columns"] = list(ordered)[:_COLUMNS_SHOWN]
        cards.append(card)
    return cards


def keep_chosen_sources(
    retrieval: MultiQueryRetrievalResult,
    compared: Sequence[RetrievedCandidate],
    choice: SourceChoice,
    *,
    question: str = "",
) -> MultiQueryRetrievalResult:
    """Deja solo las fuentes elegidas, en su orden.

    Pasa adelante la que publica una columna con el nombre de lo pedido. Si el
    modelo no eligió ninguna y se pide una cantidad, se revisa la primera así.

    Si la más parecida no se puede consultar, se conserva delante: el runtime
    la descarta sin gastar y el usuario se entera de que existía.
    """

    indexes = list(dict.fromkeys(choice.source_indexes))
    valid = [index for index in indexes if 0 <= index < len(compared)][:MAX_CHOSEN_SOURCES]
    if indexes and not valid:
        raise ValueError("la elección solo cita fuentes que no están en la lista")
    asked = QuestionReading(question)
    if valid:
        valid.sort(key=lambda index: not _requested_columns(compared[index], asked))
        chosen = [
            replace(compared[index], first_choice=position == 0)
            for position, index in enumerate(valid)
        ]
    elif asked.asks_how_many:
        chosen = [item for item in compared if _requested_columns(item, asked)][:1]
    else:
        chosen = []
    best = retrieval.candidates[0]
    unavailable = [best] if best.item.eligibility_status != "eligible" else []
    return replace(retrieval, candidates=(*unavailable, *chosen))
