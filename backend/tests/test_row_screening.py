"""Revisión de filas para clasificar por lotes (RF-401). Datos sintéticos."""

import pytest

from app.catalog.normalize import NormalizedColumn
from app.quality.row_screening import APTA, BLOQUEADA, DUDOSA, people_count_columns, screen_rows


def _columns(**types: str) -> list[NormalizedColumn]:
    return [NormalizedColumn(name, name, kind, None) for name, kind in types.items()]


def _codes(screening) -> set[str]:
    return {signal.code for signal in screening.signals}


def test_aggregated_source_without_people_is_suitable() -> None:
    columns = _columns(municipio="Text", cultivo="Text", toneladas="Number")
    rows = [{"municipio": "Buga", "cultivo": "Cebolla", "toneladas": "3"}] * 5

    assert screen_rows(columns, rows).verdict == APTA


def test_single_person_group_is_flagged_even_outside_the_sample() -> None:
    """Caso 65ge-hi8s: solicitantes por municipio y grupo de edad."""

    columns = _columns(
        municipioDelPredio="Text", GrupoEtarioDelSolicitante="Text", NumeroDeSolicitantes="Number"
    )
    row = {"municipioDelPredio": "X", "GrupoEtarioDelSolicitante": "Adulto"}

    assert people_count_columns(columns) == ["NumeroDeSolicitantes"]
    in_sample = screen_rows(columns, [{**row, "NumeroDeSolicitantes": "1"}])
    only_in_source = screen_rows(
        columns,
        [{**row, "NumeroDeSolicitantes": "40"}],
        small_group_columns=["NumeroDeSolicitantes"],
    )
    for screening in (in_sample, only_in_source):
        assert screening.verdict == DUDOSA
        assert "grupo_menor_de_5" in _codes(screening)


@pytest.mark.parametrize(("value", "verdict"), [("4", DUDOSA), ("5", APTA), ("0", APTA)])
def test_group_threshold_matches_the_contract(value: str, verdict: str) -> None:
    columns = _columns(sexo="Text", cantidad="Number")

    assert screen_rows(columns, [{"sexo": "F", "cantidad": value}]).verdict == verdict


def test_sensitive_topic_needs_no_breakdown() -> None:
    columns = _columns(municipio="Text", numerocasos="Number")
    rows = [{"municipio": "X", "numerocasos": "1"}]

    assert screen_rows(columns, rows, dataset_name="Suicidios por municipio").verdict == DUDOSA
    assert screen_rows(columns, rows, dataset_name="Casos de PQR por municipio").verdict == APTA


def test_one_row_per_person_is_blocked() -> None:
    """Caso 6vbg-yxvj: nombres de columnas inocuos, una fila por participante."""

    columns = _columns(comuna="Text", sexo="Text", edad="Number", actividad="Text")
    rows = [{"comuna": "1", "sexo": "F", "edad": "12", "actividad": "Taller"}]
    screening = screen_rows(columns, rows)

    assert screening.verdict == BLOQUEADA
    assert "fila_por_persona" in _codes(screening)


def test_codes_and_request_numbers_do_not_hide_one_row_per_person() -> None:
    columns = _columns(
        codigo_dane="Text", valor_matricula="Number", nro_solicitud="Number",
        fecha_nacimiento="Text", estrato="Text",
    )
    rows = [{
        "codigo_dane": "63001", "valor_matricula": "100", "nro_solicitud": "7",
        "fecha_nacimiento": "2000-01-01", "estrato": "2",
    }]

    assert screen_rows(columns, rows).verdict == BLOQUEADA


def test_grouped_victims_source_is_not_read_as_one_row_per_person() -> None:
    columns = _columns(sexo="Text", ciclo_vital="Text", eventos="Number")
    row = {"sexo": "Mujer", "ciclo_vital": "Entre 18 y 28"}

    assert screen_rows(columns, [{**row, "eventos": "900"}]).verdict == APTA
    assert screen_rows(columns, [{**row, "eventos": "1"}]).verdict == DUDOSA


