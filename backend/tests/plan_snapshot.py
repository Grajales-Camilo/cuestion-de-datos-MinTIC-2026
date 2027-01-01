"""Planes que produce el agente para muchas propuestas del modelo, sin llamarlo.

Recorre las preguntas de las suites contra los esquemas reales de sus fuentes
(solo nombres y tipos de columna). Las propuestas, la intención y los valores
explorados se generan con una semilla fija: muchas son malas a propósito,
porque las reglas existen para corregirlas. No mide aciertos; muestra si un
cambio en las reglas altera algún plan.

    python -m tests.plan_snapshot --dump planes.txt   # texto completo, para comparar
    python -m tests.plan_snapshot --update            # acepta los planes actuales
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import random
import re
from pathlib import Path
from types import SimpleNamespace

import yaml

from app.agent.deterministic_runtime import (
    DeterministicRuntimeDependencies,
    DeterministicToolInfrastructureError,
    ProfiledCandidate,
    run_deterministic_agent,
)
from app.agent.llm_contracts import EnumeratedPlanSelection, IntentExtraction
from app.agent.multiquery_retrieval import MultiQueryRetrievalResult
from app.agent.observed_filters import ExploredColumnValues, pending_exploration_filter
from app.agent.plan_validator import ObservedColumn, ObservedDatasetSchema
from app.agent.query_plan import ColumnOption, DatasetOption

FIXTURES = Path(__file__).parent / "fixtures"
SCHEMAS_PATH = FIXTURES / "plan_snapshot_schemas.json"
SNAPSHOT_PATH = FIXTURES / "plan_snapshot.json"
GOLDEN_DIR = Path(__file__).parents[1] / "eval" / "golden"
SUITES = ("golden-v2", "reserva-v1", "reserva-v2", "reserva-v3")
RUNS_PER_PAIR = 6

#: Formas de preguntar que las suites casi no usan y alguna regla reconoce.
EXTRA_QUESTIONS = (
    "¿Cuántas estaciones distintas aparecen en la fuente?",
    "¿Cuántas estaciones diferentes aparecen en la fuente?",
    "¿Cuántos distintos municipios aparecen?",
    "¿Cuántos registros hay en total?",
    "¿Cuánto se pagó en total en 2021?",
    "¿Cuáles son los cinco municipios con más casos?",
    "¿Cuáles son los 7 departamentos con menor tasa?",
    "¿Qué empresa tiene el mayor volumen reportado?",
    "¿Qué municipio tiene la menor cantidad acumulada?",
    "¿Cuál fue el último valor reportado por la estación Centro?",
    "¿Cuál es el dato más reciente del departamento de Antioquia?",
    "¿Qué valor se midió el 3 de marzo de 2022 a las 14:00?",
    "¿Qué valor se midió el 3 de marzo de 2022?",
    "¿Cuántos casos hay en la fuente observada al 17 de junio de 2026?",
    "¿Cuántos casos de 2024 hay en los datos consultados al 17 de junio de 2026?",
    "¿Qué tipos de servicio presta la empresa?",
    "¿Qué clases de residuos recibe la planta de Medellín?",
    "¿Cómo se distribuyen los registros por sexo?",
    "¿Cómo se compone la planta de la entidad?",
    "¿Qué características tiene el registro 82?",
    "¿Qué código NUSD corresponde a la empresa 82?",
    "¿Cuál es el código DIVIPOLA municipal de Medellín?",
    "¿Cuál es el código DANE de Antioquia?",
    "¿Qué volumen de limpieza se reportó en Cali en enero de 2020?",
    "¿Cuántas mujeres y cuántos hombres trabajan en la Alcaldía de Cali?",
    "¿Cuál fue la tasa de cobertura en Chocó durante 2019?",
    "¿Cuál es el presupuesto nacional de 2023?",
    "¿Cuánto ejecutó el Ministerio de Justicia en diciembre de 2022?",
    "¿Cuántos proyectos con más de 5 contratos hay en Huila?",
    "¿Cuántos casos habrá exactamente en 2030?",
    "¿La reforma causó por sí sola la caída de homicidios?",
)


def _questions(known: set[str]) -> list[tuple[str, tuple[str, ...]]]:
    """Cada pregunta con las fuentes conocidas que su suite menciona."""

    found: list[tuple[str, tuple[str, ...]]] = []
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    for suite in SUITES:
        text = (GOLDEN_DIR / f"{suite}.yaml").read_text(encoding="utf-8")
        for case in yaml.load(text, Loader=loader)["cases"]:
            mentioned = dict.fromkeys(re.findall(r"\b[a-z0-9]{4}-[a-z0-9]{4}\b", str(case)))
            found.append((case["question"], tuple(item for item in mentioned if item in known)))
    found.extend((question, ()) for question in EXTRA_QUESTIONS)
    return found


def _profile(dataset_id: str, schema: dict, rng: random.Random) -> ProfiledCandidate:
    numeric_text = rng.random() < 0.3
    columns = tuple(
        ColumnOption(
            index=index,
            field_name=field_name,
            display_name=display_name,
            data_type=data_type,
            pii_risk_level="low",
            sample_values=("7", "120", "3.400") if numeric_text and data_type == "text" else (),
        )
        for index, (field_name, display_name, data_type) in enumerate(schema["columns"])
    )
    return ProfiledCandidate(
        option=DatasetOption(
            index=0,
            dataset_id=dataset_id,
            title=schema["title"],
            publisher="Entidad sintética",
            columns=columns,
        ),
        schema=ObservedDatasetSchema(
            dataset_id=dataset_id,
            eligibility_status="eligible",
            pii_risk_level="low",
            columns=tuple(
                ObservedColumn(
                    field_name=item.field_name, data_type=item.data_type, pii_risk_level="low"
                )
                for item in columns
            ),
        ),
    )


def _names(question: str) -> list[str]:
    """Nombres propios escritos en la pregunta: "Remolino", "GASES DE OCCIDENTE"."""

    return re.findall(
        r"(?<!^)(?<!¿)\b[A-ZÁÉÍÓÚÑ][\wáéíóúñ.]+(?:\s+(?:de\s+|del\s+|la\s+)*[A-ZÁÉÍÓÚÑ][\w.]+)*",
        question,
    )


def _intent(question: str, rng: random.Random) -> IntentExtraction:
    names = _names(question) or [None]
    period = re.search(r"(?:\w+ de )?\b(?:19|20)\d{2}\b", question)
    return IntentExtraction(
        topic="resumen del modelo",
        operation=rng.choice(("count", "lookup", "lookup", "sum", "max", "min", "avg")),
        territory=rng.choice((None, rng.choice(names))),
        entity=rng.choice((None, rng.choice(names))),
        period=period.group() if period and rng.random() < 0.8 else None,
        administrative_terms=tuple(name for name in names[:2] if name and rng.random() < 0.3),
    )


def _filter(question: str, profile: ProfiledCandidate, rng: random.Random) -> dict:
    column = rng.choice(profile.option.columns)
    year = re.search(r"\b(?:19|20)\d{2}\b", question)
    if column.data_type.value == "text":
        value = rng.choice([*_names(question), "enero", "Otro valor"])
        return {
            "column_index": column.index,
            "operator": (operator := rng.choice(("eq", "eq", "contains", "in"))),
            # El modelo a veces declara como número un texto parcial.
            "value_type": "number" if operator == "contains" and rng.random() < 0.3 else "text",
            "values": (value,),
        }
    if column.data_type.value in {"date", "datetime"}:
        day = f"{year.group() if year else 2020}"
        value = rng.choice((day, f"{day}-03-03", f"{day}-03-03T14:00:00"))
        return {
            "column_index": column.index,
            "operator": rng.choice(("eq", "gte")),
            "value_type": "date",
            "values": (value,),
        }
    return {
        "column_index": column.index,
        "operator": rng.choice(("eq", "eq", "gt")),
        "value_type": "number",
        "values": (year.group() if year and rng.random() < 0.7 else "82",),
    }


def _selection(
    question: str, profile: ProfiledCandidate, rng: random.Random
) -> EnumeratedPlanSelection:
    columns = profile.option.columns
    numeric = [item.index for item in columns if item.data_type.value in {"number", "integer"}]
    operation = rng.choice(("lookup", "lookup", "count", "sum", "sum", "max", "min", "avg"))
    if operation not in {"lookup", "count"} and not numeric:
        operation = "count"
    size = rng.randint(1, 4) if operation == "lookup" else rng.choice((0, 0, 1, 2))
    dimensions = tuple(rng.sample(range(len(columns)), min(size, len(columns))))
    metrics = ()
    if operation == "count":
        metrics = ({"operation": "count"},)
    elif operation != "lookup":
        metrics = ({"operation": operation, "column_index": rng.choice(numeric)},)
    order_by = ()
    if rng.random() < 0.5:
        item = {
            "target_kind": rng.choice(("dimension", "metric")),
            # A veces el modelo escribe el índice de la columna y no la posición.
            "target_index": rng.choice((0, 0, rng.randrange(len(columns)))),
        }
        if rng.random() < 0.6:
            item["direction"] = rng.choice(("asc", "desc"))
        order_by = (item,)
    return EnumeratedPlanSelection.model_validate(
        {
            "dataset_index": 0,
            # La etiqueta general a veces contradice a la métrica.
            "operation": "max" if operation == "sum" and rng.random() < 0.15 else operation,
            "dimension_column_indexes": dimensions,
            "metrics": metrics,
            "filters": tuple(
                {
                    item["column_index"]: item
                    for item in (
                        _filter(question, profile, rng) for _ in range(rng.choice((0, 1, 2)))
                    )
                }.values()
            ),
            "order_by": order_by,
            "limit": rng.choice((100, 100, 1, 10)),
        }
    )


class _Executed(Exception):
    pass


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


async def _run(question: str, dataset_id: str, schema: dict, seed: str) -> list[str]:
    rng = random.Random(seed)
    profile = _profile(dataset_id, schema, rng)
    log: list[str] = []

    async def extract(_question):
        return _intent(question, rng)

    async def retrieve(_intent):
        candidate = SimpleNamespace(
            item=SimpleNamespace(dataset_id=dataset_id, name=schema["title"]), reserved=False
        )
        return MultiQueryRetrievalResult(queries=("q",), candidates=(candidate, candidate))

    async def load(_dataset_id):
        return profile

    async def plan(intent, _context, _explored, error):
        log.append(f"intención {_json(intent.model_dump(mode='json', exclude_defaults=True))}")
        if error is not None:
            # El enlace de Pydantic lleva su versión, que cambia entre equipos.
            detail = re.sub(r"(errors\.pydantic\.dev)/[\d.]+/", r"\1/", str(error))
            log.append(f"rechazo {error.code.value}: {detail}")
        return _selection(question, profile, rng)

    async def explore(_profile, selection, explored, _budget):
        target = pending_exploration_filter(selection, explored)
        value = target.values[0]
        outcome = rng.randrange(10)
        if outcome == 0:
            raise DeterministicToolInfrastructureError("SOCRATA_TIMEOUT", "tiempo agotado")
        values = {
            1: (),
            2: (value, value.upper()),
            3: (f"{value} S.A.", f"{value}este"),
        }.get(outcome, (value,))
        return ExploredColumnValues(target.column_index, value, values)

    async def execute(validated):
        log.append(f"plan {_json(validated.model_dump(mode='json', exclude={'purpose'}))}")
        raise _Executed

    async def synthesize(*_args):
        raise AssertionError("no debe sintetizar")

    dependencies = DeterministicRuntimeDependencies(
        extract, retrieve, load, plan, explore, execute, synthesize
    )
    try:
        result = await run_deterministic_agent(question, dependencies=dependencies)
        log.append(f"final {result.status} {result.stop_reason}")
    except _Executed:
        pass
    except DeterministicToolInfrastructureError as error:
        log.append(f"final {error.code}")
    return log


async def collect(runs: int = RUNS_PER_PAIR) -> dict[str, list[str]]:
    """Registro de cada pregunta: intenciones, rechazos y plan final."""

    schemas = json.loads(SCHEMAS_PATH.read_text(encoding="utf-8"))
    collected: dict[str, list[str]] = {}
    for question, mentioned in _questions(set(schemas)):
        others = random.Random(question).sample(sorted(schemas), 1 if mentioned else 3)
        log = collected.setdefault(question, [])
        for dataset_id in dict.fromkeys((*mentioned[:2], *others)):
            for number in range(runs):
                log.append(f"# {dataset_id} {number}")
                seed = f"{question}|{dataset_id}|{number}"
                log.extend(await _run(question, dataset_id, schemas[dataset_id], seed))
    return collected


def digests(collected: dict[str, list[str]]) -> dict[str, str]:
    return {
        question: hashlib.sha256("\n".join(log).encode()).hexdigest()[:16]
        for question, log in collected.items()
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dump", type=Path, help="escribe los planes completos en este archivo")
    parser.add_argument("--update", action="store_true", help="acepta los planes actuales")
    parser.add_argument("--runs", type=int, default=RUNS_PER_PAIR)
    options = parser.parse_args()
    if options.update and options.runs != RUNS_PER_PAIR:
        parser.error("--update usa siempre la cantidad estándar de corridas")
    collected = asyncio.run(collect(options.runs))
    if options.dump:
        lines = (line for question, log in collected.items() for line in (f"== {question}", *log))
        options.dump.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if options.update:
        text = json.dumps(digests(collected), ensure_ascii=False, indent=1) + "\n"
        SNAPSHOT_PATH.write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(collected)} preguntas, {sum(map(len, collected.values()))} líneas")


if __name__ == "__main__":
    main()
