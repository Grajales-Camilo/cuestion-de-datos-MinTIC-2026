"""Propone una clasificación por lotes para las fuentes `unknown` (RF-401).

Toma las fuentes con entidad verificada cuyas columnas siguen sin clasificar,
revisa una muestra de filas con `app/quality/row_screening.py` y escribe una
propuesta: `apta`, `dudosa` o `bloqueada`. No usa base de datos ni LLM, no
guarda filas y NO habilita nada: habilitar exige revisión humana y registrar las
fuentes aprobadas en los metadatos versionados (contracts/validacion-calidad.md
§3.1).

El avance queda en un archivo JSONL. Repetir el mismo comando continúa donde
quedó y reintenta solo lo que falló.

Uso (desde backend/):
    python scripts/screen_catalog_rows.py --output RUTA.jsonl [--csv RUTA.csv]
        [--dataset-id ID ...] [--limit N] [--max-seconds S] [--concurrency N]
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx

from app.catalog.discovery_client import DiscoveryClient
from app.catalog.normalize import NormalizedDataset, to_normalized_dataset
from app.db.publishers import (
    OfficialPublishersFixture,
    is_publisher_valid_for_reference_date,
    load_fixture,
    normalize_publisher_name,
)
from app.quality.pii_classifier import classify_column, classify_dataset, load_pii_patterns
from app.quality.row_screening import MIN_GROUP_SIZE, people_count_columns, screen_rows
from app.tools.soda_client import SOCRATA_RESOURCE_BASE_URL, SocrataQueryError, SodaClient

_DOMAIN = "www.datos.gov.co"
_PAGE_SIZE = 1000
_SAMPLE_ROWS = 200
_MAX_CONSECUTIVE_FAILURES = 10
_MAX_SUCCESSORS = 5
_CSV_FIELDS = ["id", "nombre", "entidad", "propuesta", "motivos", "filas_revisadas", "enlace"]


def publisher_resolver(
    fixture: OfficialPublishersFixture,
) -> Callable[[str | None, date | None], bool]:
    """Versión sin base de la resolución de publicadores: ¿la entidad está verificada?"""

    by_id = {publisher.id: publisher for publisher in fixture.publishers}
    canonical = {normalize_publisher_name(p.canonical_name): p.id for p in fixture.publishers}
    aliases: dict[str, list[tuple[str, bool]]] = defaultdict(list)
    for publisher in fixture.publishers:
        for alias in publisher.aliases:
            aliases[normalize_publisher_name(alias.alias_raw)].append(
                (publisher.id, alias.ambiguous)
            )

    def is_current(publisher_id: str | None, reference: date | None) -> bool:
        for _ in range(_MAX_SUCCESSORS + 1):
            publisher = by_id.get(publisher_id or "")
            if publisher is None:
                return False
            if reference is None or is_publisher_valid_for_reference_date(
                publisher.active, publisher.valid_from, publisher.valid_until, reference
            ):
                return True
            publisher_id = publisher.successor_id
        return False

    def is_verified(raw: str | None, reference: date | None) -> bool:
        name = normalize_publisher_name(raw or "")
        if name in canonical:
            return is_current(canonical[name], reference)
        matches = aliases.get(name, [])
        return len(matches) == 1 and not matches[0][1] and is_current(matches[0][0], reference)

    return is_verified


async def load_candidates(
    http_client: httpx.AsyncClient, dataset_ids: set[str] | None
) -> list[NormalizedDataset]:
    """Fuentes verificadas cuyo riesgo hoy es `unknown`; las demás ya están decididas."""

    patterns = load_pii_patterns()
    is_verified = publisher_resolver(load_fixture())
    candidates: dict[str, NormalizedDataset] = {}
    async for page in DiscoveryClient(http_client).iter_pages(_DOMAIN, _PAGE_SIZE):
        for item in page:
            dataset = to_normalized_dataset(item)
            if dataset is None or (dataset_ids and dataset.id not in dataset_ids):
                continue
            updated = dataset.data_updated_at.date() if dataset.data_updated_at else None
            if not is_verified(dataset.publisher_text, updated):
                continue
            columns = [
                classify_column(
                    c.field_name, c.display_name, c.description, patterns, dataset_id=dataset.id
                )
                for c in dataset.columns
            ]
            risk = classify_dataset(
                columns, dataset.name, dataset.description, dataset.category, patterns
            ).risk_level
            if risk == "unknown":
                candidates[dataset.id] = dataset
    return [candidates[key] for key in sorted(candidates)]


async def find_small_groups(soda: SodaClient, dataset: NormalizedDataset) -> list[str]:
    """Busca en TODA la fuente, no solo en la muestra, conteos de 1 a 4 personas."""

    data_types = {column.field_name: column.data_type.lower() for column in dataset.columns}
    found = []
    for field_name in people_count_columns(dataset.columns, dataset.name):
        if data_types[field_name] == "number":
            where = f"`{field_name}` > 0 AND `{field_name}` < {MIN_GROUP_SIZE}"
        else:
            options = ", ".join(f"'{n}'" for n in range(1, MIN_GROUP_SIZE))
            where = f"`{field_name}` IN ({options})"
        try:
            result = await soda.query(dataset.id, select=f"`{field_name}`", where=where, limit=1)
        except SocrataQueryError as exc:
            if exc.code != "SOQL_SYNTAX":
                raise
            # Si el portal no deja comprobarlo, decide una persona.
            found.append(field_name)
            continue
        if result.rows:
            found.append(field_name)
    return found


async def screen_dataset(soda: SodaClient, dataset: NormalizedDataset) -> dict:
    sample = await soda.query(dataset.id, limit=_SAMPLE_ROWS)
    small_groups = await find_small_groups(soda, dataset)
    screening = screen_rows(
        dataset.columns,
        sample.rows,
        dataset_name=dataset.name,
        small_group_columns=small_groups,
    )
    return {
        "id": dataset.id,
        "nombre": dataset.name,
        "entidad": dataset.publisher_text,
        "propuesta": screening.verdict,
        "motivos": [f"{s.code}: {s.column}" if s.column else s.code for s in screening.signals],
        "filas_revisadas": len(sample.rows),
        # Esquema observado: una columna nueva debe volver a `unknown`.
        "columnas": sorted(column.field_name for column in dataset.columns),
    }


def read_progress(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return {record["id"]: record for record in records}


def write_csv(path: Path, records: list[dict]) -> None:
    def safe(value: object) -> object:
        # Evita que una hoja de cálculo ejecute un texto del portal como fórmula.
        return f"'{value}" if isinstance(value, str) and value[:1] in "=+-@" and value else value

    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=_CSV_FIELDS)
        writer.writeheader()
        for record in sorted(records, key=lambda r: (r["propuesta"], r["nombre"])):
            row = {
                **{key: record.get(key) for key in _CSV_FIELDS},
                "motivos": "; ".join(record["motivos"]),
                "enlace": f"https://{_DOMAIN}/d/{record['id']}",
            }
            writer.writerow({key: safe(value) for key, value in row.items()})


async def run(args: argparse.Namespace) -> int:
    started = time.monotonic()
    done = read_progress(args.output)
    failures: Counter[str] = Counter()
    consecutive = 0
    gate = asyncio.Semaphore(args.concurrency)

    async with httpx.AsyncClient(base_url=SOCRATA_RESOURCE_BASE_URL) as http_client:
        soda = SodaClient(http_client)
        candidates = await load_candidates(http_client, set(args.dataset_id or []) or None)
        pending = [dataset for dataset in candidates if dataset.id not in done]
        print(f"Candidatas: {len(candidates)} | ya revisadas: {len(candidates) - len(pending)}")
        pending = pending[: args.limit]

        with args.output.open("a", encoding="utf-8") as handle:

            async def work(dataset: NormalizedDataset) -> None:
                nonlocal consecutive
                async with gate:
                    out_of_time = args.max_seconds and (
                        time.monotonic() - started > args.max_seconds
                    )
                    if out_of_time or consecutive >= _MAX_CONSECUTIVE_FAILURES:
                        return
                    try:
                        record = await screen_dataset(soda, dataset)
                    except SocrataQueryError as exc:
                        failures[exc.code] += 1
                        # Una fuente retirada no dice nada sobre la salud del portal.
                        consecutive += exc.code != "DATASET_INACTIVE"
                        return
                    consecutive = 0
                    done[dataset.id] = record
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                    handle.flush()

            await asyncio.gather(*(work(dataset) for dataset in pending))

    current = [done[dataset.id] for dataset in candidates if dataset.id in done]
    if args.csv:
        write_csv(args.csv, current)
    print(f"Propuesta: {dict(Counter(record['propuesta'] for record in current))}")
    print(f"Faltan: {len(candidates) - len(current)} | fallos en esta corrida: {dict(failures)}")
    if consecutive >= _MAX_CONSECUTIVE_FAILURES:
        print("Se detuvo: el portal falló varias veces seguidas. Repite el comando más tarde.")
        return 1
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--dataset-id", action="append")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--max-seconds", type=float)
    parser.add_argument("--concurrency", type=int, default=3)
    sys.exit(asyncio.run(run(parser.parse_args())))


if __name__ == "__main__":
    main()
