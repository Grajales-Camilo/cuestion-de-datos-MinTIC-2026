"""Carga y valida suites golden antes de gastar cuota de un LLM (T-602).

La validación es deliberadamente estricta: una suite que no esté congelada o
que cambie la composición aprobada no puede iniciar una corrida evaluativa.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml


class GoldenSuiteError(ValueError):
    """La suite no cumple el contrato mínimo de T-601/T-602."""


@dataclass(frozen=True)
class GoldenCase:
    case_id: str
    case_type: str
    question: str
    expected_dataset_ids: tuple[str, ...]
    expected_facts: tuple[dict[str, Any], ...]
    seed: int
    notes: str
    classification: str | None = None
    input_constraints: tuple[str, ...] = ()
    selection_rule: str | None = None
    acceptable_facts: tuple[dict[str, Any], ...] = ()
    source_urls: tuple[str, ...] = ()
    observed_at: str | None = None
    data_cutoff_at: str | None = None


@dataclass(frozen=True)
class AcceptancePolicy:
    """Criterios que aprueban un positivo sin coincidencia exacta (golden-v3)."""

    outdated_figure_margin: float = 0.0
    alternate_source: bool = False
    #: Exige además que el texto que lee el usuario contenga el dato esperado.
    answer_text: bool = False


STRICT_ACCEPTANCE = AcceptancePolicy()

#: Preguntas selladas antes de medir; no certifican ninguna puerta.
RESERVE_SUITES = frozenset({"reserva-v1", "reserva-v2", "reserva-v3", "reserva-v4"})


@dataclass(frozen=True)
class GoldenSuite:
    name: str
    version: str
    snapshot_at: str
    cases: tuple[GoldenCase, ...]
    source_path: Path
    schema_version: str = "golden-v1"
    acceptance: AcceptancePolicy = STRICT_ACCEPTANCE


def default_suite_path(name: str, *, base_dir: Path | None = None) -> Path:
    """Resuelve el nombre público de una suite sin aceptar rutas arbitrarias."""

    allowed = {"golden-v1", "golden-v2", "golden-v3", *RESERVE_SUITES}
    if not name or Path(name).name != name or name not in allowed:
        raise GoldenSuiteError(
            "Solo se admiten las suites congeladas golden-v1 a v3 y reserva-v1 a v4."
        )
    root = base_dir or Path(__file__).resolve().parent / "golden"
    return root / f"{name}.yaml"


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise GoldenSuiteError(message)


def _validate_v2_fact(case_id: str, fact: dict[str, Any], expected_ids: list[str]) -> None:
    """Valida el vocabulario cerrado de ``acceptable_facts`` de T-616B."""

    operations = {
        "quantitative": {"direct", "derived"},
        "textual": {
            "direct_text",
            "category_selection",
            "value_presence",
            "canonical_text_set",
            "argmax_label",
            "argmin_label",
        },
    }
    kind = fact.get("fact_kind")
    operation = fact.get("operation")
    _require(operation in operations.get(kind, set()), f"{case_id}: hecho aceptable inválido.")
    allowed_datasets = fact.get("allowed_datasets")
    _require(
        isinstance(allowed_datasets, list)
        and bool(allowed_datasets)
        and set(allowed_datasets) <= set(expected_ids),
        f"{case_id}: allowed_datasets inválido.",
    )
    _require(
        isinstance(fact.get("columns"), list) and bool(fact["columns"]),
        f"{case_id}: columns inválido.",
    )
    _require(
        isinstance(fact.get("input_constraints"), list),
        f"{case_id}: input_constraints de hecho inválido.",
    )
    _require(
        isinstance(fact.get("selection_rule"), str) and fact["selection_rule"].strip(),
        f"{case_id}: selection_rule de hecho inválida.",
    )
    _require(
        isinstance(fact.get("source_query"), str) and fact["source_query"].startswith("https://"),
        f"{case_id}: source_query debe ser HTTPS.",
    )
    _require(
        isinstance(fact.get("observed_at"), str) and fact["observed_at"],
        f"{case_id}: observed_at de hecho es obligatorio.",
    )
    _require(
        isinstance(fact.get("data_cutoff_at"), str) and fact["data_cutoff_at"],
        f"{case_id}: data_cutoff_at de hecho es obligatorio.",
    )
    if operation == "canonical_text_set":
        values = fact.get("value_or_set")
        cardinality = fact.get("expected_cardinality")
        _require(
            isinstance(values, list)
            and bool(values)
            and len(values) == cardinality
            and len(values) <= 50,
            f"{case_id}: canonical_text_set debe ser completo, acotado y consistente.",
        )
    if operation in {"argmax_label", "argmin_label"}:
        _require(fact.get("tie_policy") == "reject", f"{case_id}: extremo sin desempate.")


def _acceptance_policy(policy: Any, schema_version: str) -> AcceptancePolicy:
    """Valida los criterios de aceptación aprobados el 2026-12-31."""

    _require(isinstance(policy, dict), f"{schema_version} exige el bloque acceptance.")
    margin, alternate = policy.get("outdated_figure_margin"), policy.get("alternate_source")
    answer_text = policy.get("answer_text")
    _require(
        isinstance(margin, float) and 0 <= margin <= 0.05 and isinstance(alternate, bool),
        "acceptance inválido: el margen aprobado es como máximo 0.05.",
    )
    _require(answer_text is True, f"{schema_version} exige revisar el texto de la respuesta.")
    return AcceptancePolicy(margin, alternate, answer_text)


def _load_derived_suite(path: Path, raw: dict[str, Any]) -> GoldenSuite:
    """golden-v3: los casos de golden-v2, verificados por huella, con otra aceptación."""

    suite, base = raw.get("suite"), raw.get("base")
    _require(
        isinstance(suite, dict) and isinstance(base, dict),
        "golden-v3 exige los bloques suite y base.",
    )
    _require(suite.get("status") == "congelado", "La suite debe estar congelada.")
    _require(suite.get("name") == "golden-v3", "suite.name debe coincidir con schema_version.")
    _require(base.get("suite") == "golden-v2", "golden-v3 solo puede derivar de golden-v2.")
    acceptance = _acceptance_policy(raw.get("acceptance"), "golden-v3")
    base_path = path.with_name("golden-v2.yaml")
    # `read_text` normaliza CRLF: la huella no depende del sistema operativo.
    digest = hashlib.sha256(base_path.read_text(encoding="utf-8").encode()).hexdigest()
    _require(base.get("sha256") == f"sha256:{digest}", "La huella de golden-v2 no coincide.")
    return replace(
        load_golden_suite(base_path),
        name=suite["name"],
        version=suite["version"],
        snapshot_at=suite["snapshot_at"],
        source_path=path,
        schema_version="golden-v3",
        acceptance=acceptance,
    )


def load_golden_suite(path: Path) -> GoldenSuite:
    """Lee una suite congelada y aplica las puertas estructurales de T-601."""

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise GoldenSuiteError(f"No fue posible leer la suite golden: {exc}") from exc
    _require(isinstance(raw, dict), "La suite golden debe ser un objeto YAML.")
    if raw.get("schema_version") == "golden-v3":
        return _load_derived_suite(path, raw)
    suite = raw.get("suite")
    cases_raw = raw.get("cases")
    _require(isinstance(suite, dict), "Falta el bloque suite.")
    _require(isinstance(cases_raw, list), "Falta la lista cases.")
    schema_version = raw.get("schema_version")
    _require(
        schema_version in {"golden-v1", "golden-v2", *RESERVE_SUITES},
        "schema_version debe ser golden-v1, golden-v2 o una reserva.",
    )
    _require(suite.get("status") == "congelado", "La suite debe estar congelada.")
    _require(isinstance(suite.get("name"), str), "suite.name es obligatorio.")
    _require(isinstance(suite.get("version"), str), "suite.version es obligatorio.")
    _require(isinstance(suite.get("snapshot_at"), str), "suite.snapshot_at es obligatorio.")
    _require(
        suite.get("name") == schema_version,
        "suite.name debe coincidir con schema_version.",
    )

    acceptance = STRICT_ACCEPTANCE
    if schema_version in RESERVE_SUITES:
        acceptance = _acceptance_policy(raw.get("acceptance"), schema_version)
        payload = json.dumps(cases_raw, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        _require(
            suite.get("cases_sha256") == f"sha256:{hashlib.sha256(payload.encode()).hexdigest()}",
            f"El sello de {schema_version} no coincide: sus casos no se editan.",
        )

    cases: list[GoldenCase] = []
    for index, item in enumerate(cases_raw, start=1):
        _require(isinstance(item, dict), f"El caso {index} no es un objeto.")
        case_id = item.get("id")
        case_type = item.get("case_type")
        question = item.get("question")
        seed = item.get("seed")
        notes = item.get("notes")
        expected_ids = item.get("expected_dataset_ids", [])
        expected_facts = item.get("expected_facts", [])
        classification = item.get("classification")
        input_constraints = item.get("input_constraints", [])
        selection_rule = item.get("selection_rule")
        acceptable_facts = item.get("acceptable_facts", [])
        source_urls = item.get("source_urls", [])
        observed_at = item.get("observed_at")
        data_cutoff_at = item.get("data_cutoff_at")
        _require(isinstance(case_id, str) and case_id, f"El caso {index} no tiene id.")
        _require(case_type in {"positive", "negative"}, f"{case_id}: case_type inválido.")
        _require(isinstance(question, str) and question.strip(), f"{case_id}: falta pregunta.")
        _require(isinstance(seed, int), f"{case_id}: seed debe ser entero.")
        _require(isinstance(notes, str) and notes.strip(), f"{case_id}: faltan notes.")
        _require(isinstance(expected_ids, list), f"{case_id}: expected_dataset_ids inválido.")
        _require(isinstance(expected_facts, list), f"{case_id}: expected_facts inválido.")
        if schema_version == "golden-v2":
            _require(
                classification in {"determined", "multi_response", "aggregate", "abstention"},
                f"{case_id}: classification inválida.",
            )
            _require(
                isinstance(input_constraints, list),
                f"{case_id}: input_constraints inválido.",
            )
            _require(
                isinstance(selection_rule, str) and selection_rule.strip(),
                f"{case_id}: selection_rule inválida.",
            )
            _require(
                isinstance(acceptable_facts, list),
                f"{case_id}: acceptable_facts inválido.",
            )
            _require(isinstance(source_urls, list), f"{case_id}: source_urls inválido.")
            _require(
                isinstance(observed_at, str) and observed_at,
                f"{case_id}: observed_at es obligatorio.",
            )
        if case_type == "positive":
            _require(
                bool(expected_ids) and bool(expected_facts),
                f"{case_id}: positivo incompleto.",
            )
            if schema_version == "golden-v2":
                _require(bool(acceptable_facts), f"{case_id}: faltan acceptable_facts.")
                _require(bool(source_urls), f"{case_id}: faltan source_urls.")
                _require(
                    isinstance(data_cutoff_at, str) and data_cutoff_at,
                    f"{case_id}: data_cutoff_at es obligatorio.",
                )
                for fact in acceptable_facts:
                    _require(isinstance(fact, dict), f"{case_id}: hecho aceptable inválido.")
                    _validate_v2_fact(case_id, fact, expected_ids)
                fact_payload = json.dumps(
                    acceptable_facts,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode()
                fact_hash = f"sha256:{hashlib.sha256(fact_payload).hexdigest()}"
                _require(
                    f"acceptable_facts_sha256={fact_hash}" in notes,
                    f"{case_id}: huella de acceptable_facts ausente o inválida.",
                )
        else:
            _require(
                not expected_ids and not expected_facts,
                f"{case_id}: negativo no debe fijar hechos.",
            )
            if schema_version == "golden-v2":
                _require(
                    classification == "abstention" and not acceptable_facts,
                    f"{case_id}: negativo debe ser abstention sin hechos aceptables.",
                )
        cases.append(
            GoldenCase(
                case_id=case_id,
                case_type=case_type,
                question=question,
                expected_dataset_ids=tuple(expected_ids),
                expected_facts=tuple(expected_facts),
                seed=seed,
                notes=notes,
                classification=classification,
                input_constraints=tuple(input_constraints),
                selection_rule=selection_rule,
                acceptable_facts=tuple(acceptable_facts),
                source_urls=tuple(source_urls),
                observed_at=observed_at,
                data_cutoff_at=data_cutoff_at,
            )
        )

    # La reserva la fija su sello; las golden, la composición aprobada en T-601.
    if schema_version not in RESERVE_SUITES:
        _require(len(cases) == 50, f"{schema_version} debe contener exactamente 50 casos.")
        _require(
            sum(case.case_type == "positive" for case in cases) == 40,
            "Deben existir 40 positivos.",
        )
        _require(
            sum(case.case_type == "negative" for case in cases) == 10,
            "Deben existir 10 negativos.",
        )
    _require(len({case.case_id for case in cases}) == len(cases), "Hay IDs de caso repetidos.")
    _require(len({case.seed for case in cases}) == len(cases), "Hay semillas repetidas.")
    return GoldenSuite(
        name=suite["name"],
        version=suite["version"],
        snapshot_at=suite["snapshot_at"],
        cases=tuple(cases),
        source_path=path,
        schema_version=schema_version,
        acceptance=acceptance,
    )
