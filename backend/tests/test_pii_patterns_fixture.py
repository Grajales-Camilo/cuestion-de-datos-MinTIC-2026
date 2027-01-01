import re

import pytest

from app.quality.eligibility import compute_dataset_eligibility
from app.quality.pii_classifier import (
    classify_column,
    classify_dataset,
    load_pii_patterns,
    load_screened_datasets,
)


def test_fixture_loads() -> None:
    fixture = load_pii_patterns()

    assert fixture.default_column_risk == "unknown"
    assert len(fixture.high_risk_column_patterns) > 0
    assert len(fixture.low_risk_column_allowlist) > 0


def test_every_pattern_has_valid_regex_and_reason() -> None:
    fixture = load_pii_patterns()

    all_patterns = (
        fixture.high_risk_column_patterns
        + fixture.medium_risk_column_patterns
        + fixture.low_risk_column_allowlist
    )
    for pattern in all_patterns:
        re.compile(pattern.pattern)
        assert pattern.reason


def test_dataset_level_keywords_are_valid_regex() -> None:
    fixture = load_pii_patterns()

    for keywords in fixture.dataset_level_keywords.values():
        for keyword in keywords:
            re.compile(keyword)


def test_pattern_ids_are_unique_within_each_list() -> None:
    fixture = load_pii_patterns()

    for patterns in (
        fixture.high_risk_column_patterns,
        fixture.medium_risk_column_patterns,
        fixture.low_risk_column_allowlist,
    ):
        ids = [pattern.id for pattern in patterns]
        assert len(ids) == len(set(ids))


def test_reviewed_dataset_columns_have_provenance_and_no_duplicates() -> None:
    fixture = load_pii_patterns()

    screened = load_screened_datasets()
    assert len(screened) == 1528
    assert len(fixture.reviewed_dataset_columns) == 117 + len(screened)
    for dataset_id, review in fixture.reviewed_dataset_columns.items():
        assert re.fullmatch(r"[a-z0-9]{4}-[a-z0-9]{4}", dataset_id)
        assert review.risk_level in {"low", "medium", "high"}
        assert review.columns
        assert review.source.startswith("https://")
        assert review.reason


def test_metadata_only_batch_cannot_lower_sensitive_signals() -> None:
    """El lote de 79 fuentes se revisó sin mirar filas: nunca rebaja high/medium."""

    fixture = load_pii_patterns()
    review = fixture.reviewed_dataset_columns["i7af-xzdr"]

    assert review.override_medium is False
    low = classify_column("corregimiento", "Corregimiento", None, fixture, dataset_id="i7af-xzdr")
    medium = classify_column("vereda", "Vereda", None, fixture, dataset_id="i7af-xzdr")
    high = classify_column(
        "corregimiento", "Corregimiento", "Telefono de contacto", fixture, dataset_id="i7af-xzdr"
    )
    added = classify_column("responsable", "Responsable", None, fixture, dataset_id="i7af-xzdr")
    assert [item.risk_level for item in (low, medium, high, added)] == [
        "low", "medium", "high", "unknown",
    ]


def test_screened_batch_never_lowers_sensitive_signals_nor_covers_new_columns() -> None:
    fixture = load_pii_patterns()
    dataset_id, review = next(iter(sorted(load_screened_datasets().items())))
    column = sorted(review.columns)[0]

    assert review.risk_level == "low"
    assert not any(item.override_medium for item in load_screened_datasets().values())
    levels = [
        classify_column(name, name, description, fixture, dataset_id=dataset_id).risk_level
        for name, description in (
            (column, None), (column, "Telefono de contacto"), ("responsable_nuevo", None),
        )
    ]
    assert levels == ["low", "high", "unknown"]


def test_sources_with_personal_data_are_not_enabled_by_review() -> None:
    """Una publica una fila por participante; otra, nombres de persona y dirección."""

    reviewed = load_pii_patterns().reviewed_dataset_columns
    assert not {"6vbg-yxvj", "t8ux-wikm"} & set(reviewed)


@pytest.mark.parametrize("dataset_id", ["65ge-hi8s", "ktzy-x8mu"])
def test_sources_held_after_row_review_stay_blocked(dataset_id: str) -> None:
    """Aun con la entidad verificada, y aunque se renombre una columna."""

    fixture = load_pii_patterns()
    columns = sorted(fixture.reviewed_dataset_columns[dataset_id].columns)

    for renamed in [None, *columns]:
        classified = [
            classify_column(
                "columna_nueva" if name == renamed else name, None, None, fixture,
                dataset_id=dataset_id,
            )
            for name in columns
        ]
        dataset = classify_dataset(classified, "Fuente", None, None, fixture)
        status = compute_dataset_eligibility("verified", dataset.risk_level, True)
        assert dataset.risk_level == "high"
        assert status.eligibility_status == "blocked"
