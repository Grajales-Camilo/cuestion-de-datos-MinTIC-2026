"""Etiquetado semántico determinista y relevancia de claims públicos.

RF-212 (T-617C, contrato aprobado en T-617C-A, `contracts/api-rest.md` §4c).
Módulo puro: sin I/O, sin LLM. Deriva `label`/`label_status` exclusivamente
de metadatos estructurados (nombre real de columna fuente) y clasifica la
relevancia de una columna para la narrativa principal por su vocabulario
estructural, nunca por `case_id`, `dataset_id`, el texto literal de una
pregunta concreta ni el valor numérico presentado.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

LabelStatus = Literal["verified", "ambiguous"]

#: Sentinel usado para columnas sin nombre de campo real (p. ej. `count(*)`
#: o el alias de agrupación de privacidad `group_count`). No es un alias
#: SoQL filtrable: se traduce a una etiqueta estructural fija, nunca a un
#: `dim_N`/`metric_N`.
COUNT_FIELD_SENTINEL = "__count__"
_COUNT_LABEL = "Conteo de registros"

_SAFE_FIELD_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_INTERNAL_ALIAS_RE = re.compile(r"^(dim_\d+|metric_[a-z]+_\d+|group_count)$")

_AUXILIARY_TOKENS = frozenset(
    {
        "codigo",
        "cod",
        "id",
        "identificador",
        "sigep",
        "nit",
        "llave",
        "key",
        "uuid",
        "consecutivo",
        "radicado",
    }
)
_IDENTIFIER_TOKENS = _AUXILIARY_TOKENS | {"postal", "divipola"}
#: Nombres con que las fuentes titulan la columna del año.
YEAR_TOKENS = frozenset({"ano", "anio", "anno", "year", "vigencia"})
_TEMPORAL_TOKENS = YEAR_TOKENS | frozenset(
    {
        "fecha",
        "mes",
        "periodo",
        "año",
        "trimestre",
        "semestre",
    }
)

ColumnRelevance = Literal["primary", "temporal", "auxiliary"]

#: Artículos, preposiciones y conjunciones sin contenido temático propio.
#: T-617B-C13-D8 (golden-v2, pilot-018-transporte-ferreo):
#: `dataset_topic_overlaps_intent` comparaba tokens sin filtrar estos
#: conectores, así que CUALQUIER par de textos en español coincidía
#: trivialmente en "de"/"y" -- la pregunta ("¿Qué concesiones y
#: operadores...?") y el dataset de repliegue equivocado ("Operación de
#: pasajeros... por carretera") solo compartían esos conectores, nunca un
#: token con contenido real, pero el gate igual devolvía `True`. Se filtran
#: aquí, en el tokenizador compartido, porque ninguno de los cuatro usos de
#: `_tokens` (columnas, identificadores, tokens de intención, nombre de
#: dataset) puede depender legítimamente de un conector como señal.
#: Deliberadamente NO incluye pronombres interrogativos ("cuanto"/"cuanta"/
#: "cuantos"/"cuantas", "cual", "donde", etc.): `_distinct_count_specs`
#: (`deterministic_pipeline.py`) y `_direct_quantity_column`
#: (`llm_contracts.py`) ya los usan como señal léxica real -- filtrarlos
#: aquí les habría quitado la única evidencia con la que detectan la
#: pregunta ("¿Cuántas... distintas...?").
STOPWORDS = frozenset(
    {
        "a",
        "al",
        "con",
        "de",
        "del",
        "desde",
        "e",
        "el",
        "en",
        "entre",
        "hacia",
        "hasta",
        "la",
        "las",
        "lo",
        "los",
        "ni",
        "o",
        "para",
        "por",
        "segun",
        "sin",
        "sobre",
        "u",
        "un",
        "una",
        "unas",
        "unos",
        "y",
    }
)


_MANGLED_CODE_RE = re.compile(r"(?<![a-z0-9])c_digo_?")
_JOINED_CODE_RE = re.compile(r"(?<=[a-z]{4})codigo(?![a-z])|(?<![a-z])codigo(?=[a-z]{4})")
_MANGLED_YEAR_RE = re.compile(r"(?<![a-z0-9])a_o(?![a-z0-9])")


def _tokens(value: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
    # Socrata publica "Código" como `c_digo` en el nombre técnico: sin
    # repararlo, un código se trataba como cifra y perdía el cero inicial.
    plain = _MANGLED_CODE_RE.sub("codigo ", plain)
    plain = _MANGLED_YEAR_RE.sub("ano", plain)
    # `municipiocodigo` y `codigomunicipio` también son códigos.
    plain = _JOINED_CODE_RE.sub(" codigo ", plain)
    return set(re.findall(r"[a-z0-9]+", plain)) - STOPWORDS


#: "ejecutado_a_o" o "valor_vigencia" son el dinero o la meta de ese año. El
#: orden importa: "año ejecutado" sí es un año.
_YEARLY_AMOUNT_RE = re.compile(
    r"^(?:(?:apropiad|asignad|comprometid|ejecutad|facturad|girad|pagad|presupuestad|programad"
    r"|recaudad)[oa]s?|montos?|valor(?:es)?)[\W_]"
)


def names_yearly_amount(name: str) -> bool:
    """La columna guarda una cifra anual y no el año mismo."""

    plain = unicodedata.normalize("NFKD", name.casefold()).encode("ascii", "ignore").decode()
    return bool(_YEARLY_AMOUNT_RE.match(plain.strip()) and _tokens(name) & YEAR_TOKENS)


#: Socrata cambia cada letra acentuada o "ñ" por "_" en el nombre técnico.
_MANGLED_WORDS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])"), word)
    for pattern, word in (
        (r"([a-z]+[cgsx])i_n", r"\1ión"),
        ("a_o", "año"),
        ("a_os", "años"),
        ("c_digo", "código"),
        ("c_digos", "códigos"),
        ("g_nero", "género"),
        ("n_mero", "número"),
        ("categor_a", "categoría"),
    )
)


def looks_like_internal_alias(value: str) -> bool:
    """Detecta si `value` tiene la forma de un alias interno de ejecución
    (`dim_N`, `metric_<op>_N`, `group_count`) que nunca debe filtrarse como
    nombre público de columna (RF-212)."""

    return bool(_INTERNAL_ALIAS_RE.match(value))


def humanize_field_name(field_name: str) -> str | None:
    """Humaniza de forma segura y determinista un nombre de columna real.

    Solo actúa sobre identificadores con la forma típica de columnas
    Socrata (minúsculas, dígitos, guion bajo) y nunca sobre algo que ya
    parezca un alias interno. No infiere significado: es una transformación
    mecánica del nombre ya existente, nunca una invención de contenido nuevo.
    Solo repone la letra que Socrata cambió por "_" cuando la palabra tiene
    una única lectura posible ("reprobaci_n").
    """

    if field_name == COUNT_FIELD_SENTINEL:
        return _COUNT_LABEL
    if looks_like_internal_alias(field_name):
        return None
    if not _SAFE_FIELD_NAME_RE.match(field_name):
        return None
    for mangled, word in _MANGLED_WORDS:
        field_name = mangled.sub(word, field_name)
    words = [word for word in field_name.split("_") if word]
    if not words:
        return None
    text = " ".join(words)
    return text[0].upper() + text[1:]


def derive_claim_label(source_columns: tuple[str, ...]) -> tuple[str | None, LabelStatus]:
    """Deriva `label`/`label_status` desde los nombres de columna reales usados.

    Un claim que usa exactamente una columna fuente identificable obtiene una
    etiqueta verificada. Un claim que combina varias columnas distintas (p.
    ej. una fórmula derivada entre columnas distintas) o cuya columna no
    puede humanizarse de forma segura queda ambiguo: la cifra se conserva
    (RF-211), pero sin etiqueta inventada.
    """

    distinct = tuple(dict.fromkeys(source_columns))
    if len(distinct) != 1:
        return None, "ambiguous"
    label = humanize_field_name(distinct[0])
    if label is None:
        return None, "ambiguous"
    return label, "verified"


def classify_column_relevance(field_name: str) -> ColumnRelevance:
    if field_name == COUNT_FIELD_SENTINEL:
        return "primary"
    tokens = _tokens(field_name)
    if tokens & _AUXILIARY_TOKENS:
        return "auxiliary"
    if tokens & _TEMPORAL_TOKENS and not names_yearly_amount(field_name):
        return "temporal"
    return "primary"


def is_identifier_field_name(field_name: str) -> bool:
    """Clasifica identificadores/códigos que deben conservarse como texto.

    Aunque Socrata declare algunas de estas columnas como numéricas, sus
    valores no son magnitudes: ceros iniciales, puntos y longitud forman parte
    de la identidad publicada y no se pueden redondear (RF-211/RNF-003).
    """

    return bool(_tokens(field_name) & _IDENTIFIER_TOKENS)


def intent_relevance_tokens(topic: str, administrative_terms: tuple[str, ...]) -> frozenset[str]:
    """Tokens semánticos de la intención usados para permitir columnas
    auxiliares/temporales explícitamente solicitadas. Nunca incluye
    `case_id`, `dataset_id` ni literales de un caso concreto: solo el texto
    de la propia intención de la corrida en curso."""

    return frozenset(_tokens(" ".join((topic, *administrative_terms))))


_CODE_IN_QUESTION_RE = re.compile(r"\bcodigos?\s+(?:de(?:l|\s+la)?\s+)?([a-z0-9]+)")


def question_calls_field_a_code(field_name: str, question: str) -> bool:
    """"¿Qué código NUSD...?" declara que `nusd` es un código, no una cifra.

    La columna debe llamarse solo así: "código del proyecto" no convierte
    `valor_proyecto` en un código.
    """

    named = set(_CODE_IN_QUESTION_RE.findall(_normalize(question))) - STOPWORDS
    columns = _tokens(field_name)
    return bool(columns) and columns <= named


def is_year_field_name(field_name: str) -> bool:
    return bool(_tokens(field_name) & YEAR_TOKENS) and not names_yearly_amount(field_name)


def _tokens_overlap(requested: str, other: str) -> bool:
    if requested == other or (
        min(len(requested), len(other)) >= 4 and (requested in other or other in requested)
    ):
        return True
    # "regímenes" pide la columna "regimenadministradoradesc".
    return any(
        requested.endswith(plural)
        and len(stem := requested.removesuffix(plural)) >= 5
        and other.startswith(stem)
        for plural in ("s", "es")
    )


def column_is_explicitly_requested(
    field_name: str,
    *,
    requested_tokens: frozenset[str],
) -> bool:
    """Comprueba solapamiento léxico entre una columna y la intención.

    Esta señal es más estricta que ``claim_is_relevant_to_narrative``: no
    basta con que una columna sea primaria. Se exige que alguno de sus tokens
    estructurados aparezca en la intención (o comparta una raíz de al menos
    cuatro caracteres). Sirve para seleccionar de forma conservadora campos
    textuales de una fila única sin exponer columnas auxiliares que el usuario
    no pidió. Nunca inspecciona valores, ``case_id`` ni ``dataset_id``.
    """

    column_tokens = _tokens(field_name)
    return any(
        _tokens_overlap(requested, column)
        for requested in requested_tokens
        for column in column_tokens
    )


def dataset_topic_overlaps_intent(
    dataset_name: str,
    *,
    requested_tokens: frozenset[str],
) -> bool:
    """Comprueba solapamiento léxico entre el nombre publicado del dataset y
    la intención (T-617B-C13, RF-205/RF-211).

    Hallazgo real (golden-v1, `pilot-026-paridad-genero`/`pilot-027-paridad-
    etnica`): cuando los candidatos mejor rankeados no producen evidencia
    elegible, el runtime se repliega a un candidato posterior (p. ej.
    `ji8i-4anb`, "deserción escolar") cuyas columnas son léxicamente
    "primarias" (`classify_column_relevance` nunca las marca auxiliar/
    temporal), así que `claim_is_relevant_to_narrative` las deja pasar pese a
    no tener ninguna relación temática con la pregunta ("paridad de
    género"/"paridad étnica"). El nombre de columna no es una señal
    confiable de tema (`cantidad`, `capacidad` no repiten la pregunta), pero
    el NOMBRE PUBLICADO del dataset sí está escrito en lenguaje natural y
    normalmente sí lo hace -- es la misma señal ya usada por la recuperación
    semántica, aplicada aquí como sanidad determinista adicional, nunca por
    `case_id`/`dataset_id` ni un candidato concreto.
    """

    if not requested_tokens:
        return True
    name_tokens = _tokens(dataset_name)
    return any(
        _tokens_overlap(requested, token) for requested in requested_tokens for token in name_tokens
    )


def fallback_dataset_topically_relevant(
    dataset_name: str | None,
    *,
    requested_tokens: frozenset[str],
    accepted_candidate_index: int | None,
    column_names: tuple[str, ...] = (),
) -> bool:
    """Envoltorio de `dataset_topic_overlaps_intent` que solo se activa para
    un candidato de repliegue (`accepted_candidate_index > 0`); el rank-1
    nunca se penaliza por esta señal (ver `dataset_topic_overlaps_intent`).

    T-617B-C13-D9 (golden-v2, pilot-018-transporte-ferreo): esta misma
    comprobación debe aplicarse tanto a los claims cuantitativos
    (`deterministic_runtime.py`) como a los HECHOS TEXTUALES ya persistidos
    que consulta `runner.py` (`has_internal_textual_result`) -- son dos
    consumidores distintos de la misma señal de repliegue-sin-relación-
    temática, no dos heurísticas separadas. Sin este helper compartido, un
    candidato de repliegue con claims cuantitativos correctamente
    descartados por tema (`5r3g-zv5z`, "Tráfico Portuario Marítimo") aun así
    completaba la síntesis citando un hecho textual de esa misma columna sin
    relación (`tipo_carga`: "GRANEL LÍQUIDO"/"CONTENEDORES") para una
    pregunta de concesiones ferroviarias, porque `runner.py` nunca consultaba
    esta señal en absoluto.
    """

    if dataset_name is None or accepted_candidate_index is None or accepted_candidate_index == 0:
        return True
    return dataset_topic_overlaps_intent(
        dataset_name, requested_tokens=requested_tokens
    ) or any(_column_names_the_request(name, requested_tokens) for name in column_names)


def _column_names_the_request(field_name: str, requested_tokens: frozenset[str]) -> bool:
    """Una columna que repite al menos dos palabras de la pregunta la responde.

    "hallazgos_administrativos" es la cifra pedida aunque el título del dataset
    no la mencione. Una sola palabra ("departamento") o un código no bastan.
    """

    if classify_column_relevance(field_name) != "primary":
        return False
    columns = _tokens(field_name)
    named = {
        requested
        for requested in requested_tokens
        if len(requested) >= 4 and any(_tokens_overlap(requested, token) for token in columns)
    }
    return len(named) >= 2


def claim_is_relevant_to_narrative(
    source_columns: tuple[str, ...],
    *,
    requested_tokens: frozenset[str],
) -> bool:
    """Decide si un claim pertenece a la narrativa principal.

    Genérico y semántico: nunca condiciona por `case_id`, `dataset_id` ni el
    texto literal de una pregunta concreta, solo por la categoría léxica del
    nombre de columna y los tokens de la intención de la corrida en curso.
    Identificadores auxiliares quedan fuera salvo que la intención los
    mencione explícitamente (mismo vocabulario de categoría, no un valor
    concreto). Las columnas temporales sirven de contexto, no de cifra
    principal, salvo que la intención los solicite explícitamente.
    """

    if not source_columns:
        return True
    classifications = {classify_column_relevance(name) for name in source_columns}
    if "auxiliary" in classifications:
        return bool(requested_tokens & _AUXILIARY_TOKENS)
    if classifications == {"temporal"}:
        return bool(requested_tokens & _TEMPORAL_TOKENS)
    return True


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()


def build_presentation_warnings(claims: list[dict]) -> list[dict]:
    """Construye `presentation_warnings` (RF-212, `contracts/api-rest.md`
    §4c) a partir de los claims públicos ya serializados. Vacío cuando
    ningún claim quedó con `label_status="ambiguous"`; nunca se deriva de
    `evidence[].quality.warnings_user` ni la reemplaza."""

    return [
        {
            "claim_id": claim["claim_id"],
            "code": "AMBIGUOUS_LABEL",
            "message_user": (
                "No se pudo asociar esta cifra con una etiqueta verificable; "
                "se conserva por ser útil y verificable, pero su significado "
                "exacto no está confirmado."
            ),
        }
        for claim in claims
        if claim.get("label_status") == "ambiguous"
    ]


#: Publicador citado en la pregunta: una sigla en mayúsculas o un nombre propio
#: tras "según"/"de acuerdo con". "según sexo" no nombra ninguna fuente.
_REQUESTED_SOURCE_RE = re.compile(
    r"\b(?:[Ss]eg[uú]n|[Dd]e acuerdo con|[Dd]e acuerdo a|[Ff]uente:?)\s+"
    r"(?:(?:los\s+)?datos\s+(?:de\s+)?)?(?:(?:el|la|los|las|del)\s+)?"
    r"([A-ZÁÉÍÓÚÑ]{3,}|(?:Ministerio|Instituto|Departamento Administrativo|Secretar[ií]a"
    r"|Superintendencia|Polic[ií]a|Fiscal[ií]a|Contralor[ií]a|Alcald[ií]a|Gobernaci[oó]n"
    r"|Agencia|Unidad)\b[^,.;?¿]*)"
)
#: Registro o publicación citado como lugar del dato: "en el registro EVA",
#: "en las estadísticas educativas municipales de 2024".
_REQUESTED_RECORD_RE = re.compile(
    r"\ben\s+(?:el|la|los|las)\s+((?:registro|estad[ií]stica|encuesta|censo|inventario|bolet[ií]n)s?"
    r"\s+[^,.;?¿]+)"
)
_RECORD_FILLER_TOKENS = frozenset(
    {"registro", "registros", "estadistica", "estadisticas", "historico", "para", "sobre"}
)
_UNPUBLISHABLE_REJECTIONS = frozenset(
    {"DATASET_NOT_ELIGIBLE", "PII_BLOCKED", "PII_REQUIRES_AGGREGATION"}
)
#: El dataset mejor clasificado no trata de lo preguntado: no era otra fuente
#: de la misma respuesta y mencionarlo solo confunde.
_UNSUITABLE_REJECTIONS = frozenset(
    {
        "EXPLORATION_NO_VALUES",
        "REQUESTED_OUTPUT_SEMANTICS_MISMATCH",
        "plan incompatible con esquema",
    }
)
_UNAVAILABLE_REJECTIONS = frozenset({"SOCRATA_TIMEOUT", "SOCRATA_ERROR"})


def _source_tokens(value: str) -> frozenset[str]:
    return frozenset(
        token for token in re.findall(r"[a-z0-9]+", _normalize(value)) if len(token) >= 4
    )


def _publisher_matches(requested: str, publisher: str, dataset_name: str) -> bool:
    observed = f"{publisher} {dataset_name}"
    if requested.isupper():
        acronym = _normalize(requested)
        initials = "".join(
            word[0] for word in re.findall(r"[a-z]+", _normalize(publisher)) if len(word) > 3
        )
        return acronym == initials or acronym in re.findall(r"[a-z0-9]+", _normalize(observed))
    return _source_tokens(requested) <= _source_tokens(observed)


def _record_matches(requested: str, observed: str) -> bool:
    """La fuente responde por el registro citado si comparte la mayoría de sus términos."""

    words = [
        word
        for word in re.findall(r"[^\W\d_]+", requested)
        if len(word) >= 5 or (word.isupper() and len(word) >= 3)
    ]
    terms = {_normalize(word) for word in words} - _RECORD_FILLER_TOKENS
    available = re.findall(r"[a-z]+", _normalize(observed))
    # Cinco letras igualan "educativas" con "educación" y "municipales" con "municipio".
    found = {
        term for term in terms if any(word.startswith(term[:5]) for word in available)
    }
    return not terms or len(found) * 2 > len(terms)


def build_source_warning(
    *,
    question: str,
    evidence: dict,
    best_match_name: str | None,
    rejection_reason: str | None,
    unconfirmed_years: tuple[str, ...] = (),
    unapplied_conditions: tuple[str, ...] = (),
) -> dict | None:
    """Avisa que la respuesta es verificable pero viene de otra fuente (RF-211).

    `best_match_name` es el dataset que mejor coincidía con la pregunta cuando
    no fue el que respondió; ``None`` si la respuesta viene de él. El aviso
    describe la evidencia entera y por eso no referencia ningún claim.

    `unconfirmed_years` son los años pedidos que no aparecen en la consulta ni
    en la fuente. Basta con eso para avisar, aunque la fuente sea la mejor.
    Lo mismo vale para `unapplied_conditions`, lo que la pregunta restringe y
    la consulta no: la cifra puede abarcar más de lo pedido.
    """

    dataset_name = evidence.get("dataset_name") or "un dataset sin nombre"
    publisher = evidence.get("publisher") or "un publicador no informado"
    origin = f"Esta respuesta viene de «{dataset_name}», publicado por {publisher}."
    requested = _REQUESTED_SOURCE_RE.search(question)
    record = _REQUESTED_RECORD_RE.search(question)
    code = message = None
    if requested is not None and not _publisher_matches(
        requested.group(1), str(publisher), str(dataset_name)
    ):
        code = "REQUESTED_SOURCE_NOT_CONFIRMED"
        message = (
            f"{origin} Preguntaste por «{requested.group(1).strip()}»: "
            "comprueba que sea la fuente que necesitas."
        )
    elif record is not None and not _record_matches(record.group(1), f"{dataset_name} {publisher}"):
        code = "REQUESTED_SOURCE_NOT_CONFIRMED"
        message = (
            f"{origin} Preguntaste por «{record.group(1).strip()}»: "
            "comprueba que sea la fuente que necesitas."
        )
    elif best_match_name is not None and rejection_reason not in _UNSUITABLE_REJECTIONS:
        code = "ALTERNATE_SOURCE"
        if rejection_reason in _UNPUBLISHABLE_REJECTIONS:
            other = "Otra fuente coincidía más con tu pregunta, pero no se puede consultar aquí"
        elif rejection_reason in _UNAVAILABLE_REJECTIONS:
            other = f"«{best_match_name}» coincidía más con tu pregunta, pero no respondió"
        else:
            other = (
                f"«{best_match_name}» coincidía más con tu pregunta, "
                "pero no se pudo responder con ella"
            )
        message = f"{origin} {other}. Las cifras corresponden a la fuente citada."
    if unconfirmed_years and evidence.get("soql_query"):
        years = ", ".join(unconfirmed_years)
        if message is None:
            code = "PERIOD_NOT_CONFIRMED"
            message = (
                f"{origin} La consulta no permite confirmar que los datos correspondan a {years}."
            )
        else:
            message += f" La consulta no permite confirmar que correspondan a {years}."
    if unapplied_conditions:
        conditions = ", ".join(f"«{condition}»" for condition in unapplied_conditions)
        code = code or "CONDITION_NOT_APPLIED"
        message = (
            f"{message or origin} La consulta no aplicó esta condición de tu pregunta: "
            f"{conditions}. La cifra puede abarcar más de lo que pediste."
        )
    if message is None:
        return None
    return {
        "claim_id": None,
        "evidence_id": evidence.get("evidence_id"),
        "code": code,
        "message_user": message,
    }


def label_grounded_in_text(
    answer: str,
    label: str,
    display_value: str,
    *,
    other_labels: frozenset[str] = frozenset(),
    other_values: frozenset[str] = frozenset(),
) -> bool:
    """Comprueba que `label` está inequívocamente asociada a `display_value`
    en `answer` (RF-212, T-617C-R1).

    No basta con proximidad: "Hombres: 719; Mujeres: 764" tiene la etiqueta
    "Hombres" cerca de "719" y también cerca de "764" dentro de una ventana
    corta, así que una distancia simple aceptaría el intercambio. En su
    lugar, para cada aparición de `display_value` se exige que la ocurrencia
    de ETIQUETA MÁS CERCANA entre todas las citadas (`label` más
    `other_labels`) sea justamente `label` -- y que ninguna otra cifra
    citada (`other_values`) se interponga entre esa etiqueta y este valor.
    Esto rechaza los dos casos de intercambio del prompt (con `;` o con `.`)
    y sigue aceptando redacciones naturales donde el par es inequívoco
    (p. ej. "764 hombres y 719 mujeres", con la etiqueta después del valor).
    """

    norm_answer = _normalize(answer)
    norm_label = _normalize(label)
    norm_value = _normalize(display_value)
    if not norm_label or not norm_value:
        return False

    all_labels = {norm_label} | {
        normalized for candidate in other_labels if (normalized := _normalize(candidate))
    }
    other_values_norm = {
        normalized
        for candidate in other_values
        if (normalized := _normalize(candidate)) and normalized != norm_value
    }

    label_occurrences = [
        (match.start(), match.end(), candidate)
        for candidate in all_labels
        for match in re.finditer(re.escape(candidate), norm_answer)
    ]
    other_value_positions = [
        match.start()
        for candidate in other_values_norm
        for match in re.finditer(re.escape(candidate), norm_answer)
    ]

    for match in re.finditer(re.escape(norm_value), norm_answer):
        v_start, v_end = match.span()
        # (distance, order, label, span_start, span_end); en empate de
        # distancia se prefiere la etiqueta que PRECEDE al valor (orden 0),
        # la convención dominante ("Etiqueta: valor"), sobre la que sigue al
        # siguiente valor de otro claim ("valor; Etiqueta_del_siguiente").
        closest: tuple[int, int, str, int, int] | None = None
        for l_start, l_end, candidate in label_occurrences:
            if l_end <= v_start:
                distance, span, order = v_start - l_end, (l_end, v_start), 0
            elif l_start >= v_end:
                distance, span, order = l_start - v_end, (v_end, l_start), 1
            else:
                continue
            key = (distance, order)
            if closest is None or key < (closest[0], closest[1]):
                closest = (distance, order, candidate, *span)
        if closest is None or closest[2] != norm_label:
            continue
        span_start, span_end = closest[3], closest[4]
        if any(span_start <= pos < span_end for pos in other_value_positions):
            continue
        return True
    return False
