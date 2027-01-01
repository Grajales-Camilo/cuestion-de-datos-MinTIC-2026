"""Revisión de filas de muestra para clasificar fuentes por lotes (RF-401).

Complementa `pii_classifier.py`, que solo ve nombres de columnas: una fuente
puede tener nombres inocuos y publicar una fila por persona, o conteos tan
pequeños que una persona sea identificable. Módulo puro, sin red ni base.

El resultado es una PROPUESTA para revisión humana. No cambia la elegibilidad:
eso exige registrar la fuente en los metadatos versionados
(contracts/validacion-calidad.md §3.1). Las señales llevan el código y la
columna, nunca valores de las filas.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from app.catalog.normalize import NormalizedColumn
from app.db.publishers import normalize_publisher_name as _normalize

# Mismo mínimo que exige el contrato para agregados de riesgo `medium`.
MIN_GROUP_SIZE = 5
# Geometrías y textos muy largos: el comienzo basta y evita búsquedas lentas.
_MAX_VALUE_CHARS = 500

APTA = "apta"
DUDOSA = "dudosa"
BLOQUEADA = "bloqueada"

_GIVEN_NAMES = frozenset(
    "JOSE JUAN LUIS CARLOS JORGE PEDRO MIGUEL ANGEL ANDRES FELIPE SANTIAGO DANIEL DAVID DIEGO "
    "ALEJANDRO SEBASTIAN NICOLAS CAMILO JULIAN JAVIER FERNANDO FRANCISCO GUSTAVO HERNAN HERNANDO "
    "HUGO IVAN JAIME JAIRO JESUS JOAQUIN JOHN JHON JONATHAN LEONARDO MANUEL MARIO MARTIN MAURICIO "
    "OSCAR OSWALDO PABLO RAFAEL RAMIRO RAUL RICARDO ROBERTO RODRIGO RUBEN SERGIO VICTOR WILLIAM "
    "WILSON YESID ALBERTO ALFONSO ALFREDO ALVARO ANTONIO ARMANDO ARTURO AUGUSTO CESAR EDGAR "
    "EDUARDO EDWIN ENRIQUE ERNESTO FABIAN FABIO FREDY GABRIEL GERMAN GILBERTO GONZALO GUILLERMO "
    "HECTOR HENRY HUMBERTO IGNACIO NELSON OMAR ORLANDO MARIA ANA LUZ MARTHA CLAUDIA SANDRA "
    "PATRICIA GLORIA ADRIANA ALEJANDRA ANDREA ANGELA BEATRIZ BLANCA CAROLINA CATALINA CECILIA "
    "CONSUELO CRISTINA DIANA DORA ELENA ELIZABETH ESPERANZA ESTHER FLOR GLADYS INES ISABEL JANETH "
    "JENNY JOHANNA JULIANA KAREN LAURA LEIDY LILIANA LINA LORENA LUCIA LUISA MARCELA MARGARITA "
    "MARINA MARTA MERCEDES MIREYA MONICA NANCY NATALIA NELLY NIDIA NORMA NUBIA OLGA PAOLA PAULA "
    "PILAR ROCIO ROSA RUTH SILVIA SOFIA SONIA STELLA TATIANA TERESA VALENTINA VIVIANA YANETH "
    "YOLANDA CAMILA DANIELA SARA".split()
)
_SURNAMES = frozenset(
    "GARCIA RODRIGUEZ MARTINEZ LOPEZ GONZALEZ HERNANDEZ SANCHEZ RAMIREZ PEREZ GOMEZ DIAZ TORRES "
    "VARGAS RUIZ JIMENEZ MORENO ROJAS MUNOZ ORTIZ GUTIERREZ CASTRO ALVAREZ ROMERO SUAREZ HERRERA "
    "QUINTERO MEDINA CASTILLO RIVERA GIRALDO VALENCIA RAMOS MORALES CARDONA CARDENAS OSORIO "
    "RESTREPO PARRA GUERRERO MENDOZA CORREA CORTES OSPINA RINCON MEJIA LEON ARIAS DUQUE GUZMAN "
    "VEGA ACOSTA DELGADO MARIN AGUDELO SALAZAR FLOREZ VELASQUEZ BEDOYA CONTRERAS NAVARRO ESPINOSA "
    "CABRERA PENA REYES ZAPATA SOTO ESCOBAR ARANGO LONDONO HOYOS BUITRAGO MONTOYA VELEZ URIBE "
    "PINEDA CARVAJAL DUARTE FRANCO FERNANDEZ FORERO GALINDO GUEVARA IBARRA LOZANO MALDONADO "
    "MARULANDA MOLINA MONTES MOSQUERA NIETO PALACIOS PATINO PINZON PRADA PRIETO QUIROGA SANDOVAL "
    "SERRANO SIERRA SILVA SOLANO TOVAR TRUJILLO URREA VERGARA VILLA VILLEGAS CAICEDO BERNAL "
    "BELTRAN BECERRA AVILA ARDILA AMAYA CALDERON CANO CHAVEZ CUELLAR MESA NARVAEZ OROZCO PAEZ "
    "BARRERA BENAVIDES".split()
)

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.\w+")
_MOBILE = re.compile(r"(?<!\d)3[0-5]\d[ -]?\d{3}[ -]?\d{4}(?!\d)")
_ADDRESS = re.compile(
    r"\b(?:CL|CLL|CALLE|CRA?|KRA?|CARRERA|TV|TRANSVERSAL|DG|DIAGONAL|MZ|MANZANA|AV|AC|AK)\b"
    r"\.? *(?:NO\.? *)?\d+",
    re.IGNORECASE,
)
# Direcciones sin abreviatura de vía, como "SECTOR 20 09 17" o "12 45 CS 3".
# Solo se usa en columnas que se llaman dirección.
_ADDRESS_PARTS = re.compile(r"\d+[A-Z]?\W+(?:\w+\W+)?\d+", re.IGNORECASE)
_ADDRESS_NAME = re.compile(r"\bDIRECCION|\bDIRECC?I N\b|\bDOMICILIO|\bNOMENCLATURA")
_DOCUMENT_NAME = re.compile(
    r"\bCEDULA\b(?! CATASTRAL)|\bDOCUMENTO\b.*\b(?:IDENTIDAD|PERSONA)|\bIDENTIFICACION\b|"
    r"^DOCUMENTO$|^CC$"
)
_DOCUMENT_VALUE = re.compile(r"\d{6,10}")
# Nombres de lugares y entidades públicas llevan con frecuencia nombres de persona.
_PLACE_OR_ENTITY = re.compile(
    r"REGION|MUNICIPIO|DEPARTAMENTO|VEREDA|BARRIO|CORREGIMIENTO|COMUNA|LOCALIDAD|INSTITUCION|"
    r"SEDE|COLEGIO|ESTABLECIMIENTO|ESCENARIO|PARQUE|HOSPITAL|BIBLIOTECA|ENTIDAD|PREDIO|CUENCA"
)

_DEMOGRAPHIC_NAME = re.compile(
    r"\bEDAD|\bETARIO|\bSEXO|\bGENERO\b|\bETNI|DISCAPACI|ORIENTACION SEXUAL|ESTADO CIVIL|"
    r"NACIONALIDAD|ESTRATO|ESCOLARIDAD|NIVEL EDUCATIVO|OCUPACION|NACIMIENTO|\bEPS\b|"
    r"CURSO DE VIDA|CICLO (?:DE )?VI(?:DA|TAL)|^ESTU\b|"
    r"DIAGNOSTICO|HECHO VICTIMIZANTE|GRUPO POBLACIONAL|"
    r"HOMBRE|MUJER|MASCULINO|FEMENINO|INDIGENA|AFRO|\bLGBT|\bNIN[OA]S?\b|ADOLESCENTE"
)
_PEOPLE_NAME = re.compile(
    r"PERSONA|SOLICITANTE|VICTIMA|PACIENTE|BENEFICIARI|ESTUDIANTE|MATRICULAD|POBLACION|HABITANTE|"
    r"CASOS|AFILIAD|USUARI|ATENDID|FALLECID|DEFUNCION|NACIDOS|HOMBRE|MUJER|MASCULINO|FEMENINO|"
    r"INDIGENA|AFRO|\bNIN[OA]S?\b|ADOLESCENTE|APRENDICES|INSCRITOS|GRADUADOS"
)
_COUNT_NAME = re.compile(
    r"TOTAL|CANTIDAD|\bCANT\b|NUMERO|\bNUM\b|\bNRO\b|\bNO\b|\bN DE\b|CONTEO|FRECUENCIA|"
    r"CASOS|POBLACION|^NUMERADOR"
)
_NOT_PEOPLE_COUNT = re.compile(
    r"PREDIO|VIVIENDA|CONTRATO|PROYECTO|SEDE|EVENTO|ACTIVIDAD|VEHICULO|\bKIT|\bDIAS|HORAS|AREA|"
    r"\bANO\b|TELEFONO|DOCUMENTO|IDENTIFICACION"
)
_RATE_NAME = re.compile(r"PORCENT|%|TASA|PROMEDIO|INDICE|RAZON|COBERTURA|VALOR|COSTO|CODIGO|\bCOD")
# Un conteo de 1 a 4 en estos temas expone a alguien aunque no haya desglose.
_SENSITIVE_TOPIC = re.compile(
    r"SUICID|VIOLENCIA (?:SEXUAL|INTRAFAMILIAR|DE GENERO|CONTRA)|ABUSO SEXUAL|DELITOS? SEXUAL|"
    r"\bVIH\b|\bSIDA\b|ABORTO|TRATA DE PERSONAS|DESAPARICION|DESAPARECID|FEMINICID|SALUD MENTAL|"
    r"SUSTANCIAS PSICOACTIVAS|MORBILIDAD|\bVICTIMAS?\b|DESPLAZAMIENTO|DESPLAZAD|"
    r"MORTALIDAD|MUERTES?\b|EMBARAZO|FECUNDIDAD|DISCAPACI|INTERES EN SALUD"
)
_PROPERTY_ID_NAME = re.compile(
    r"NUMERO PREDIAL|NUM PRED|CEDULA CATASTRAL|CODIGO PREDIAL|MATRICULA INMOBILIARIA|^PLACA$"
)
# Exige una letra o un separador: un código DANE de sede también tiene 12 dígitos.
_MAC_ADDRESS = re.compile(r"(?=.*[A-Fa-f:-])(?:[0-9A-Fa-f]{2}[:-]?){5}[0-9A-Fa-f]{2}")
# Columnas cuyo valor cuenta personas o hechos: la fila es un grupo, no un caso.
_GROUP_SIZE_NAME = re.compile(
    r"^(?:TOTAL|CANTIDAD|CANT|CONTEO|FRECUENCIA|CASOS|EVENTOS|PERSONAS|POBLACION|HABITANTES|"
    r"VICTIMAS|ESTUDIANTES|MATRICULADOS|INSCRITOS|ADMITIDOS|GRADUADOS|BENEFICIARIOS|FALLECIDOS|"
    r"DEFUNCIONES|NACIMIENTOS|HOMBRES|MUJERES|PER (?:OCU|DECLA|UBIC|SA))\b|"
    r"\b(?:NUMERO|NUM|NRO|NO|N) (?:DE |TOTAL DE )?(?:CASOS|PERSONAS|PACIENTES|ESTUDIANTES|"
    r"MATRICULADOS|BENEFICIARI[OA]S|VICTIMAS|SOLICITANTES|HABITANTES|EVENTOS|REGISTROS|"
    r"ATENCIONES|USUARIOS|AFILIADOS|INSCRITOS|HOMBRES|MUJERES|APRENDICES|GRADUADOS)\b"
)
# Títulos que anuncian personas: sin ninguna medida, cada fila puede ser una de ellas.
_PEOPLE_TITLE = re.compile(
    r"\bPERSONAS?\b|DESMOVILIZAD|REINTEGRACION|REINCORPORACION|PACIENTE|VICTIMA|BENEFICIARI|"
    r"DOCENTE|FUNCIONARI|SERVIDORES PUBLICOS|CONTRATISTA|ESTUDIANTE|APRENDICES|GRADUAD|EGRESAD|"
    r"ASPIRANTE|ADMITID|MATRICULAD|POBLACION"
)
_NOT_MEASURE_NAME = re.compile(
    r"COD|DANE|DIVIPOL|FECHA|\bANO\b|ANIO|\bMES\b|\bDIA\b|PERIODO|VIGENCIA|SEMESTRE|\bID\b|"
    r"RESOLUCI|RADICADO|ORDEN|CONSECUTIVO|LATITUD|LONGITUD|DOCUMENTO|IDENTIFICACI|TELEFONO|"
    r"COMUNA|ESTRATO|\bNIT\b|^N$|^NO$|^ITEM$"
)
_SPLIT_NAME = re.compile(r"^(?:PRIMER |SEGUNDO )?(?:NOMBRES?|APELLIDOS?)(?: \d)?$")
_COMPANY_ID = re.compile(r"[89]\d{8}\d?")
_SEX_VALUES = frozenset({"F", "M", "FEMENINO", "MASCULINO", "HOMBRE", "MUJER"})
_CIVIL_VALUES = frozenset(
    {"SOLTERO", "SOLTERA", "CASADO", "CASADA", "UNION LIBRE", "SOLTERO A", "CASADO A"}
)


@dataclass(frozen=True)
class Signal:
    code: str
    column: str
    blocks: bool = False


@dataclass
class RowScreening:
    verdict: str
    signals: list[Signal] = field(default_factory=list)


def _name(column: NormalizedColumn) -> str:
    raw = (column.display_name or column.field_name).replace("_", " ")
    # "GrupoEtarioDelSolicitante" -> "Grupo Etario Del Solicitante"
    return _normalize(re.sub(r"(?<=[a-záéíóúñ])(?=[A-ZÁÉÍÓÚÑ])", " ", raw))


def _tokens(value: str) -> list[str]:
    return re.sub(r"[^A-Z ]", " ", _normalize(value)).split()


def _is_person_name(value: str) -> bool:
    tokens = _tokens(value)
    known = [token for token in tokens if token in _GIVEN_NAMES or token in _SURNAMES]
    return (
        2 <= len(tokens) <= 6
        and any(token in _GIVEN_NAMES for token in tokens)
        and any(token in _SURNAMES for token in tokens)
        and len(known) >= len(tokens) / 2
    )


def _mentions_person(value: str) -> bool:
    tokens = _tokens(value)
    return any(
        token in _GIVEN_NAMES and any(near in _SURNAMES for near in tokens[i + 1 : i + 3])
        for i, token in enumerate(tokens)
    )


def _has_known_name(value: str) -> bool:
    return any(token in _GIVEN_NAMES or token in _SURNAMES for token in _tokens(value))


def _is_personal_document(value: str) -> bool:
    digits = re.sub(r"[., ]", "", value)
    return bool(_DOCUMENT_VALUE.fullmatch(digits)) and not _COMPANY_ID.fullmatch(digits)


def _share(values: Sequence[str], predicate) -> float:
    return sum(map(bool, map(predicate, values))) / len(values)


def _as_number(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def people_count_columns(
    columns: Sequence[NormalizedColumn], dataset_name: str = ""
) -> list[str]:
    """Columnas que cuentan personas con desglose demográfico o en un tema sensible.

    Son las que pueden revelar a alguien con un grupo pequeño. Fuera de los temas
    sensibles, un total sin desglose (población municipal) no basta. El resultado
    sirve para consultar en el portal si existen valores entre 1 y 4 en TODA la
    fuente y no solo en la muestra.
    """

    names = {column.field_name: _name(column) for column in columns}
    sensitive = bool(_SENSITIVE_TOPIC.search(_normalize(dataset_name)))
    if not sensitive and not any(_DEMOGRAPHIC_NAME.search(name) for name in names.values()):
        return []
    counts = []
    for field_name, name in names.items():
        if _GROUP_SIZE_NAME.search(name) or (sensitive and re.search(r" [FM]$", name)):
            counts.append(field_name)
            continue
        if _RATE_NAME.search(name) or _NOT_PEOPLE_COUNT.search(name):
            continue
        is_count = bool(_COUNT_NAME.search(name))
        names_people = bool(_PEOPLE_NAME.search(name))
        # "HOMBRES" o "CANTIDAD" cuentan; "ESTRATO" o "TIPO DE POBLACION" describen.
        if (is_count and not re.match(r"(?:TIPO|GRUPO|NOMBRE|RANGO)\b", name)) or (
            names_people and re.search(r"HOMBRES|MUJERES|NIN[OA]S|MASCULINO|FEMENINO", name)
        ):
            counts.append(field_name)
    return counts


def screen_rows(
    columns: Sequence[NormalizedColumn],
    rows: Sequence[Mapping[str, object]],
    *,
    dataset_name: str = "",
    small_group_columns: Sequence[str] = (),
) -> RowScreening:
    """Propone un resultado a partir de una muestra de filas.

    `small_group_columns`: columnas de `people_count_columns` con algún grupo de
    1 a 4 personas en toda la fuente. Se suman a las que muestre la muestra.
    """

    if not rows:
        return RowScreening(DUDOSA, [Signal("sin_filas", "")])

    signals: list[Signal] = []
    quasi_identifiers: list[str] = []
    has_count = False
    has_measure = False

    for column in columns:
        raw = [row.get(column.field_name) for row in rows]
        values = [
            (value if isinstance(value, str) else json.dumps(value))[:_MAX_VALUE_CHARS]
            for value in raw
            if value not in (None, "")
        ]
        name = _name(column)
        if not values:
            # Vacía en la muestra no significa vacía en la fuente.
            if _DEMOGRAPHIC_NAME.search(name) and not _GROUP_SIZE_NAME.search(name):
                signals.append(Signal("dato_demografico_sin_muestra", column.field_name))
            continue
        distinct = {_normalize(value) for value in values}
        # Un código, un valor o un "número de solicitud" no convierten la fila en un grupo.
        is_numeric = _share(values, lambda v: _as_number(v) is not None) > 0.5
        has_count = has_count or (
            is_numeric
            and bool(_GROUP_SIZE_NAME.search(name))
            and not re.search(r"\bHORAS\b", name)
        )
        # Un indicador 0/1 describe a alguien; no mide un grupo.
        has_measure = has_measure or (
            is_numeric and not _NOT_MEASURE_NAME.search(name) and not distinct <= {"0", "1"}
        )

        if not _PLACE_OR_ENTITY.search(name):
            people = _share(values, _is_person_name)
            if people >= 0.3:
                signals.append(Signal("nombres_de_persona", column.field_name, blocks=True))
            elif people > 0 or _share(values, _mentions_person) > 0.02:
                signals.append(Signal("posible_nombre_de_persona", column.field_name))
        if _SPLIT_NAME.search(name) and _share(values, _has_known_name) >= 0.3:
            signals.append(Signal("nombres_de_persona", column.field_name, blocks=True))
        if any(_EMAIL.search(value) for value in values):
            signals.append(Signal("correo", column.field_name))
        if column.data_type.lower() == "text" and _share(values, _MOBILE.search) > 0.1:
            signals.append(Signal("telefono_celular", column.field_name))
        if _share(values, _ADDRESS.search) > 0.3 or (
            _ADDRESS_NAME.search(name) and _share(values, _ADDRESS_PARTS.search) > 0.3
        ):
            signals.append(Signal("direccion", column.field_name))
        if (
            _DOCUMENT_NAME.search(name)
            and "NIT" not in name.split()
            and len(distinct) > 1
            and _share(values, _is_personal_document) > 0.5
        ):
            signals.append(Signal("documento_de_identidad", column.field_name, blocks=True))

        if _PROPERTY_ID_NAME.search(name):
            signals.append(Signal("identificador_de_predio_o_vehiculo", column.field_name))
        if len(distinct) > 1 and _share(values, _MAC_ADDRESS.fullmatch) > 0.5:
            signals.append(Signal("identificador_de_dispositivo", column.field_name))

        is_sex = bool(distinct & _SEX_VALUES) and len(distinct) <= 5
        is_count_by_group = bool(re.search(r"HOMBRES|MUJERES|MASCULINO|FEMENINO", name))
        if is_sex or distinct & _CIVIL_VALUES:
            quasi_identifiers.append(column.field_name)
        elif _DEMOGRAPHIC_NAME.search(name) and not is_count_by_group:
            quasi_identifiers.append(column.field_name)

    if len(quasi_identifiers) >= 2 and not has_count:
        signals.append(Signal("fila_por_persona", ", ".join(quasi_identifiers), blocks=True))

    small_groups = set(small_group_columns) | {
        field_name
        for field_name in people_count_columns(columns, dataset_name)
        if _has_small_group(rows, field_name)
    }
    signals.extend(Signal("grupo_menor_de_5", name) for name in sorted(small_groups))

    # Un solo dato demográfico sin conteo puede ser una fila por persona.
    if len(quasi_identifiers) == 1 and not has_count:
        signals.append(Signal("dato_demografico_sin_conteo", quasi_identifiers[0]))

    if (
        _PEOPLE_TITLE.search(_normalize(dataset_name))
        and not has_count
        and not has_measure
        and not quasi_identifiers
    ):
        signals.append(Signal("personas_sin_conteo", ""))

    if any(signal.blocks for signal in signals):
        return RowScreening(BLOQUEADA, signals)
    return RowScreening(DUDOSA if signals else APTA, signals)


def _has_small_group(rows: Sequence[Mapping[str, object]], field_name: str) -> bool:
    numbers = (_as_number(str(row[field_name])) for row in rows if row.get(field_name))
    return any(number is not None and 0 < number < MIN_GROUP_SIZE for number in numbers)
