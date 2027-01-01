"""CLI de clasificación por lotes (RF-401), sin red."""

import csv
import json
from argparse import Namespace
from pathlib import Path

import httpx
import respx

from scripts import screen_catalog_rows as cli

BASE = "https://www.datos.gov.co"


def _item(dataset_id: str, owner: str, columns: list[str], types: list[str]) -> dict:
    return {
        "resource": {
            "id": dataset_id,
            "name": f"Fuente {dataset_id}",
            "type": "dataset",
            "columns_name": columns,
            "columns_field_name": columns,
            "columns_datatype": types,
            "columns_description": [""] * len(columns),
        },
        "owner": {"display_name": owner},
    }


def _args(tmp_path: Path) -> Namespace:
    return Namespace(
        output=tmp_path / "avance.jsonl", csv=tmp_path / "propuesta.csv", dataset_id=None,
        limit=None, max_seconds=None, concurrency=1,
    )


@respx.mock
async def test_proposes_only_verified_unknown_sources_and_resumes(tmp_path: Path) -> None:
    owner = cli.load_fixture().publishers[0].canonical_name
    count_columns = ["zzgrupo_etario", "cantidad_solicitantes"]
    respx.get(f"{BASE}/api/catalog/v1").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    _item("aaaa-0001", owner, ["zzcampo"], ["Text"]),
                    _item("aaaa-0002", owner, count_columns, ["Text", "Number"]),
                    _item("aaaa-0003", owner, ["zzcampo"], ["Text"]),
                    _item("aaaa-0004", "Cuenta desconocida", ["zzcampo"], ["Text"]),
                ]
            },
        )
    )
    respx.get(f"{BASE}/resource/aaaa-0001.json").mock(
        return_value=httpx.Response(200, json=[{"zzcampo": "a"}])
    )
    small_groups = respx.get(f"{BASE}/resource/aaaa-0002.json").mock(
        side_effect=[
            httpx.Response(
                200, json=[{"zzgrupo_etario": "Adulto", "cantidad_solicitantes": "40"}]
            ),
            httpx.Response(200, json=[{"cantidad_solicitantes": "1"}]),
        ]
    )
    failing = respx.get(f"{BASE}/resource/aaaa-0003.json").mock(
        return_value=httpx.Response(404, json={"message": "no existe"})
    )
    unverified = respx.get(f"{BASE}/resource/aaaa-0004.json")
    args = _args(tmp_path)

    assert await cli.run(args) == 0

    records = {r["id"]: r for r in map(json.loads, args.output.read_text("utf-8").splitlines())}
    assert {key: value["propuesta"] for key, value in records.items()} == {
        "aaaa-0001": "apta",
        "aaaa-0002": "dudosa",
    }
    assert "cantidad_solicitantes" in small_groups.calls[1].request.url.params["$where"]
    assert not unverified.called

    failing.mock(return_value=httpx.Response(200, json=[{"zzcampo": "b"}]))
    assert await cli.run(args) == 0
    assert small_groups.call_count == 2
    with args.csv.open(encoding="utf-8-sig") as handle:
        assert [row["id"] for row in csv.DictReader(handle)] == [
            "aaaa-0001", "aaaa-0003", "aaaa-0002",
        ]