def test_split_names_and_repeated_documents_are_blocked() -> None:
    split = screen_rows(
        _columns(nombres="Text", apellidos="Text"),
        [{"nombres": "MARIA", "apellidos": "LOPEZ"}],
    )
    documents = [{"identificacion": str(n)} for n in (12345678, 12345678, 87654321)]
    companies = [{"identificacion": str(n)} for n in (900123456, 890123456)]

    assert split.verdict == BLOQUEADA
    assert screen_rows(_columns(identificacion="Text"), documents).verdict == BLOQUEADA
    assert screen_rows(_columns(identificacion="Text"), companies).verdict == APTA


def test_person_names_block_but_places_named_after_people_do_not() -> None:
    value = "MARIA FERNANDA LOPEZ GOMEZ"

    assert screen_rows(_columns(responsable="Text"), [{"responsable": value}]).verdict == BLOQUEADA
    assert screen_rows(_columns(institucion="Text"), [{"institucion": value}]).verdict == APTA


@pytest.mark.parametrize(
    ("column", "value", "code"),
    [
        ("direccion", "SECTOR 20 09 17", "direccion"),
        ("ubicacion", "Calle 12 # 4-50", "direccion"),
        ("contacto", "persona@example.com", "correo"),
        ("contacto", "300 123 4567", "telefono_celular"),
        ("numero_predial", "0001", "identificador_de_predio_o_vehiculo"),
    ],
)
def test_direct_identifiers_are_flagged(column: str, value: str, code: str) -> None:
    screening = screen_rows(_columns(**{column: "Text"}), [{column: value}])

    assert screening.verdict == DUDOSA
    assert code in _codes(screening)


def test_device_identifier_is_not_confused_with_dane_code() -> None:
    columns = _columns(equipo="Text", sede="Text")
    rows = [
        {"equipo": "aabbccddee01", "sede": "105001000001"},
        {"equipo": "aabbccddee02", "sede": "105001000002"},
    ]

    signals = screen_rows(columns, rows).signals
    assert [(s.code, s.column) for s in signals] == [("identificador_de_dispositivo", "equipo")]


def test_empty_sample_is_never_suitable() -> None:
    assert screen_rows(_columns(valor="Number"), []).verdict == DUDOSA


def test_signals_never_include_row_values() -> None:
    value = "JUAN CARLOS PEREZ DIAZ"
    screening = screen_rows(_columns(solicitante="Text"), [{"solicitante": value}])

    assert value not in repr(screening)


def test_people_listing_without_any_count_is_never_suitable() -> None:
    """Una fila por persona atendida, sin nombre, edad ni conteo."""

    columns = _columns(municipio="Text", codigoDane="Text", tieneHijos="Text", fechaCorte="Number")
    row = {"municipio": "X", "codigoDane": "05790", "tieneHijos": "Sí", "fechaCorte": "20261130"}
    listing = screen_rows(columns, [row] * 3, dataset_name="Condiciones de personas desmovilizadas")
    other = screen_rows(columns, [row] * 3, dataset_name="Estaciones de monitoreo")

    assert listing.verdict == DUDOSA
    assert _codes(listing) == {"personas_sin_conteo"}
    assert other.verdict == APTA


def test_measure_in_people_listing_keeps_it_suitable() -> None:
    columns = _columns(programa="Text", matriculado="Number")
    rows = [
        {"programa": "Derecho", "matriculado": "120"},
        {"programa": "Artes", "matriculado": "45"},
    ]

    assert screen_rows(columns, rows, dataset_name="Estudiantes por programa").verdict == APTA


def test_demographic_column_empty_in_the_sample_is_flagged() -> None:
    screening = screen_rows(_columns(barrio="Text", sexo="Text"), [{"barrio": "X"}])

    assert screening.verdict == DUDOSA
    assert _codes(screening) == {"dato_demografico_sin_muestra"}


def test_total_hours_do_not_count_people() -> None:
    columns = _columns(genero="Text", totalHoras="Number")
    screening = screen_rows(columns, [{"genero": "MUJER", "totalHoras": "156"}])

    assert "dato_demografico_sin_conteo" in _codes(screening)
