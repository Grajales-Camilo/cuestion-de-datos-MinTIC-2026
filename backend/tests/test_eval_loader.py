from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from eval.loader import GoldenSuiteError, default_suite_path, load_golden_suite


def test_loads_frozen_golden_v1() -> None:
    suite = load_golden_suite(default_suite_path("golden-v1"))

    assert suite.name == "golden-v1"
    assert suite.version == "1.0.0"
    assert len(suite.cases) == 50
    assert sum(case.case_type == "positive" for case in suite.cases) == 40
    assert sum(case.case_type == "negative" for case in suite.cases) == 10


def test_loads_approved_golden_v2_with_typed_acceptable_facts() -> None:
    suite = load_golden_suite(default_suite_path("golden-v2"))

    assert suite.schema_version == "golden-v2"
    assert suite.name == "golden-v2"
    assert suite.version == "2.0.0"
    assert len(suite.cases) == 50
    assert sum(case.case_type == "positive" for case in suite.cases) == 40
    assert sum(case.case_type == "negative" for case in suite.cases) == 10
    assert sum(len(case.acceptable_facts) for case in suite.cases) == 59
    postal = next(case for case in suite.cases if case.case_id == "pilot-016-codigos-postales")
    assert postal.classification == "multi_response"
    assert {fact["canonical_value"] for fact in postal.acceptable_facts} == {
        "153420",
        "153427",
    }


@pytest.mark.parametrize("name", ["", "../golden-v1", "../golden-v2", "other-suite"])
def test_default_suite_path_rejects_unapproved_suite(name: str) -> None:
    with pytest.raises(GoldenSuiteError, match="golden-v1"):
        default_suite_path(name)


def test_rejects_suite_not_frozen(tmp_path: Path) -> None:
    source = default_suite_path("golden-v1")
    candidate = tmp_path / "golden-v1.yaml"
    candidate.write_text(
        source.read_text(encoding="utf-8").replace("status: congelado", "status: draft"),
        encoding="utf-8",
    )

    with pytest.raises(GoldenSuiteError, match="congelada"):
        load_golden_suite(candidate)


def test_rejects_invalid_golden_v2_fact_operation(tmp_path: Path) -> None:
    raw = yaml.safe_load(default_suite_path("golden-v2").read_text(encoding="utf-8"))
    raw["cases"][0]["acceptable_facts"][0]["operation"] = "invented"
    candidate = tmp_path / "golden-v2.yaml"
    candidate.write_text(
        yaml.safe_dump(raw, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(GoldenSuiteError, match="hecho aceptable inválido"):
        load_golden_suite(candidate)


def test_rejects_tampered_golden_v2_facts_even_when_shape_is_valid(tmp_path: Path) -> None:
    raw = yaml.safe_load(default_suite_path("golden-v2").read_text(encoding="utf-8"))
    raw["cases"][0]["acceptable_facts"][0]["value_or_set"] = "otra etiqueta"
    candidate = tmp_path / "golden-v2.yaml"
    candidate.write_text(
        yaml.safe_dump(raw, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    with pytest.raises(GoldenSuiteError, match="huella de acceptable_facts"):
        load_golden_suite(candidate)


def test_golden_v3_reuses_golden_v2_cases_with_the_approved_acceptance() -> None:
    base = load_golden_suite(default_suite_path("golden-v2"))
    suite = load_golden_suite(default_suite_path("golden-v3"))

    assert suite.name == suite.schema_version == "golden-v3"
    assert suite.cases == base.cases
    assert suite.acceptance.outdated_figure_margin == 0.05
    assert suite.acceptance.alternate_source is True
    assert base.acceptance.outdated_figure_margin == 0
    assert base.acceptance.alternate_source is False


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("sha256:761b", "sha256:0000", "huella"),
        ("margin: 0.05", "margin: 0.2", "margen"),
    ],
)
def test_golden_v3_rejects_another_base_or_margin(tmp_path: Path, old, new, message) -> None:
    source = default_suite_path("golden-v3")
    base = source.with_name("golden-v2.yaml")
    (tmp_path / base.name).write_text(base.read_text(encoding="utf-8"), encoding="utf-8")
    candidate = tmp_path / source.name
    candidate.write_text(source.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    with pytest.raises(GoldenSuiteError, match=message):
        load_golden_suite(candidate)


def test_rescore_applies_the_suite_acceptance_to_stored_answers() -> None:
    from eval.rescore import rescore

    suite = load_golden_suite(default_suite_path("golden-v3"))
    negative = next(case for case in suite.cases if case.case_type == "negative")
    graded = {
        case_id: item
        for case_id, _kind, item in rescore(suite, {negative.seed: {"status": "no_evidence"}})
    }
    assert graded[negative.case_id].passed is True
    assert sum(item is not None for item in graded.values()) == 1


@pytest.mark.parametrize(
    ("name", "fact"),
    [
        ("reserva-v1", "vehiculos_atendidos: '2078'"),
        ("reserva-v2", "cabotaje: '23520'"),
        ("reserva-v3", "numpersonas: '14964'"),
        ("reserva-v4", "almuerzo: '370'"),
    ],
)
def test_reserve_suite_is_sealed_and_does_not_repeat_golden(
    tmp_path: Path, name: str, fact: str
) -> None:
    source = default_suite_path(name)
    suite = load_golden_suite(source)
    golden = load_golden_suite(default_suite_path("golden-v3"))

    assert suite.acceptance == golden.acceptance
    assert not {case.question for case in suite.cases} & {case.question for case in golden.cases}
    assert not {case.seed for case in suite.cases} & {case.seed for case in golden.cases}
    assert {case.case_type for case in suite.cases} == {"positive", "negative"}

    candidate = tmp_path / source.name
    edited = source.read_text(encoding="utf-8").replace(fact, "x: '1'")
    candidate.write_text(edited, encoding="utf-8")
    with pytest.raises(GoldenSuiteError, match="sello"):
        load_golden_suite(candidate)
